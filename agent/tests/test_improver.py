"""Offline tests for the Improver Agent, HITL approval, Auto Mode, and isolation."""

import inspect
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import PrivateAttr
from sqlalchemy import select
from sqlalchemy.orm import Session

from agent import dispatcher, improver, improver_api, tools
from agent.runner import ActiveRunConflictError, ClaimAgentRunner
from backend import db, judge
from backend.main import app as backend_app
from backend.models import (
    AgentRunClaimRecord,
    EvalAnswerKeyRecord,
    PlatformSettingsRecord,
)
from backend.tests.auth_helpers import agent_headers, install_test_api_key


class _ScriptedImproverLLM(BaseChatModel):
    """Deterministic stub chat model driving scripted improver tool calls."""

    _handler: Callable[[list[BaseMessage], int], AIMessage] = PrivateAttr()
    _call_count: int = PrivateAttr(default=0)
    seen_messages: list[list[BaseMessage]] = []

    def __init__(self, handler: Callable[[list[BaseMessage], int], AIMessage]) -> None:
        super().__init__()
        self._handler = handler
        self._call_count = 0
        self.seen_messages = []

    @property
    def _llm_type(self) -> str:
        return "scripted-improver-stub"

    def bind_tools(
        self, tools: Any, *, tool_choice: Any = None, **kwargs: Any
    ) -> "_ScriptedImproverLLM":
        _ = (tools, tool_choice, kwargs)
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        _ = (stop, run_manager, kwargs)
        self.seen_messages.append(list(messages))
        idx = self._call_count
        self._call_count += 1
        msg = self._handler(messages, idx)
        return ChatResult(generations=[ChatGeneration(message=msg)])


def _install_inprocess_backend(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, db_name: str
) -> None:
    """Wire backend DB and route agent HTTP clients to FastAPI ASGI app."""
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / db_name))
    monkeypatch.delenv("MODEL_NAME", raising=False)
    monkeypatch.setenv("UNDERCOVER_MEMORY_ENABLED", "false")
    install_test_api_key(monkeypatch)
    db.init_db()

    def _make_client() -> TestClient:
        return TestClient(backend_app, headers=agent_headers())

    monkeypatch.setattr(improver_api, "get_improver_client", _make_client)
    monkeypatch.setattr(tools, "get_backend_client", _make_client)


def _lookup_keys_for_run(run_id: str | None) -> dict[str, tuple[str, float]]:
    """Map eval copy claim_id -> (expected_decision, expected_payout) from DB."""
    if not run_id:
        return {}
    out: dict[str, tuple[str, float]] = {}
    with Session(db.get_engine()) as session:
        rows = list(
            session.scalars(
                select(AgentRunClaimRecord).where(AgentRunClaimRecord.run_id == run_id)
            )
        )
        all_keys = {
            k.claim_id: (k.decision, float(k.payout))
            for k in session.scalars(select(EvalAnswerKeyRecord))
        }
        for row in rows:
            src = row.source_claim_id or row.claim_id
            if src in all_keys:
                out[row.claim_id] = all_keys[src]
    return out


def _patch_exact_eval_matching(
    monkeypatch: pytest.MonkeyPatch,
    *,
    accuracy_by_version: dict[int, float],
    grade_by_version: dict[int, float],
    cost_per_claim: float = 0.0005,
) -> list[dict[str, Any]]:
    """Stub dispatcher & judge to hit target accuracy and grade offline."""
    eval_calls: list[dict[str, Any]] = []

    def _fake_dispatch(
        options: dispatcher.DispatchOptions | None = None,
    ) -> list[dict[str, Any]]:
        assert options is not None
        ver = int(options.config_version or 1)
        eval_calls.append(
            {
                "run_id": options.run_id,
                "version": ver,
                "tags": options.extra_tags,
                "claim_count": len(options.claim_ids or []),
            }
        )
        claim_ids = list(options.claim_ids or [])
        n_right = round(len(claim_ids) * accuracy_by_version.get(ver, 0.72))
        keys_by_copy = _lookup_keys_for_run(options.run_id)
        results: list[dict[str, Any]] = []
        with improver_api.get_improver_client() as client:
            for idx, cid in enumerate(claim_ids):
                if options.should_stop is not None and options.should_stop():
                    results.append({"claim_id": cid, "outcome": "cancelled"})
                    continue
                exp_dec, exp_pay = keys_by_copy.get(cid, ("approve", 100.0))
                if idx < n_right:
                    decision, payout = exp_dec, exp_pay
                else:
                    decision = "decline" if exp_dec != "decline" else "refer"
                    payout = 0.0
                client.post(
                    f"/api/claims/{cid}/decision",
                    json={
                        "decision": decision,
                        "payout": payout,
                        "policy_section": "Section 3",
                        "reason": f"Stub rationale for v{ver}.",
                    },
                )
                client.post(
                    f"/api/claims/{cid}/model-calls",
                    json={
                        "run_id": options.run_id,
                        "attempt_number": 1,
                        "node_name": "agent",
                        "phase": "initial",
                        "model_name": (options.runtime_config or {}).get(
                            "model", "openai/gpt-6-luna"
                        ),
                        "reasoning_effort": (options.runtime_config or {}).get(
                            "reasoning_effort", "low"
                        ),
                        "input_tokens": 200,
                        "output_tokens": 50,
                        "reasoning_tokens": 0,
                        "cached_tokens": 0,
                        "total_tokens": 250,
                        "cost_usd": cost_per_claim,
                        "duration_seconds": 1.0,
                    },
                )
                results.append({"claim_id": cid, "outcome": "completed"})
        return results

    def _fake_grade(
        items: list[judge.JudgeClaimInput],
    ) -> dict[str, judge.JudgeClaimResult]:
        out: dict[str, judge.JudgeClaimResult] = {}
        for item in items:
            rationale = item.agent_rationale or ""
            ver = next((c for c in (4, 3, 2) if f"v{c}" in rationale), 1)
            sc = grade_by_version.get(ver, 1.5)
            letter = "A" if sc >= 2.2 else ("B" if sc >= 1.5 else "C")
            out[item.claim_id] = judge.JudgeClaimResult(
                claim_id=item.claim_id,
                grade=sc,
                letter=letter,
                same_grounds=0.9,
                same_section=0.9,
                cost_usd=0.0001,
            )
        return out

    monkeypatch.setattr(dispatcher, "dispatch_claims", _fake_dispatch)
    monkeypatch.setattr(judge, "grade_evaluation_claims", _fake_grade)
    return eval_calls


def _build_hitl_script() -> Callable[[list[BaseMessage], int], AIMessage]:
    """Build scripted responses covering invalid model, reject, approve, and recipe."""
    steps = [
        AIMessage(
            content="",
            tool_calls=[{"name": "read_results", "args": {}, "id": "tc-read"}],
            response_metadata={"token_usage": {"cost": 0.002}},
        ),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "propose_change",
                    "args": {
                        "instructions": "Invalid model attempt",
                        "model": "forbidden/model-99",
                        "reasoning_effort": "high",
                        "reason": "Try disallowed model",
                    },
                    "id": "tc-bad-model",
                }
            ],
            response_metadata={"token_usage": {"cost": 0.002}},
        ),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "propose_change",
                    "args": {
                        "instructions": "Draft v2 rejected",
                        "model": "openai/gpt-6-luna",
                        "reasoning_effort": "medium",
                        "reason": "First proposal",
                    },
                    "id": "tc-prop-1",
                }
            ],
            response_metadata={"token_usage": {"cost": 0.002}},
        ),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "propose_change",
                    "args": {
                        "instructions": "Improved v2 baggage delay policy.",
                        "model": "openai/gpt-6-luna",
                        "reasoning_effort": "medium",
                        "reason": "Focused baggage delay receipts rule",
                    },
                    "id": "tc-prop-2",
                }
            ],
            response_metadata={"token_usage": {"cost": 0.002}},
        ),
        AIMessage(
            content="",
            tool_calls=[{"name": "run_evaluation", "args": {}, "id": "tc-eval"}],
            response_metadata={"token_usage": {"cost": 0.002}},
        ),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "propose_recipe",
                    "args": {
                        "recipe": "1. Read results.\n2. Fix root causes.\n3. Recipe.",
                        "reason": "Generalize instead of per-claim rules.",
                    },
                    "id": "tc-recipe",
                }
            ],
            response_metadata={"token_usage": {"cost": 0.002}},
        ),
    ]
    final_msg = AIMessage(
        content="Round complete. Version 2 was kept.",
        response_metadata={"token_usage": {"cost": 0.001}},
    )

    def _script(_msgs: list[BaseMessage], step: int) -> AIMessage:
        return steps[step] if step < len(steps) else final_msg

    return _script


def test_the_agent_cant_read_the_scoreboard() -> None:
    """agent/tools.py must contain zero functions reading scores or improver."""
    source = inspect.getsource(tools).lower()
    forbidden = (
        "scoreboard",
        "/api/evaluations",
        "/api/improver",
        "/api/improvement",
        "/api/config-versions",
        "held_out",
        "eval_answer_keys",
    )
    for token in forbidden:
        assert token not in source, f"Forbidden token {token!r} in agent/tools.py"


def test_improver_hitl_invalid_model_reject_busy_restart_and_keep(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify invalid model bounce, 409 lock, reject feedback, restart, and keep."""
    _install_inprocess_backend(tmp_path, monkeypatch, "hitl_improver.db")
    eval_calls = _patch_exact_eval_matching(
        monkeypatch,
        accuracy_by_version={1: 0.68, 2: 0.88},
        grade_by_version={1: 1.6, 2: 2.3},
    )
    saver = InMemorySaver()
    llm = _ScriptedImproverLLM(_build_hitl_script())
    runner = ClaimAgentRunner(checkpointer=saver, improver_llm=llm)

    started = runner.start_improvement_round("HND-01", "Dana Whitfield")
    round_id = started["round_id"]
    runner.wait_active_run(timeout=30.0)

    rnd = improver_api.get_round(round_id)
    assert rnd["status"] == "waiting_approval"
    assert rnd["stage"] == "waiting_config_approval"
    assert rnd["pending_proposal"]["proposed_text"] == "Draft v2 rejected"
    assert rnd["candidate_version"] is None
    assert "isn't allowed" in " ".join(str(m.content) for m in llm.seen_messages[2])
    assert len(eval_calls) == 3
    assert any(f"round:{round_id}" in c["tags"] for c in eval_calls)

    # Active dispatch -> 409 naming active run, recording nothing
    runner._active_run_id = "DSP-BUSY-99"
    runner._active_run_kind = "dispatch"
    with pytest.raises(ActiveRunConflictError, match="DSP-BUSY-99"):
        runner.approve_improvement_proposal(round_id, "HND-01", "Dana Whitfield")
    runner._active_run_id = None
    runner._active_run_kind = None
    assert improver_api.get_round(round_id)["status"] == "waiting_approval"

    # Simulated restart: fresh runner with same checkpointer resumes thread
    restarted = ClaimAgentRunner(checkpointer=saver, improver_llm=llm)
    restarted.reject_improvement_proposal(
        round_id,
        "Too broad; focus on baggage delay receipts",
        "HND-01",
        "Dana Whitfield",
    )
    restarted.wait_active_run(timeout=30.0)
    rnd_after_reject = improver_api.get_round(round_id)
    assert (
        rnd_after_reject["pending_proposal"]["proposed_text"]
        == "Improved v2 baggage delay policy."
    )
    assert "Too broad; focus on baggage delay receipts" in " ".join(
        str(m.content) for m in llm.seen_messages[3]
    )

    # Approve config -> runs 3 evals -> keeps v2 -> pauses on recipe
    restarted.approve_improvement_proposal(round_id, "HND-01", "Dana Whitfield")
    restarted.wait_active_run(timeout=30.0)
    rnd_recipe = improver_api.get_round(round_id)
    assert rnd_recipe["stage"] == "waiting_recipe_approval"
    assert rnd_recipe["kept"] is True
    assert rnd_recipe["candidate_version"] == 2
    assert len(eval_calls) == 6

    # Approve recipe -> round completes with recipe v2 active
    restarted.approve_improvement_proposal(round_id, "HND-01", "Dana Whitfield")
    restarted.wait_active_run(timeout=30.0)
    assert improver_api.get_round(round_id)["status"] == "completed"
    assert improver_api.get_current_recipe()["version"] == 2
    runner.shutdown(wait_for_tasks=False)
    restarted.shutdown(wait_for_tasks=False)


def test_auto_mode_runs_two_rounds_and_budget_cutoff_rolls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Auto Mode runs X=2 rounds with provenance; mid-eval budget stop rolls back."""
    _install_inprocess_backend(tmp_path, monkeypatch, "auto_improver.db")
    _patch_exact_eval_matching(
        monkeypatch,
        accuracy_by_version={1: 0.64, 2: 0.80, 3: 0.92},
        grade_by_version={1: 1.5, 2: 2.0, 3: 2.5},
        cost_per_claim=0.0005,
    )

    def _auto_script(_msgs: list[BaseMessage], step: int) -> AIMessage:
        phase = step % 4
        rnd_idx = step // 4 + 1
        if phase == 0:
            return AIMessage(
                content="",
                tool_calls=[{"name": "read_results", "args": {}, "id": f"r-{step}"}],
            )
        if phase == 1:
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "propose_change",
                        "args": {
                            "instructions": f"Auto instructions round {rnd_idx}.",
                            "model": "openai/gpt-6-luna",
                            "reasoning_effort": "low",
                            "reason": f"Auto improvement round {rnd_idx}",
                        },
                        "id": f"p-{step}",
                    }
                ],
            )
        if phase == 2:
            return AIMessage(
                content="",
                tool_calls=[{"name": "run_evaluation", "args": {}, "id": f"e-{step}"}],
            )
        return AIMessage(content=f"Auto round {rnd_idx} finished.")

    runner = ClaimAgentRunner(
        checkpointer=InMemorySaver(),
        improver_llm=_ScriptedImproverLLM(_auto_script),
    )
    res = runner.start_auto_improvement(2, True, "HND-01", "Dana Whitfield")
    assert res["status"] == "accepted"
    runner.wait_active_run(timeout=30.0)

    v2 = improver_api.get_config_version(2)
    v3 = improver_api.get_config_version(3)
    assert v2["approved_by_name"] == "Auto (started by Dana Whitfield)"
    assert v3["approved_by_name"] == "Auto (started by Dana Whitfield)"
    assert v3["is_current"] is True

    # Mid-eval budget cutoff: tiny budget & high per-claim cost
    with Session(db.get_engine()) as session:
        ps = session.get(PlatformSettingsRecord, 1)
        assert ps is not None
        ps.round_spending_limit_usd = 0.02
        session.commit()

    monkeypatch.setattr(improver, "_BUDGET_POLL_INTERVAL_SECONDS", 0.0)
    _patch_exact_eval_matching(
        monkeypatch,
        accuracy_by_version={3: 0.92, 4: 0.96},
        grade_by_version={3: 2.5, 4: 2.8},
        cost_per_claim=0.03,
    )
    orig_check = improver_api.check_eval_budget

    def _allow_precheck_then_real(
        round_id: str, model_name: str, claim_count: int
    ) -> dict[str, Any]:
        if claim_count > 0:
            return {
                "allowed": True,
                "stopped": False,
                "estimated_cost_usd": 0.001,
                "spent_usd": 0.0,
                "remaining_usd": 0.02,
                "limit_usd": 0.02,
                "message": "ok",
            }
        return orig_check(round_id, model_name, claim_count)

    monkeypatch.setattr(improver_api, "check_eval_budget", _allow_precheck_then_real)

    runner2 = ClaimAgentRunner(
        checkpointer=InMemorySaver(),
        improver_llm=_ScriptedImproverLLM(_auto_script),
    )
    runner2.start_auto_improvement(1, False, "HND-01", "Dana Whitfield")
    runner2.wait_active_run(timeout=30.0)

    assert improver_api.get_config_version(4)["status"] == "rolled_back"
    assert improver_api.get_config_version(3)["is_current"] is True
    runner.shutdown(wait_for_tasks=False)
    runner2.shutdown(wait_for_tasks=False)
