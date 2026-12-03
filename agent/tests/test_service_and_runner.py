"""Tests for the 25-worker parallel ClaimAgentRunner, Agent Service, and CLI."""

import json
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import InMemorySaver

from agent import __main__ as agent_cli
from agent import main as agent_main
from agent import runner as agent_runner
from agent import service as agent_service
from backend import agent_client
from backend.main import app as backend_app


class ThreadSafeStubModel(GenericFakeChatModel):
    """Thread-safe stub model that approves each claim under $1,000 in parallel."""

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ThreadSafeStubModel":
        """Return self when tools are bound."""
        return self

    def _generate(
        self,
        messages: list[Any],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> Any:
        last_text = str(getattr(messages[-1], "content", ""))
        if "Record your final structured decision" in last_text:
            payload = {
                "decision": "approve",
                "payout": 250.0,
                "policy_section": "Section 3: Trip Delay",
                "rationale": "Parallel stub approval.",
            }
            content = json.dumps(payload)
        else:
            content = "Analysis complete."
        return ChatResult(
            generations=[ChatGeneration(message=AIMessage(content=content))]
        )


@pytest.fixture
def isolated_backend(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Configure isolated SQLite backend and patch agent backend factory."""
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / "runner_test.db"))
    monkeypatch.setattr(agent_main, "backend", lambda: TestClient(backend_app))
    monkeypatch.setattr(
        agent_client, "notify_resume_claim", lambda _cid, _payload: True
    )
    return TestClient(backend_app)


def test_parallel_runner_executes_25_claims_concurrently(
    isolated_backend: TestClient,
) -> None:
    """Verify ClaimAgentRunner processes 25 claims in parallel cleanly."""
    saver = InMemorySaver()
    runner = agent_runner.ClaimAgentRunner(
        max_concurrency=25,
        llm=ThreadSafeStubModel(messages=iter([])),
        checkpointer=saver,
    )
    try:
        target_ids = [f"CLM-{1001 + i}" for i in range(25)]
        results = runner.run_claims_blocking(target_ids)
        assert len(results) == 25
        assert all("approve ($250.00)" in line for line in results)

        payments = isolated_backend.get("/api/payments").json()
        assert len(payments) == 25
        assert runner.get_status()["active_workers"] == 0
        assert runner.reset_threads(["CLM-1001", "CLM-1002"]) == 2
    finally:
        runner.shutdown(wait_for_tasks=True)


def test_agent_service_endpoints_and_offline_recovery(
    isolated_backend: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify Agent Service /health, /runs, /resume, /reset, and /recover."""
    saver = InMemorySaver()
    lock = threading.Lock()
    scripted: dict[str, list[AIMessage]] = {
        "CLM-1003": [
            AIMessage(content="Proposing over-limit $3,750."),
            AIMessage(
                content=json.dumps(
                    {
                        "decision": "approve",
                        "payout": 3750.0,
                        "policy_section": "Section 7",
                        "rationale": "Emergency fracture.",
                    }
                )
            ),
        ]
    }

    class ScriptedClaimModel(GenericFakeChatModel):
        def bind_tools(self, tools: Any, **kwargs: Any) -> "ScriptedClaimModel":
            return self

        def _generate(
            self,
            messages: list[Any],
            stop: list[str] | None = None,
            run_manager: Any = None,
            **kwargs: Any,
        ) -> Any:
            with lock:
                queue = scripted["CLM-1003"]
                msg = queue.pop(0) if queue else AIMessage(content="Done.")
            return ChatResult(generations=[ChatGeneration(message=msg)])

    test_runner = agent_runner.ClaimAgentRunner(
        max_concurrency=4,
        llm=ScriptedClaimModel(messages=iter([])),
        checkpointer=saver,
    )
    monkeypatch.setattr(agent_service, "get_runner", lambda: test_runner)
    monkeypatch.setattr(agent_service, "get_checkpointer", lambda: saver)
    monkeypatch.setattr(agent_service, "close_checkpointer", lambda: None)

    try:
        svc = TestClient(agent_service.app)
        health = svc.get("/health")
        assert health.status_code == 200
        assert health.json()["max_concurrency"] == 4

        # Run CLM-1003 -> pauses in Handler Inbox
        run_res = svc.post("/runs", json={"claim_ids": ["CLM-1003"]})
        assert run_res.status_code == 200
        test_runner.wait_all(timeout=10)
        c3 = isolated_backend.get("/api/claims/CLM-1003").json()
        assert c3["status"] == "waiting_for_sign_off"
        item_id = c3["pending_inbox_item"]["id"]

        # Simulate handler approving while Agent Service was away (not calling /resume)
        isolated_backend.post(
            f"/api/inbox/{item_id}/respond",
            json={
                "action": "approve",
                "handler_id": "HND-01",
                "note": "Approved offline.",
            },
        )
        assert isolated_backend.get("/api/claims/CLM-1003").json()["status"] == (
            "in_progress"
        )

        # /recover discovers the resolved inbox item and resumes CLM-1003 -> pays once!
        rec = svc.post("/recover")
        assert rec.status_code == 200
        assert "CLM-1003" in rec.json()["recovered"]
        test_runner.wait_all(timeout=10)
        time.sleep(0.05)

        c3_done = isolated_backend.get("/api/claims/CLM-1003").json()
        assert c3_done["status"] == "decided"
        assert c3_done["payment_status"] == "paid"

        # Reset endpoints
        assert svc.post("/claims/CLM-1003/reset").status_code == 200
        assert svc.post("/reset", json={"claim_ids": ["CLM-1003"]}).status_code == 200
    finally:
        test_runner.shutdown(wait_for_tasks=True)


def test_cli_entry_point_single_and_capped(
    isolated_backend: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify agent CLI parses flags and runs claims via ClaimAgentRunner."""
    saver = InMemorySaver()
    monkeypatch.setattr(
        agent_cli,
        "ClaimAgentRunner",
        lambda max_concurrency=25: agent_runner.ClaimAgentRunner(
            max_concurrency=max_concurrency,
            llm=ThreadSafeStubModel(messages=iter([])),
            checkpointer=saver,
        ),
    )
    assert agent_cli.main_cli(["--claim", "CLM-1001"]) == 0
    assert isolated_backend.get("/api/claims/CLM-1001").json()["payment_status"] == (
        "paid"
    )
    assert agent_cli.main_cli(["--cap", "2", "--concurrency", "2"]) == 0
    assert len(isolated_backend.get("/api/payments").json()) == 3
