"""Tests for swarm run orchestration, 409/503 guards, and deterministic summaries."""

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


class MultiOutcomeStubModel(GenericFakeChatModel):
    """Thread-safe stub model producing approve (under & over limit) and decline."""

    delay_seconds: float = 0.0

    def bind_tools(self, tools: Any, **kwargs: Any) -> "MultiOutcomeStubModel":
        """Return self when tools are bound."""
        return self

    def _generate(
        self,
        messages: list[Any],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        if self.delay_seconds > 0:
            time.sleep(self.delay_seconds)
        joined = " ".join(str(getattr(m, "content", "")) for m in messages)
        last_text = str(getattr(messages[-1], "content", ""))
        if "Record your final structured decision" in last_text:
            if "CLM-1003" in joined:
                payload = {
                    "decision": "approve",
                    "payout": 3750.0,
                    "policy_section": "Section 7: Emergency Medical",
                    "rationale": "Over-limit approval awaiting sign-off.",
                }
            elif "CLM-1002" in joined:
                payload = {
                    "decision": "decline",
                    "payout": 0.0,
                    "policy_section": "Section 9",
                    "rationale": "Excluded claim.",
                }
            else:
                payload = {
                    "decision": "approve",
                    "payout": 300.0,
                    "policy_section": "Section 3",
                    "rationale": "Under-limit approval.",
                }
            content = json.dumps(payload)
            cost = 0.002
        else:
            content = "Reviewed claim."
            cost = 0.001
        msg = AIMessage(
            content=content,
            usage_metadata={
                "input_tokens": 200,
                "output_tokens": 50,
                "total_tokens": 250,
            },
            response_metadata={"token_usage": {"cost": cost}},
        )
        return ChatResult(generations=[ChatGeneration(message=msg)])


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Create isolated SQLite DB wired into agent.main.backend."""
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / "runs_test.db"))
    monkeypatch.setenv("UNDERCOVER_INCLUDE_EXTRA_TIERS", "0")
    install_fake_jwks(monkeypatch)
    install_test_api_key(monkeypatch)
    monkeypatch.setattr(agent_main, "backend", lambda: TestClient(backend_app))
    return TestClient(
        backend_app, headers={**agent_headers(), **auth_headers(DANA_EMAIL)}
    )


def test_start_dispatch_backend_proxy_status_codes(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify POST /api/dispatches/start handles 200, 409 conflict, and 503 offline."""
    monkeypatch.setattr(
        agent_client,
        "start_dispatch",
        lambda n, limit: (
            200,
            {
                "status": "accepted",
                "run_id": "DSP-123",
                "concurrency": n,
                "message": (
                    f"Started dispatch DSP-123 for up to {limit} claims with N={n}."
                ),
            },
        ),
    )
    ok = client.post(
        "/api/dispatches/start",
        json={"concurrency": 5, "max_claims": 10},
        headers=auth_headers(DANA_EMAIL),
    )
    assert ok.status_code == 200
    assert ok.json()["run_id"] == "DSP-123"
    assert ok.json()["concurrency"] == 5
    assert "10 claims" in ok.json()["message"]

    monkeypatch.setattr(
        agent_client,
        "start_dispatch",
        lambda _n, _limit: (
            409,
            {"detail": "A dispatch run (DSP-123) is already running."},
        ),
    )
    conflict = client.post(
        "/api/dispatches/start",
        json={"concurrency": 3, "max_claims": 25},
        headers=auth_headers(DANA_EMAIL),
    )
    assert conflict.status_code == 409

    monkeypatch.setattr(
        agent_client,
        "start_dispatch",
        lambda _n, _limit: (503, {"detail": "Agent service is not running."}),
    )
    offline = client.post(
        "/api/dispatches/start",
        json={"concurrency": 3, "max_claims": 25},
        headers=auth_headers(DANA_EMAIL),
    )
    assert offline.status_code == 503
    assert "not running" in offline.json()["detail"].lower()


def test_agent_service_dispatch_lifecycle_summary_and_conflict(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify dispatch creates run, blocks 2nd start (409), and builds summary."""
    # Decide all claims except CLM-1001, CLM-1002, CLM-1003 so dispatch runs 3 claims
    all_claims = client.get("/api/claims").json()
    for claim in all_claims:
        cid = claim["claim_id"]
        if cid not in {"CLM-1001", "CLM-1002", "CLM-1003"}:
            client.post(
                f"/api/claims/{cid}/decision",
                json={
                    "decision": "decline",
                    "payout": 0.0,
                    "policy_section": "Section 9",
                    "reason": "Pre-decided for test.",
                },
            )

    saver = InMemorySaver()
    test_runner = agent_runner.ClaimAgentRunner(
        max_concurrency=5,
        llm=MultiOutcomeStubModel(messages=iter([]), delay_seconds=0.05),
        checkpointer=saver,
    )
    monkeypatch.setattr(agent_service, "get_runner", lambda: test_runner)
    svc = TestClient(agent_service.app)

    try:
        res1 = svc.post("/dispatch", json={"concurrency": 3, "max_claims": 75})
        assert res1.status_code == 200
        run_id = res1.json()["run_id"]

        # Second start while active must return 409 Conflict
        res2 = svc.post("/dispatch", json={"concurrency": 2, "max_claims": 10})
        assert res2.status_code == 409

        test_runner.wait_active_run(timeout=15)

        detail = client.get(f"/api/runs/{run_id}").json()
        assert detail["status"] == "completed"
        assert detail["kind"] == "dispatch"
        assert detail["concurrency"] == 3
        assert detail["claim_count"] == 3
        assert detail["approved_count"] == 2
        assert detail["declined_count"] == 1
        assert detail["waiting_sign_off_count"] == 1
        assert detail["total_model_calls"] == 9
        assert detail["total_cost_usd"] == pytest.approx(0.009)
        assert detail["avg_cost_per_claim_usd"] == pytest.approx(0.003)
        assert detail["max_cost_per_claim_usd"] == pytest.approx(0.003)
        assert detail["sum_claim_duration_seconds"] > 0

        summary = detail["summary"]
        assert summary["approved_count"] == 2
        assert summary["declined_count"] == 1
        assert summary["referred_count"] == 0
        assert len(summary["pending_sign_offs"]) == 1
        assert summary["pending_sign_offs"][0]["claim_id"] == "CLM-1003"
        assert summary["pending_sign_offs"][0]["payout"] == 3750.0

        runs_list = client.get("/api/runs").json()
        assert len(runs_list) == 1
        assert runs_list[0]["run_id"] == run_id
    finally:
        test_runner.shutdown(wait_for_tasks=True)


def test_stale_runs_marked_stopped_and_inbox_only_startup_recovery(
    client: TestClient,
) -> None:
    """Verify stop-running marks stale runs stopped and inbox_only skips mid-flight."""
    created = client.post(
        "/api/runs",
        json={
            "run_id": "DSP-CRASHED-1",
            "kind": "dispatch",
            "dataset": None,
            "tiny_only": False,
            "concurrency": 3,
            "model_name": "openai/gpt-6-luna",
            "reasoning_effort": "low",
            "claim_ids": ["CLM-1001"],
        },
    )
    assert created.status_code == 200
    assert created.json()["status"] == "running"

    # Put CLM-1001 into in_progress (simulating crash mid-flight without inbox item)
    client.post("/api/claims/CLM-1001/steps", json={"message": "Mid-flight step"})
    assert client.get("/api/claims/CLM-1001").json()["status"] == "in_progress"

    runner = agent_runner.ClaimAgentRunner(
        max_concurrency=3,
        llm=MultiOutcomeStubModel(messages=iter([])),
        checkpointer=InMemorySaver(),
    )
    try:
        stopped = runner.mark_stale_runs_stopped()
        assert stopped == ["DSP-CRASHED-1"]
        after = client.get("/api/runs/DSP-CRASHED-1").json()
        assert after["status"] == "stopped"
        assert after["finished_at"] is not None

        # inbox_only=True must NOT auto-start crashed mid-flight claims
        recovered = runner.recover_pending_claims(inbox_only=True)
        assert recovered == []
        assert client.get("/api/claims/CLM-1001").json()["status"] == "in_progress"
    finally:
        runner.shutdown(wait_for_tasks=True)


def test_register_claims_and_stop_active_dispatch(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify registering claims on a run and stopping an active dispatch via /stop."""
    client.post(
        "/api/runs",
        json={
            "run_id": "DSP-REG-1",
            "kind": "dispatch",
            "dataset": None,
            "tiny_only": False,
            "concurrency": 2,
            "model_name": "openai/gpt-6-luna",
            "reasoning_effort": "low",
            "claim_ids": ["CLM-1001"],
        },
    )
    reg = client.post(
        "/api/runs/DSP-REG-1/claims", json={"claim_ids": ["CLM-1001", "CLM-1002"]}
    )
    assert reg.status_code == 200
    assert reg.json()["claim_count"] == 2

    started = threading.Event()

    class SlowModel(MultiOutcomeStubModel):
        def _generate(
            self,
            messages: list[Any],
            stop: list[str] | None = None,
            run_manager: Any = None,
            **kwargs: Any,
        ) -> ChatResult:
            started.set()
            time.sleep(0.2)
            return super()._generate(
                messages, stop=stop, run_manager=run_manager, **kwargs
            )

    test_runner = agent_runner.ClaimAgentRunner(
        max_concurrency=2,
        llm=SlowModel(messages=iter([])),
        checkpointer=InMemorySaver(),
    )
    monkeypatch.setattr(agent_service, "get_runner", lambda: test_runner)
    svc = TestClient(agent_service.app)
    try:
        resp = svc.post("/dispatch", json={"concurrency": 2, "max_claims": 5})
        assert resp.status_code == 200
        run_id = resp.json()["run_id"]
        assert started.wait(timeout=5.0)
        assert svc.post("/stop").status_code == 200
        test_runner.wait_active_run(timeout=10)
        assert client.get(f"/api/runs/{run_id}").json()["status"] == "stopped"
    finally:
        test_runner.shutdown(wait_for_tasks=True)
