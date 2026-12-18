"""Tests for isolated evaluation datasets, copy guardrails, and exact scoring."""

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import func, select

from agent import main as agent_main
from agent import runner as agent_runner
from agent import service as agent_service
from backend import agent_client, db
from backend.main import app as backend_app
from backend.models import EvalAnswerKeyRecord, EvalClaimTemplateRecord
from backend.tests.auth_helpers import (
    DANA_EMAIL,
    agent_headers,
    auth_headers,
    install_fake_jwks,
    install_test_api_key,
)


class EvalStubModel(GenericFakeChatModel):
    """Thread-safe stub exercising over-limit approval and ask_handler in eval mode."""

    def bind_tools(self, tools: Any, **kwargs: Any) -> "EvalStubModel":
        """Return self when tools are bound."""
        return self

    def _generate(
        self,
        messages: list[Any],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        last_text = str(getattr(messages[-1], "content", ""))
        if "Record your final structured decision" in last_text:
            payload = {
                "decision": "approve",
                "payout": 2500.0,
                "policy_section": "Section 7: Emergency Medical",
                "rationale": "Over-limit eval approval.",
            }
            content = json.dumps(payload)
            cost = 0.002
        elif len(messages) == 2:
            # First call exercises ask_handler, which eval mode must NOT interrupt on
            msg = AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "ask_handler",
                        "args": {"question": "Clarify in eval?"},
                        "id": "eval-ask-1",
                    }
                ],
                usage_metadata={
                    "input_tokens": 150,
                    "output_tokens": 30,
                    "total_tokens": 180,
                },
                response_metadata={"token_usage": {"cost": 0.001}},
            )
            return ChatResult(generations=[ChatGeneration(message=msg)])
        else:
            content = "Proceeding without handler in eval mode."
            cost = 0.001
        msg = AIMessage(
            content=content,
            usage_metadata={
                "input_tokens": 150,
                "output_tokens": 40,
                "total_tokens": 190,
            },
            response_metadata={"token_usage": {"cost": cost}},
        )
        return ChatResult(generations=[ChatGeneration(message=msg)])


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Create isolated SQLite DB wired into agent.main.backend."""
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / "eval_test.db"))
    install_fake_jwks(monkeypatch)
    install_test_api_key(monkeypatch)
    monkeypatch.setattr(agent_main, "backend", lambda: TestClient(app=backend_app))
    return TestClient(
        backend_app, headers={**agent_headers(), **auth_headers(DANA_EMAIL)}
    )


def test_eval_tables_seeded_and_isolated_from_queue(client: TestClient) -> None:
    """Verify all 4 eval datasets seed templates & keys while queue has 76 claims."""
    claims = client.get("/api/claims").json()
    assert len(claims) == 76
    assert any(c["claim_id"] == "CLM-1901" for c in claims)
    assert all(not c["is_eval_copy"] for c in claims)

    session_gen = db.get_session()
    session = next(session_gen)
    try:
        for ds in ("eval", "held_out", "harder", "even_harder"):
            total = session.scalar(
                select(func.count())
                .select_from(EvalClaimTemplateRecord)
                .where(EvalClaimTemplateRecord.dataset == ds)
            )
            tiny = session.scalar(
                select(func.count())
                .select_from(EvalClaimTemplateRecord)
                .where(
                    EvalClaimTemplateRecord.dataset == ds,
                    EvalClaimTemplateRecord.tiny.is_(True),
                )
            )
            keys = session.scalar(
                select(func.count())
                .select_from(EvalAnswerKeyRecord)
                .where(EvalAnswerKeyRecord.dataset == ds)
            )
            assert total == 25
            assert tiny == 5
            assert keys == 25
        assert (
            session.scalar(
                select(func.count())
                .select_from(EvalClaimTemplateRecord)
                .where(EvalClaimTemplateRecord.claim_id == "CLM-1901")
            )
            == 0
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(EvalAnswerKeyRecord)
                .where(EvalAnswerKeyRecord.claim_id == "CLM-1901")
            )
            == 0
        )
    finally:
        session_gen.close()


def test_evaluation_run_isolation_guardrails_and_checkpoint_cleanup(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify held_out tiny eval leaves queue/inbox/ledger intact and blocks signoff."""
    queue_before = client.get("/api/claims").json()
    saver = InMemorySaver()
    test_runner = agent_runner.ClaimAgentRunner(
        max_concurrency=5,
        llm=EvalStubModel(messages=iter([])),
        checkpointer=saver,
    )
    monkeypatch.setattr(agent_service, "get_runner", lambda: test_runner)
    svc = TestClient(agent_service.app)

    try:
        start_res = svc.post(
            "/evaluate",
            json={"dataset": "held_out", "tiny_only": True, "concurrency": 5},
        )
        assert start_res.status_code == 200
        run_id = start_res.json()["run_id"]
        test_runner.wait_active_run(timeout=20)

        # Queue, Handler Inbox, and Payouts Ledger are untouched
        queue_after = client.get("/api/claims").json()
        assert len(queue_after) == len(queue_before) == 76
        assert all(c["status"] == "waiting" for c in queue_after)
        assert client.get("/api/inbox").json() == []
        assert client.get("/api/payments").json() == []

        eval_detail = client.get(f"/api/evaluations/{run_id}").json()
        assert eval_detail["status"] == "completed"
        assert eval_detail["dataset"] == "held_out"
        assert eval_detail["tiny_only"] is True
        assert eval_detail["claim_count"] == 5
        assert eval_detail["decision_accuracy"] is not None
        assert eval_detail["accuracy"] is not None
        assert eval_detail["cost_of_mistakes"] is not None
        assert eval_detail["straight_through_rate"] == 1.0
        assert eval_detail["total_cost_usd"] == pytest.approx(0.02)
        assert eval_detail["avg_cost_per_claim_usd"] == pytest.approx(0.004)

        # Inspect one eval copy: no answer keys leaked, sign-off & inbox refused (409),
        # and LangGraph checkpoint was cleared
        copy_id = eval_detail["claims"][0]["claim_id"]
        copy_detail = client.get(f"/api/claims/{copy_id}").json()
        assert copy_detail["is_eval_copy"] is True
        assert copy_detail["claim_id"] == copy_id
        for forbidden in ("handler_decision", "handler_payout", "handler_reason"):
            assert forbidden not in copy_detail

        sign_off_res = client.post(
            f"/api/claims/{copy_id}/sign-off",
            json={"note": "Attempted sign-off"},
            headers=auth_headers(DANA_EMAIL),
        )
        assert sign_off_res.status_code == 409

        inbox_res = client.post(
            f"/api/claims/{copy_id}/inbox",
            json={
                "kind": "approval",
                "prompt_title": "Test",
                "prompt_body": "Test",
                "proposed_payout": 2500.0,
                "policy_section": "Section 7",
            },
        )
        assert inbox_res.status_code == 409

        assert saver.get_tuple({"configurable": {"thread_id": copy_id}}) is None

        # Scoreboard list returns evaluations newest first
        evals = client.get("/api/evaluations").json()
        assert len(evals) == 1
        assert evals[0]["run_id"] == run_id
    finally:
        test_runner.shutdown(wait_for_tasks=True)


def _craft_agent_case(idx: int, h_dec: str, h_pay: float) -> tuple[str | None, float]:
    """Choose deterministic agent decisions across 5 test scenarios."""
    if idx == 0:
        return h_dec, (h_pay + 0.5 if h_dec == "approve" else 0.0)
    if idx == 1:
        return ("approve", h_pay + 25.0) if h_dec == "approve" else ("approve", 400.0)
    if idx == 2:
        return ("decline", 0.0) if h_dec != "decline" else ("approve", 300.0)
    if idx == 3:
        return "refer", 0.0
    return None, 0.0


def _hand_score_one(
    eff_dec: str, eff_pay: float, h_dec: str, h_pay: float
) -> tuple[int, int, float, int]:
    """Hand-calculate (decision_match, is_right, mistake_cost, straight_through)."""
    st = int(eff_dec != "refer")
    if eff_dec == h_dec:
        is_ok = int(abs(eff_pay - h_pay) <= 1.0)
        cost = 0.0 if is_ok or eff_dec != "approve" else abs(eff_pay - h_pay)
        return 1, is_ok, cost, st
    if eff_dec == "decline":
        return 0, 0, 1500.0, st
    if eff_dec == "approve":
        return 0, 0, eff_pay, st
    return 0, 0, 50.0, st


def test_hand_verified_evaluation_scoring_measures(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify exact scoring math against hand-calculated expected values."""
    monkeypatch.setattr(
        agent_client,
        "start_evaluation",
        lambda ds, tiny, n: (
            200,
            {
                "status": "accepted",
                "run_id": "EVL-PROXY-1",
                "concurrency": n,
                "message": f"Started {ds} tiny={tiny}",
            },
        ),
    )
    proxy_ok = client.post(
        "/api/evaluations/start",
        json={"dataset": "eval", "tiny_only": True, "concurrency": 5},
        headers=auth_headers(DANA_EMAIL),
    )
    assert proxy_ok.status_code == 200
    assert proxy_ok.json()["run_id"] == "EVL-PROXY-1"

    prep = client.post(
        "/api/evaluations/prepare",
        json={
            "run_id": "EVL-HAND-1",
            "dataset": "eval",
            "tiny_only": True,
            "concurrency": 5,
            "model_name": "openai/gpt-6-luna",
            "reasoning_effort": "low",
        },
    )
    assert prep.status_code == 200
    copy_ids: list[str] = prep.json()["claim_ids"]
    assert len(copy_ids) == 5

    session_gen = db.get_session()
    session = next(session_gen)
    try:
        keys = {
            k.claim_id: (k.decision, float(k.payout))
            for k in session.scalars(
                select(EvalAnswerKeyRecord).where(
                    EvalAnswerKeyRecord.dataset == "eval",
                    EvalAnswerKeyRecord.tiny.is_(True),
                )
            )
        }
    finally:
        session_gen.close()

    expected_d_matches = 0
    expected_right = 0
    expected_cost = 0.0
    expected_st = 0

    for idx, copy_id in enumerate(copy_ids):
        src_id = copy_id.split("-", 2)[-1]
        h_dec, h_pay = keys[src_id]
        a_dec, a_pay = _craft_agent_case(idx, h_dec, h_pay)
        if a_dec is not None:
            client.post(
                f"/api/claims/{copy_id}/decision",
                json={
                    "decision": a_dec,
                    "payout": a_pay,
                    "policy_section": "Section 1",
                    "reason": "Test decision",
                },
            )
        eff_dec = a_dec if a_dec is not None else "refer"
        eff_pay = a_pay if eff_dec == "approve" else 0.0
        dm, ok, cost, st = _hand_score_one(eff_dec, eff_pay, h_dec, h_pay)
        expected_d_matches += dm
        expected_right += ok
        expected_cost += cost
        expected_st += st

    scored = client.post(
        "/api/evaluations/EVL-HAND-1/score", json={"status": "completed"}
    )
    assert scored.status_code == 200
    body = scored.json()
    assert body["decision_accuracy"] == pytest.approx(expected_d_matches / 5)
    assert body["accuracy"] == pytest.approx(expected_right / 5)
    assert body["cost_of_mistakes"] == pytest.approx(round(expected_cost, 2))
    assert body["straight_through_rate"] == pytest.approx(expected_st / 5)
    # Undecided 5th copy counted as refer
    fifth = body["claims"][4]
    assert fifth["decision"] is None
    assert fifth["mistake_type"] in ("exact_match", "needless_referral")
