"""Durable LangGraph Claim Agent tests: interrupts, inbox actions, crash recovery."""

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from agent import main
from backend import agent_client
from backend.main import app
from backend.tests.auth_helpers import (
    DANA_EMAIL,
    ELENA_EMAIL,
    MARCUS_EMAIL,
    PRIYA_EMAIL,
    agent_headers,
    auth_headers,
    install_fake_jwks,
    install_test_api_key,
)


class StubModel(GenericFakeChatModel):
    """Scripted chat model stub supporting bind_tools."""

    def bind_tools(self, tools: Any, **kwargs: Any) -> "StubModel":
        """Return self when tools are bound."""
        return self


@pytest.fixture
def isolated_backend(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Configure an isolated SQLite DB and patch agent.main.backend."""
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / "durable_test.db"))
    install_fake_jwks(monkeypatch)
    install_test_api_key(monkeypatch)
    monkeypatch.setattr(main, "backend", lambda: TestClient(app))
    monkeypatch.setattr(
        agent_client, "notify_resume_claim", lambda _cid, _payload: True
    )
    return TestClient(app, headers={**agent_headers(), **auth_headers(DANA_EMAIL)})


def _decision_msg(
    decision: str, payout: float, section: str, rationale: str
) -> AIMessage:
    """Build a JSON AIMessage matching ClaimDecision for the decide node."""
    return AIMessage(
        content=json.dumps(
            {
                "decision": decision,
                "payout": payout,
                "policy_section": section,
                "rationale": rationale,
            }
        )
    )


def test_straight_through_approve_under_limit_and_decline(
    isolated_backend: TestClient,
) -> None:
    """Verify <= $1,000 approval pays once and decline ends without payment."""
    saver = InMemorySaver()
    approve_llm = StubModel(
        messages=iter(
            [
                AIMessage(content="Trip delay covered for $420."),
                _decision_msg(
                    "approve", 420.0, "Section 3: Trip Delay", "Covered 19h delay."
                ),
            ]
        )
    )
    metrics = main.run_claim_with_metrics(
        "CLM-1001", "CLM-1001", llm=approve_llm, checkpointer=saver
    )
    assert metrics.interrupted is False
    assert metrics.claim is not None
    assert metrics.claim["payment_status"] == "paid"
    assert len(isolated_backend.get("/api/payments").json()) == 1

    decline_llm = StubModel(
        messages=iter(
            [
                AIMessage(content="Excluded under Section 9."),
                _decision_msg("decline", 0.0, "Section 9", "Excluded."),
            ]
        )
    )
    dec_metrics = main.run_claim_with_metrics(
        "CLM-1004", "CLM-1004", llm=decline_llm, checkpointer=saver
    )
    assert dec_metrics.interrupted is False
    assert dec_metrics.claim is not None
    assert dec_metrics.claim["decision"] == "decline"
    assert dec_metrics.claim["payment_status"] == "unpaid"


def test_over_limit_pause_and_handler_approve_pays_once(
    isolated_backend: TestClient,
) -> None:
    """Verify payout > $1,000 pauses at approval, then pays once on handler approve."""
    saver = InMemorySaver()
    llm = StubModel(
        messages=iter(
            [
                AIMessage(content="Fractured wrist covered for $3,750."),
                _decision_msg(
                    "approve",
                    3750.0,
                    "Section 7: Emergency Medical",
                    "Covered emergency fracture less $50 deductible.",
                ),
            ]
        )
    )
    paused = main.run_claim_with_metrics(
        "CLM-1003", "CLM-1003", llm=llm, checkpointer=saver
    )
    assert paused.interrupted is True
    assert paused.interrupt_payload is not None
    assert paused.interrupt_payload["kind"] == "approval"
    assert paused.interrupt_payload["payout"] == 3750.0

    # Claim is paused in waiting_for_sign_off with an open inbox item and 0 payments
    claim_before = isolated_backend.get("/api/claims/CLM-1003").json()
    assert claim_before["status"] == "waiting_for_sign_off"
    assert claim_before["pending_inbox_item"] is not None
    assert isolated_backend.get("/api/payments").json() == []

    # Handler approves in Inbox (with note) -> backend pays directly and marks decided
    item_id = claim_before["pending_inbox_item"]["id"]
    resp = isolated_backend.post(
        f"/api/inbox/{item_id}/respond",
        json={
            "action": "approve",
            "note": "Checked hospital invoice.",
        },
        headers=auth_headers(DANA_EMAIL),
    )
    assert resp.status_code == 200
    assert resp.json()["claim"]["status"] == "decided"
    assert resp.json()["claim"]["payment_status"] == "paid"
    assert resp.json()["claim"]["amount_paid"] == 3750.0

    # Resuming the paused graph after sign-off finishes cleanly WITHOUT calling /pay
    pay_calls: list[str] = []
    orig_backend = main.backend

    class _TrackingClient(TestClient):
        def post(self, url: Any, *args: Any, **kwargs: Any) -> Any:
            if "/pay" in str(url):
                pay_calls.append(str(url))
            return super().post(url, *args, **kwargs)

    main.backend = lambda: _TrackingClient(app)
    try:
        resumed = main.resume_claim(
            "CLM-1003",
            resume_payload={
                "action": "approve",
                "handler_id": "HND-01",
                "handler_name": "Dana Whitfield",
                "note": "Checked hospital invoice.",
            },
            thread_id="CLM-1003",
            run_options=main.ClaimRunOptions(llm=llm, checkpointer=saver),
        )
    finally:
        main.backend = orig_backend

    assert resumed.interrupted is False
    assert pay_calls == []
    assert resumed.claim is not None
    assert resumed.claim["status"] == "decided"
    assert resumed.claim["payment_status"] == "paid"
    assert resumed.claim["amount_paid"] == 3750.0

    payments = isolated_backend.get("/api/payments").json()
    assert len(payments) == 1
    assert payments[0]["approved_by"] == "HND-01"
    assert payments[0]["handler_note"] == "Checked hospital invoice."


def test_over_limit_send_back_to_agent_revises_decision(
    isolated_backend: TestClient,
) -> None:
    """Verify handler send_back loops back to agent node with handler feedback."""
    saver = InMemorySaver()
    llm = StubModel(
        messages=iter(
            [
                # Initial pass -> proposes $2,240
                AIMessage(content="Proposing $2,240 for tornado cancellation."),
                _decision_msg(
                    "approve", 2240.0, "Section 2", "Covered tornado cancellation."
                ),
                # Second pass after handler sends back -> revises to $900
                AIMessage(content="Recalculated with additional voucher to $900."),
                _decision_msg(
                    "approve", 900.0, "Section 2", "Revised payout after voucher."
                ),
            ]
        )
    )
    paused = main.run_claim_with_metrics(
        "CLM-1008", "CLM-1008", llm=llm, checkpointer=saver
    )
    assert paused.interrupted is True

    item_id = isolated_backend.get("/api/claims/CLM-1008").json()["pending_inbox_item"][
        "id"
    ]
    isolated_backend.post(
        f"/api/inbox/{item_id}/respond",
        json={
            "action": "send_back",
            "note": "Subtract the $1,340 hotel voucher.",
        },
        headers=auth_headers(MARCUS_EMAIL),
    )

    resumed = main.resume_claim(
        "CLM-1008",
        resume_payload={
            "action": "send_back",
            "handler_id": "HND-02",
            "handler_name": "Marcus Oyelaran",
            "note": "Subtract the $1,340 hotel voucher.",
        },
        thread_id="CLM-1008",
        run_options=main.ClaimRunOptions(llm=llm, checkpointer=saver),
    )
    assert resumed.interrupted is False
    assert resumed.claim is not None
    assert resumed.claim["status"] == "decided"
    assert resumed.claim["payout"] == 900.0
    assert resumed.claim["payment_status"] == "paid"


def test_over_limit_reject_and_decline_ends_without_payment(
    isolated_backend: TestClient,
) -> None:
    """Verify handler reject_decline ends the graph declined with zero payout."""
    saver = InMemorySaver()
    llm = StubModel(
        messages=iter(
            [
                AIMessage(content="Proposing $3,750."),
                _decision_msg("approve", 3750.0, "Section 7", "Proposed medical."),
            ]
        )
    )
    paused = main.run_claim_with_metrics(
        "CLM-1003", "CLM-1003", llm=llm, checkpointer=saver
    )
    assert paused.interrupted is True

    item_id = isolated_backend.get("/api/claims/CLM-1003").json()["pending_inbox_item"][
        "id"
    ]
    isolated_backend.post(
        f"/api/inbox/{item_id}/respond",
        json={
            "action": "reject_decline",
            "note": "Pre-existing condition excluded.",
        },
        headers=auth_headers(ELENA_EMAIL),
    )
    resumed = main.resume_claim(
        "CLM-1003",
        resume_payload={
            "action": "reject_decline",
            "handler_id": "HND-05",
            "handler_name": "Elena Kowalski",
            "note": "Pre-existing condition excluded.",
        },
        thread_id="CLM-1003",
        run_options=main.ClaimRunOptions(llm=llm, checkpointer=saver),
    )
    assert resumed.interrupted is False
    assert resumed.claim is not None
    assert resumed.claim["status"] == "decided"
    assert resumed.claim["decision"] == "decline"
    assert resumed.claim["payment_status"] == "unpaid"
    assert isolated_backend.get("/api/payments").json() == []


def test_ask_handler_question_interrupt_and_resume(
    isolated_backend: TestClient,
) -> None:
    """Verify agent can ask a handler a question in Inbox and resume with answer."""
    saver = InMemorySaver()
    llm = StubModel(
        messages=iter(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "ask_handler",
                            "args": {
                                "question": "Is the lodge manager letter acceptable?"
                            },
                            "id": "ask-1",
                        }
                    ],
                ),
                AIMessage(content="Approved based on handler confirmation."),
                _decision_msg(
                    "approve", 243.0, "Section 6: Passport", "Covered passport loss."
                ),
            ]
        )
    )
    paused = main.run_claim_with_metrics(
        "CLM-1005", "CLM-1005", llm=llm, checkpointer=saver
    )
    assert paused.interrupted is True
    assert paused.interrupt_payload is not None
    assert paused.interrupt_payload["kind"] == "question"

    claim = isolated_backend.get("/api/claims/CLM-1005").json()
    assert claim["status"] == "waiting_for_handler"
    item_id = claim["pending_inbox_item"]["id"]

    isolated_backend.post(
        f"/api/inbox/{item_id}/respond",
        json={
            "action": "answer_question",
            "note": "Yes, accept the lodge letter.",
        },
        headers=auth_headers(PRIYA_EMAIL),
    )
    resumed = main.resume_claim(
        "CLM-1005",
        resume_payload={
            "action": "answer_question",
            "handler_id": "HND-03",
            "handler_name": "Priya Raman",
            "note": "Yes, accept the lodge letter.",
        },
        thread_id="CLM-1005",
        run_options=main.ClaimRunOptions(llm=llm, checkpointer=saver),
    )
    assert resumed.interrupted is False
    assert resumed.claim is not None
    assert resumed.claim["decision"] == "approve"
    assert resumed.claim["payment_status"] == "paid"


def test_mid_flight_crash_recovery_resumes_from_checkpoint(
    isolated_backend: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify a crash mid-claim recovers on the same thread with 1 decision & 1 pay."""
    saver = InMemorySaver()

    class CrashOnSecondCallModel(StubModel):
        """Succeeds on tool call, crashes on next model call until armed."""

        calls: int = 0
        fail_on_call: int = 2

        def _generate(
            self,
            messages: list[Any],
            stop: list[str] | None = None,
            run_manager: Any = None,
            **kwargs: Any,
        ) -> Any:
            self.calls += 1
            if self.calls == self.fail_on_call:
                raise RuntimeError("Simulated process crash")
            return super()._generate(
                messages, stop=stop, run_manager=run_manager, **kwargs
            )

    # Reduce retries to 1 so the simulated crash surfaces immediately
    monkeypatch.setenv("MODEL_MAX_RETRIES", "1")
    crashing_llm = CrashOnSecondCallModel(
        messages=iter(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "calculate_payout",
                            "args": {
                                "policy_id": "POL-2001",
                                "benefit": "trip_delay",
                                "lines": [
                                    {
                                        "description": "Airport hotel and meals",
                                        "amount": 420.0,
                                        "quantity": 1,
                                        "kind": "expense",
                                    }
                                ],
                            },
                            "id": "t-1",
                        }
                    ],
                ),
                # Call #2 crashes before consuming this message; recovery consumes it
                AIMessage(content="Completed after restart."),
                _decision_msg("approve", 420.0, "Section 3", "Covered after recovery."),
            ]
        )
    )
    with pytest.raises(RuntimeError, match="Simulated process crash"):
        main.run_claim_with_metrics(
            "CLM-1001", "CLM-1001", llm=crashing_llm, checkpointer=saver
        )

    # Checkpoint is saved right after the tools node!
    recovered = main.recover_claim(
        "CLM-1001",
        thread_id="CLM-1001",
        run_options=main.ClaimRunOptions(llm=crashing_llm, checkpointer=saver),
    )
    assert recovered is not None
    assert recovered.claim is not None
    assert recovered.claim["status"] == "decided"
    assert recovered.claim["payment_status"] == "paid"
    assert recovered.claim["attempts"] == 0
    assert len(isolated_backend.get("/api/payments").json()) == 1


def test_max_model_calls_forces_decision_and_unified_session_id(
    isolated_backend: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify max_model_calls cap transitions to decide and session IDs match."""
    monkeypatch.setenv("AGENT_MAX_MODEL_CALLS", "1")
    saver = InMemorySaver()
    llm = StubModel(
        messages=iter(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "qdrant-find",
                            "args": {"query": "Storm Lorenzo naming date"},
                            "id": "loop-1",
                        }
                    ],
                ),
                _decision_msg("refer", 0.0, "Section 1", "Cap reached; referring."),
            ]
        )
    )
    metrics = main.run_claim_with_metrics(
        "CLM-1002", "CLM-1002", llm=llm, checkpointer=saver
    )
    assert metrics.claim is not None
    assert metrics.claim["decision"] == "refer"
    assert main.claim_session_id("CLM-1003", "CLM-1003") == "claim-CLM-1003-CLM-1003"
