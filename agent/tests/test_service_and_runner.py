"""Tests for the 25-worker parallel ClaimAgentRunner, Agent Service, and CLI."""

import json
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import InMemorySaver

from agent import __main__ as agent_cli
from agent import cancellation, improver_api, tools
from agent import main as agent_main
from agent import runner as agent_runner
from agent import service as agent_service
from backend import agent_client
from backend.main import app as backend_app
from backend.tests.auth_helpers import (
    DANA_EMAIL,
    agent_headers,
    auth_headers,
    install_fake_jwks,
    install_test_api_key,
)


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
    install_fake_jwks(monkeypatch)
    install_test_api_key(monkeypatch)
    monkeypatch.setattr(agent_main, "backend", lambda: TestClient(backend_app))
    monkeypatch.setattr(
        agent_client, "notify_resume_claim", lambda _cid, _payload: True
    )
    return TestClient(
        backend_app, headers={**agent_headers(), **auth_headers(DANA_EMAIL)}
    )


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
            AIMessage(content="Proposing over-limit $3,750 again."),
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
            AIMessage(content="Revising after handler note."),
            AIMessage(
                content=json.dumps(
                    {
                        "decision": "approve",
                        "payout": 800.0,
                        "policy_section": "Section 7",
                        "rationale": "Revised payout within limit.",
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

        # Handler approving while Agent Service is away pays directly without /recover
        isolated_backend.post(
            f"/api/inbox/{item_id}/respond",
            json={
                "action": "approve",
                "note": "Approved offline.",
            },
            headers=auth_headers(DANA_EMAIL),
        )
        c3_done = isolated_backend.get("/api/claims/CLM-1003").json()
        assert c3_done["status"] == "decided"
        assert c3_done["payment_status"] == "paid"
        assert c3_done["amount_paid"] == 3750.0

        # /recover still discovers send_back inbox responses when Agent Service returns
        svc.post("/claims/CLM-1003/reset")
        isolated_backend.post(
            "/api/claims/CLM-1003/reset", headers=auth_headers(DANA_EMAIL)
        )
        svc.post("/runs", json={"claim_ids": ["CLM-1003"]})
        test_runner.wait_all(timeout=10)
        item_id_2 = isolated_backend.get("/api/claims/CLM-1003").json()[
            "pending_inbox_item"
        ]["id"]
        isolated_backend.post(
            f"/api/inbox/{item_id_2}/respond",
            json={"action": "send_back", "note": "Recheck please."},
            headers=auth_headers(DANA_EMAIL),
        )
        assert (
            isolated_backend.get("/api/claims/CLM-1003").json()["status"]
            == "in_progress"
        )
        rec = svc.post("/recover")
        assert rec.status_code == 200
        assert "CLM-1003" in rec.json()["recovered"]
        test_runner.wait_all(timeout=10)
        time.sleep(0.05)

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


def test_stop_all_terminates_inflight_response_and_http_clients(
    isolated_backend: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify stop_all closes HTTP clients and aborts blocked runs cleanly."""
    # 1. Direct token test: cancel() closes httpx.Client and raises on check()
    token = cancellation.RunCancellationToken()
    http_client = httpx.Client(base_url="http://127.0.0.1:8000")
    token.register_client(http_client)
    assert not http_client.is_closed
    token.cancel()
    assert http_client.is_closed
    with pytest.raises(cancellation.ClaimCancelledError):
        token.check()
    with pytest.raises(cancellation.ClaimCancelledError):
        token.register_client(httpx.Client(base_url="http://127.0.0.1:8000"))

    # 2. Runner + /stop endpoint test: abort an in-flight blocked model response
    started_event = threading.Event()
    unblocked_event = threading.Event()

    class BlockingStubModel(GenericFakeChatModel):
        """Stub model that blocks in-flight until its active cancel token fires."""

        def bind_tools(self, tools: Any, **kwargs: Any) -> "BlockingStubModel":
            return self

        def _generate(
            self,
            messages: list[Any],
            stop: list[str] | None = None,
            run_manager: Any = None,
            **kwargs: Any,
        ) -> ChatResult:
            started_event.set()
            active_token = cancellation.get_cancel_token()
            assert active_token is not None
            deadline = time.time() + 5.0
            while time.time() < deadline:
                if active_token.is_cancelled():
                    unblocked_event.set()
                    raise RuntimeError("Simulated closed HTTP stream")
                time.sleep(0.02)
            return ChatResult(
                generations=[ChatGeneration(message=AIMessage(content="Never reached"))]
            )

    saver = InMemorySaver()
    test_runner = agent_runner.ClaimAgentRunner(
        max_concurrency=2,
        llm=BlockingStubModel(messages=iter([])),
        checkpointer=saver,
    )
    monkeypatch.setattr(agent_service, "get_runner", lambda: test_runner)
    svc = TestClient(agent_service.app)
    try:
        res = svc.post("/runs", json={"claim_ids": ["CLM-1001", "CLM-1002"]})
        assert res.status_code == 200
        assert started_event.wait(timeout=3.0)

        stop_res = svc.post("/stop")
        assert stop_res.status_code == 200
        stop_body = stop_res.json()
        assert stop_body["status"] == "stopped"
        assert set(stop_body["stopped_claim_ids"]) == {"CLM-1001", "CLM-1002"}
        assert unblocked_event.wait(timeout=3.0)
        assert svc.get("/health").json()["active_workers"] == 0

        # Stopped claims must not increment attempts or become left_for_handler
        claim = isolated_backend.get("/api/claims/CLM-1001").json()
        assert claim["attempts"] == 0
        assert claim["status"] != "left_for_handler"
    finally:
        test_runner.shutdown(wait_for_tasks=True)


def test_agent_service_refuses_startup_without_api_key_and_reads_key_dynamically(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Agent Service fails fast without UNDERCOVER_API_KEY; clients read key live."""
    monkeypatch.delenv("UNDERCOVER_API_KEY", raising=False)
    with (
        pytest.raises(RuntimeError, match="UNDERCOVER_API_KEY"),
        TestClient(agent_service.app),
    ):
        pass

    # Setting the key after import (like load_dotenv in CLI) attaches X-API-Key live
    late_key = "late-loaded-api-key-0123456789abcdef"
    monkeypatch.setenv("UNDERCOVER_API_KEY", late_key)
    with tools.backend() as client, improver_api.get_improver_client() as imp_client:
        assert client.headers.get("X-API-Key") == late_key
        assert imp_client.headers.get("X-API-Key") == late_key
