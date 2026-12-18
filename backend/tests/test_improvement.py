"""Unit tests for improvement governance, spending limits, and Optimizer context."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend import agent_client, db, improvement
from backend.main import app
from backend.models import (
    AgentRunClaimRecord,
    AgentRunRecord,
    ClaimModelCallRecord,
    ClaimRecord,
    ConfigVersionRecord,
    EvalAnswerKeyRecord,
    EvalClaimTemplateRecord,
)
from backend.schemas import PlatformSettingsDetail, VersionScoreSummary
from backend.tests.auth_helpers import (
    DANA_EMAIL,
    MARCUS_EMAIL,
    agent_headers,
    auth_headers,
    install_fake_jwks,
    install_test_api_key,
)


@dataclass(frozen=True)
class _EvalRunSeed:
    """Parameters for inserting a synthetic evaluation run in tests."""

    run_id: str
    dataset: str
    version: int
    tiny_only: bool
    is_round_eval: bool
    accuracy: float
    avg_grade: float
    avg_cost: float
    model_name: str = "openai/gpt-6-luna"
    round_id: str | None = None


def _settings(**overrides: Any) -> PlatformSettingsDetail:
    """Build a PlatformSettingsDetail fixture with lab defaults."""
    base: dict[str, Any] = {
        "payout_approval_limit": 1000.0,
        "objective_accuracy": 0.6,
        "objective_grade": 1.0,
        "noise_accuracy": 0.1,
        "noise_grade": 0.15,
        "noise_cost_per_claim": 0.15,
        "noise_seconds_per_claim": 0.15,
        "tolerance_accuracy": 0.1,
        "tolerance_grade": 0.15,
        "tolerance_cost_per_claim": 1.0,
        "tolerance_seconds_per_claim": 0.25,
        "round_spending_limit_usd": 0.5,
        "improver_eval_concurrency": 25,
        "default_auto_rounds": 3,
        "updated_by": None,
        "updated_by_name": "System seed",
        "updated_at": "2026-12-09T00:00:00Z",
    }
    base.update(overrides)
    return PlatformSettingsDetail(**base)


def _score(
    *,
    accuracy: float | None = 0.72,
    grade: float | None = 1.80,
    cost_per_claim: float | None = 0.004,
    seconds_per_claim: float | None = 10.0,
    runs_counted: int = 2,
) -> VersionScoreSummary:
    """Build a VersionScoreSummary fixture for hand-worked math tests."""
    return VersionScoreSummary(
        runs_counted=runs_counted,
        decision_accuracy=accuracy,
        accuracy=accuracy,
        grade=grade,
        cost_of_mistakes=100.0,
        straight_through_rate=0.9,
        cost_per_claim=cost_per_claim,
        seconds_per_claim=seconds_per_claim,
    )


def _seed_eval_run(session: Session, spec: _EvalRunSeed) -> AgentRunRecord:
    """Insert a synthetic completed AgentRunRecord for score/budget tests."""
    n_claims = 5 if spec.tiny_only else 25
    run = AgentRunRecord(
        run_id=spec.run_id,
        kind="evaluation",
        status="completed",
        dataset=spec.dataset,
        tiny_only=spec.tiny_only,
        concurrency=5,
        config_version=spec.version,
        improvement_round_id=spec.round_id,
        is_round_eval=spec.is_round_eval,
        model_name=spec.model_name,
        reasoning_effort="low",
        claim_count=n_claims,
        completed_count=n_claims,
        total_cost_usd=round(spec.avg_cost * n_claims, 6),
        avg_cost_per_claim_usd=spec.avg_cost,
        avg_claim_duration_seconds=8.0,
        decision_accuracy=spec.accuracy,
        accuracy=spec.accuracy,
        cost_of_mistakes=100.0,
        straight_through_rate=0.92,
        avg_grade=spec.avg_grade,
        graded_count=n_claims,
        judge_cost_usd=0.005,
        started_at="2026-12-09T10:00:00Z",
        finished_at="2026-12-09T10:01:00Z",
    )
    session.add(run)
    session.commit()
    return run


def test_keep_or_roll_back_hand_worked_rules() -> None:
    """Verify objectives, diff noise/tolerance, ratio cost/time, and None grade."""
    cfg = _settings()
    old = _score(
        accuracy=0.70, grade=1.80, cost_per_claim=0.004, seconds_per_claim=10.0
    )

    # 1. Kept: accuracy +0.12 (> 0.10 noise), none worse, meets objectives
    kept, why = improvement.keep_or_roll_back(
        _score(accuracy=0.82, grade=1.85, cost_per_claim=0.007, seconds_per_claim=12.0),
        old,
        cfg,
    )
    assert kept is True
    assert "accuracy" in why

    # 2. Rolled back: misses accuracy objective (0.58 < 0.60)
    kept, why = improvement.keep_or_roll_back(
        _score(accuracy=0.58, grade=2.40), old, cfg
    )
    assert kept is False
    assert "objectives" in why
    assert "accuracy" in why

    # 3. Rolled back: no score improves > noise
    kept, why = improvement.keep_or_roll_back(
        _score(accuracy=0.78, grade=1.90, cost_per_claim=0.0036, seconds_per_claim=9.0),
        old,
        cfg,
    )
    assert kept is False
    assert "noise" in why

    # 4. Rolled back: grade worsened by -0.20 (> 0.15 tolerance)
    kept, why = improvement.keep_or_roll_back(
        _score(accuracy=0.85, grade=1.60), old, cfg
    )
    assert kept is False
    assert "grade" in why

    # 5. Rolled back: cost_per_claim worsened > 1.0 tolerance (0.0085 > 0.008)
    kept, why = improvement.keep_or_roll_back(
        _score(accuracy=0.85, grade=1.85, cost_per_claim=0.0085), old, cfg
    )
    assert kept is False
    assert "cost_per_claim" in why

    # 6. Rolled back: seconds_per_claim worsened > 0.25 tolerance (13.0 > 12.5)
    kept, why = improvement.keep_or_roll_back(
        _score(accuracy=0.85, grade=1.85, seconds_per_claim=13.0), old, cfg
    )
    assert kept is False
    assert "seconds_per_claim" in why

    # 7. Kept via speed ratio improvement (7.5 < 10.0 * 0.85)
    kept, why = improvement.keep_or_roll_back(
        _score(accuracy=0.70, grade=1.80, seconds_per_claim=7.5), old, cfg
    )
    assert kept is True
    assert "seconds_per_claim" in why

    # 8. Always rolled back when grade is None
    kept, why = improvement.keep_or_roll_back(
        _score(accuracy=0.95, grade=None), old, cfg
    )
    assert kept is False
    assert "grade" in why


def test_version_scores_filtering_and_cost_estimator(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Version scores count only whole-set round evals; estimator scales models."""
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / "scores.db"))
    monkeypatch.delenv("MODEL_NAME", raising=False)
    db.init_db()

    with Session(db.get_engine()) as session:
        _seed_eval_run(
            session,
            _EvalRunSeed(
                run_id="EVL-ADHOC",
                dataset="held_out",
                version=1,
                tiny_only=False,
                is_round_eval=False,
                accuracy=0.10,
                avg_grade=0.10,
                avg_cost=0.001,
            ),
        )
        _seed_eval_run(
            session,
            _EvalRunSeed(
                run_id="EVL-TINY",
                dataset="held_out",
                version=1,
                tiny_only=True,
                is_round_eval=True,
                accuracy=0.10,
                avg_grade=0.10,
                avg_cost=0.001,
            ),
        )
        _seed_eval_run(
            session,
            _EvalRunSeed(
                run_id="EVL-HO-1",
                dataset="held_out",
                version=1,
                tiny_only=False,
                is_round_eval=True,
                accuracy=0.68,
                avg_grade=1.60,
                avg_cost=0.002,
            ),
        )
        _seed_eval_run(
            session,
            _EvalRunSeed(
                run_id="EVL-HO-2",
                dataset="held_out",
                version=1,
                tiny_only=False,
                is_round_eval=True,
                accuracy=0.76,
                avg_grade=2.00,
                avg_cost=0.004,
            ),
        )

        scores = improvement.get_version_scores(session, 1)
        assert scores["eval"] is None
        ho = scores["held_out"]
        assert ho is not None
        assert ho.runs_counted == 2
        assert ho.accuracy == pytest.approx(0.72)
        assert ho.grade == pytest.approx(1.80)
        assert ho.cost_per_claim == pytest.approx(0.003)

        assert improvement.estimate_cost_per_claim(
            session, "openai/gpt-6-luna"
        ) == pytest.approx(0.004)
        assert improvement.estimate_cost_per_claim(
            session, "openai/gpt-6.1-terra"
        ) == pytest.approx(0.04)
        assert improvement.estimate_eval_cost(
            session, "openai/gpt-6.1-terra", 75
        ) == pytest.approx(3.0)


def test_optimizer_context_rich_eval_diagnostics_and_zero_held_out_leakage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Context includes eval failures & 5 weakest right claims, zero held-out data."""
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / "context.db"))
    monkeypatch.delenv("MODEL_NAME", raising=False)
    install_fake_jwks(monkeypatch)
    install_test_api_key(monkeypatch)
    db.init_db()
    client = TestClient(app, headers=agent_headers())

    with Session(db.get_engine()) as session:
        eval_templates = list(
            session.scalars(
                select(EvalClaimTemplateRecord)
                .where(EvalClaimTemplateRecord.dataset == "eval")
                .order_by(EvalClaimTemplateRecord.sort_order)
            )
        )
        ho_templates = list(
            session.scalars(
                select(EvalClaimTemplateRecord)
                .where(EvalClaimTemplateRecord.dataset == "held_out")
                .order_by(EvalClaimTemplateRecord.sort_order)
            )
        )
        ho_keys = list(
            session.scalars(
                select(EvalAnswerKeyRecord).where(
                    EvalAnswerKeyRecord.dataset == "held_out"
                )
            )
        )
        assert len(eval_templates) == 25
        assert len(ho_templates) == 25

        _seed_eval_run(
            session,
            _EvalRunSeed(
                run_id="EVL-CTX-EVAL",
                dataset="eval",
                version=1,
                tiny_only=False,
                is_round_eval=True,
                accuracy=0.88,
                avg_grade=2.1,
                avg_cost=0.002,
            ),
        )
        _seed_eval_run(
            session,
            _EvalRunSeed(
                run_id="EVL-CTX-HO",
                dataset="held_out",
                version=1,
                tiny_only=False,
                is_round_eval=True,
                accuracy=0.84,
                avg_grade=2.0,
                avg_cost=0.002,
            ),
        )
        for idx, tmpl in enumerate(eval_templates[:10]):
            clm = json.loads(tmpl.claim_json)
            cid = f"EVAL-CTX-{tmpl.claim_id}"
            session.add(
                ClaimRecord(
                    claim_id=cid,
                    queue_order=100_000 + idx,
                    tier=tmpl.tier,
                    thread_id=cid,
                    policy_id=clm["policy_id"],
                    customer_id=clm["customer_id"],
                    claim_type=clm["claim_type"],
                    submitted_on=clm["submitted_on"],
                    incident_date=clm["incident_date"],
                    incident_location=clm["incident_location"],
                    summary=clm["summary"],
                    story=clm["story"],
                    items_json=json.dumps(clm["items"]),
                    amount_claimed=float(clm["amount_claimed"]),
                    documents_json=json.dumps(clm["documents"]),
                    status="decided",
                    is_eval_copy=True,
                    eval_run_id="EVL-CTX-EVAL",
                )
            )
            is_wrong = idx < 3
            session.add(
                AgentRunClaimRecord(
                    run_id="EVL-CTX-EVAL",
                    claim_id=cid,
                    source_claim_id=tmpl.claim_id,
                    status="decided",
                    decision="decline" if is_wrong else "approve",
                    payout=0.0 if is_wrong else 200.0,
                    policy_section="Section 3",
                    reason="Agent explanation text",
                    handler_decision="approve",
                    handler_payout=200.0,
                    handler_reference="Section 3.1",
                    handler_reason="Handler explanation text",
                    decision_match=not is_wrong,
                    is_right=not is_wrong,
                    mistake_type="wrongful_decline" if is_wrong else "exact_match",
                    mistake_cost=1500.0 if is_wrong else 0.0,
                    judge_grade=0.2 if is_wrong else round(1.0 + idx * 0.2, 2),
                    judge_letter="F" if is_wrong else "B",
                    judge_same_grounds=0.1 if is_wrong else 0.85,
                    judge_same_section=0.2 if is_wrong else 0.90,
                    model_calls_count=2,
                    cost_usd=0.002,
                    work_duration_seconds=5.5,
                )
            )
        # Held-out claim row must never appear in optimizer context
        ho_first = ho_templates[0]
        session.add(
            AgentRunClaimRecord(
                run_id="EVL-CTX-HO",
                claim_id=f"EVAL-HO-{ho_first.claim_id}",
                source_claim_id=ho_first.claim_id,
                status="decided",
                decision="decline",
                handler_decision="approve",
                handler_reason="TOP_SECRET_HELD_OUT_SENTINEL",
                is_right=False,
                mistake_type="wrongful_decline",
            )
        )
        session.commit()
        ho_ids = [t.claim_id for t in ho_templates]
        ho_reasons = [k.reason for k in ho_keys if len(k.reason) > 25]

    r1 = client.post(
        "/api/improver/rounds",
        json={
            "round_id": "RND-CTX-1",
            "thread_id": "thr-ctx-1",
            "mode": "manual",
            "auto_session_id": None,
            "started_by": "HND-01",
            "started_by_name": "Dana Whitfield",
        },
    )
    assert r1.status_code == 200

    ctx_res = client.get("/api/improver/rounds/RND-CTX-1/context")
    assert ctx_res.status_code == 200
    ctx = ctx_res.json()

    assert ctx["scores"]["eval"]["accuracy"] == pytest.approx(0.88)
    assert ctx["scores"]["held_out"]["accuracy"] == pytest.approx(0.84)
    eval_diag = ctx["evaluation_set"]
    assert eval_diag["failure_patterns"] == {"wrongful_decline": 3}
    assert eval_diag["decision_confusion"] == {"approve -> decline": 3}
    assert len(eval_diag["wrong_claims"]) == 3
    assert len(eval_diag["weakest_right_claims"]) == 5
    weakest_grades = [c["judge_grade"] for c in eval_diag["weakest_right_claims"]]
    assert weakest_grades == sorted(weakest_grades)

    blob = json.dumps(ctx)
    assert "TOP_SECRET_HELD_OUT_SENTINEL" not in blob
    for cid in ho_ids:
        assert cid not in blob
    for reason in ho_reasons[:10]:
        assert reason not in blob


def test_round_auth_frozen_settings_budget_and_stop_before_verdict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify RBAC, frozen settings snapshot, budget cutoff, and pre-verdict stop."""
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / "lifecycle1.db"))
    monkeypatch.delenv("MODEL_NAME", raising=False)
    install_fake_jwks(monkeypatch)
    install_test_api_key(monkeypatch)
    db.init_db()
    client = TestClient(app, headers=agent_headers())
    dana = auth_headers(DANA_EMAIL)
    marcus = auth_headers(MARCUS_EMAIL)

    # Auth: 401 without token, 403 for Marcus on mutations
    assert client.get("/api/improvement/rounds").status_code == 401
    assert client.get("/api/improvement/rounds", headers=marcus).status_code == 200
    assert (
        client.post("/api/improvement/rounds/start", headers=marcus).status_code == 403
    )
    assert (
        client.post(
            "/api/improvement/auto/start",
            json={"target_rounds": 3, "allow_auto_recipe": False},
            headers=marcus,
        ).status_code
        == 403
    )
    assert (
        client.post("/api/improvement/rounds/RND-X/approve", headers=marcus).status_code
        == 403
    )
    assert (
        client.post(
            "/api/improvement/rounds/RND-X/reject",
            json={"reason": "No"},
            headers=marcus,
        ).status_code
        == 403
    )
    assert (
        client.post("/api/improvement/rounds/RND-X/stop", headers=marcus).status_code
        == 403
    )

    # Create Round 1 and enforce single open round
    r1 = client.post(
        "/api/improver/rounds",
        json={
            "round_id": "RND-1",
            "thread_id": "thr-1",
            "mode": "manual",
            "auto_session_id": None,
            "started_by": "HND-01",
            "started_by_name": "Dana Whitfield",
        },
    )
    assert r1.status_code == 200
    assert r1.json()["settings_snapshot"]["round_spending_limit_usd"] == 0.5
    assert (
        client.post(
            "/api/improver/rounds",
            json={
                "round_id": "RND-2",
                "thread_id": "thr-2",
                "mode": "manual",
                "auto_session_id": None,
                "started_by": "HND-01",
                "started_by_name": "Dana Whitfield",
            },
        ).status_code
        == 409
    )

    # Mid-round settings edit does not mutate frozen snapshot
    upd = client.put(
        "/api/settings",
        json=_settings(round_spending_limit_usd=2.5).model_dump(
            exclude={"updated_by", "updated_by_name", "updated_at"}
        ),
        headers=dana,
    )
    assert upd.status_code == 200
    assert (
        client.get("/api/improvement/rounds/RND-1", headers=dana).json()[
            "settings_snapshot"
        ]["round_spending_limit_usd"]
        == 0.5
    )

    # Approve proposal -> candidate v2; budget check refuses over limit
    st = client.post(
        "/api/improver/rounds/RND-1/state",
        json={
            "status": "waiting_approval",
            "stage": "waiting_config_approval",
            "stage_detail": "Waiting for approval",
            "add_improver_cost_usd": 0.05,
            "error_message": None,
            "pending_proposal": {
                "kind": "config",
                "tool_call_id": "tc-1",
                "proposed_model": "openai/gpt-6-luna",
                "proposed_reasoning_effort": "medium",
                "proposed_text": "Updated instructions v2.",
                "reason": "Clarify delay threshold.",
            },
        },
    )
    prop_id = st.json()["pending_proposal"]["id"]
    dec = client.post(
        f"/api/improver/rounds/RND-1/proposals/{prop_id}/decide",
        json={
            "decision": "approve",
            "handler_id": "HND-01",
            "handler_name": "Dana Whitfield",
            "note": "",
        },
    )
    assert dec.json()["candidate_version"] == 2
    assert client.get("/api/agent/config/active").json()["version"] == 1

    with Session(db.get_engine()) as session:
        _seed_eval_run(
            session,
            _EvalRunSeed(
                run_id="EVL-BUDGET-1",
                dataset="eval",
                version=2,
                tiny_only=False,
                is_round_eval=True,
                accuracy=0.8,
                avg_grade=2.0,
                avg_cost=0.01,
                round_id="RND-1",
            ),
        )
        session.add(
            ClaimModelCallRecord(
                claim_id="CLM-1",
                run_id="EVL-BUDGET-1",
                attempt_number=1,
                node_name="agent",
                phase="initial",
                model_name="openai/gpt-6-luna",
                reasoning_effort="medium",
                cost_usd=0.46,
                duration_seconds=1.0,
                created_at="2026-12-09T10:00:00Z",
            )
        )
        session.commit()

    bcheck = client.post(
        "/api/improver/rounds/RND-1/evaluate-check",
        json={"model_name": "openai/gpt-6-luna", "claim_count": 25},
    )
    assert bcheck.json()["allowed"] is False

    # Stop BEFORE verdict -> candidate v2 rolled back, v1 active, late write -> 409
    monkeypatch.setattr(
        agent_client,
        "stop_improvement_round",
        lambda *_args: (200, {"status": "stopped"}),
    )
    stopped = client.post("/api/improvement/rounds/RND-1/stop", headers=dana)
    assert stopped.json()["status"] == "stopped"
    assert client.get("/api/agent/config/active").json()["version"] == 1
    with Session(db.get_engine()) as session:
        v2 = session.scalar(
            select(ConfigVersionRecord).where(ConfigVersionRecord.version == 2)
        )
        assert v2 is not None
        assert v2.status == "rolled_back"

    late = client.post(
        "/api/improver/rounds/RND-1/state",
        json={
            "status": "running",
            "stage": "analyzing",
            "stage_detail": "Late write",
            "add_improver_cost_usd": 0.0,
            "error_message": None,
            "pending_proposal": None,
        },
    )
    assert late.status_code == 409


def test_round_verdict_preservation_stale_cleanup_and_proxy_conflict(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Stop after verdict keeps active version; restart keeps waiting_approval."""
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / "lifecycle2.db"))
    monkeypatch.delenv("MODEL_NAME", raising=False)
    install_fake_jwks(monkeypatch)
    install_test_api_key(monkeypatch)
    db.init_db()
    client = TestClient(app, headers=agent_headers())
    dana = auth_headers(DANA_EMAIL)

    monkeypatch.setattr(
        agent_client,
        "stop_improvement_round",
        lambda *_args: (200, {"status": "stopped"}),
    )

    client.post(
        "/api/improver/rounds",
        json={
            "round_id": "RND-2",
            "thread_id": "thr-2",
            "mode": "manual",
            "auto_session_id": None,
            "started_by": "HND-01",
            "started_by_name": "Dana Whitfield",
        },
    )
    st2 = client.post(
        "/api/improver/rounds/RND-2/state",
        json={
            "status": "waiting_approval",
            "stage": "waiting_config_approval",
            "stage_detail": "Waiting",
            "add_improver_cost_usd": 0.02,
            "error_message": None,
            "pending_proposal": {
                "kind": "config",
                "tool_call_id": "tc-2",
                "proposed_model": "openai/gpt-6-luna",
                "proposed_reasoning_effort": "medium",
                "proposed_text": "Better instructions v2.",
                "reason": "Fix section citation.",
            },
        },
    )
    prop2 = st2.json()["pending_proposal"]["id"]
    client.post(
        f"/api/improver/rounds/RND-2/proposals/{prop2}/decide",
        json={
            "decision": "approve",
            "handler_id": "HND-01",
            "handler_name": "Dana Whitfield",
            "note": "",
        },
    )
    with Session(db.get_engine()) as session:
        _seed_eval_run(
            session,
            _EvalRunSeed(
                run_id="EVL-V1-HO",
                dataset="held_out",
                version=1,
                tiny_only=False,
                is_round_eval=True,
                accuracy=0.68,
                avg_grade=1.60,
                avg_cost=0.002,
            ),
        )
        _seed_eval_run(
            session,
            _EvalRunSeed(
                run_id="EVL-V2-HO",
                dataset="held_out",
                version=2,
                tiny_only=False,
                is_round_eval=True,
                accuracy=0.84,
                avg_grade=2.10,
                avg_cost=0.002,
                round_id="RND-2",
            ),
        )

    verd = client.post("/api/improver/rounds/RND-2/verdict")
    assert verd.status_code == 200
    assert verd.json()["kept"] is True
    assert verd.json()["active_version"] == 2

    # Stop AFTER verdict preserves v2 as active
    client.post("/api/improvement/rounds/RND-2/stop", headers=dana)
    assert client.get("/api/agent/config/active").json()["version"] == 2

    # Stale running cleanup preserves waiting_approval rounds
    client.post(
        "/api/improver/rounds",
        json={
            "round_id": "RND-WAIT",
            "thread_id": "thr-wait",
            "mode": "manual",
            "auto_session_id": None,
            "started_by": "HND-01",
            "started_by_name": "Dana Whitfield",
        },
    )
    client.post(
        "/api/improver/rounds/RND-WAIT/state",
        json={
            "status": "waiting_approval",
            "stage": "waiting_config_approval",
            "stage_detail": "Waiting after restart",
            "add_improver_cost_usd": 0.0,
            "error_message": None,
            "pending_proposal": None,
        },
    )
    stale = client.post("/api/improver/rounds/stop-stale")
    assert stale.status_code == 200
    assert "RND-WAIT" not in stale.json()["stopped_round_ids"]
    assert (
        client.get("/api/improvement/rounds/RND-WAIT", headers=dana).json()["status"]
        == "waiting_approval"
    )

    # Proxy refusal (409) on approve records nothing
    monkeypatch.setattr(
        agent_client,
        "approve_improvement_proposal",
        lambda *_args: (409, {"detail": "A dispatch run (DSP-1) is already running."}),
    )
    refused = client.post("/api/improvement/rounds/RND-WAIT/approve", headers=dana)
    assert refused.status_code == 409
    assert "DSP-1" in refused.json()["detail"]


def _seed_prior_eval_outcomes() -> tuple[list[str], str]:
    """Seed v1/v2 eval runs, manual eval, per-claim deltas, and held-out sentinel."""
    with Session(db.get_engine()) as session:
        eval_templates = list(
            session.scalars(
                select(EvalClaimTemplateRecord)
                .where(EvalClaimTemplateRecord.dataset == "eval")
                .order_by(EvalClaimTemplateRecord.claim_id)
            )
        )[:4]
        ho_template = session.scalar(
            select(EvalClaimTemplateRecord)
            .where(EvalClaimTemplateRecord.dataset == "held_out")
            .order_by(EvalClaimTemplateRecord.claim_id)
        )
        assert ho_template is not None

        for spec in (
            _EvalRunSeed(
                "EVL-V1-EVAL",
                "eval",
                1,
                False,
                True,
                0.75,
                1.80,
                0.002,
                round_id="RND-HIST-1",
            ),
            _EvalRunSeed(
                "EVL-V1-HO",
                "held_out",
                1,
                False,
                True,
                0.80,
                1.90,
                0.002,
                round_id="RND-HIST-1",
            ),
            _EvalRunSeed(
                "EVL-V2-EVAL",
                "eval",
                2,
                False,
                True,
                0.75,
                1.90,
                0.0021,
                round_id="RND-HIST-1",
            ),
            _EvalRunSeed(
                "EVL-V2-HO",
                "held_out",
                2,
                False,
                True,
                0.82,
                1.92,
                0.0021,
                round_id="RND-HIST-1",
            ),
            _EvalRunSeed("EVL-V2-MANUAL", "eval", 2, True, False, 0.80, 2.10, 0.0019),
        ):
            _seed_eval_run(session, spec)

        v1_outcomes = [
            (False, "decline", "wrongful_decline", 0.4),
            (True, "approve", "exact_match", 2.2),
            (True, "approve", "exact_match", 1.0),
            (True, "approve", "exact_match", 2.6),
        ]
        v2_outcomes = [
            (True, "approve", "exact_match", 2.4),
            (False, "decline", "wrongful_decline", 0.3),
            (True, "approve", "exact_match", 2.4),
            (True, "approve", "exact_match", 1.5),
        ]
        for idx, tmpl in enumerate(eval_templates):
            for run_id, outcomes in (
                ("EVL-V1-EVAL", v1_outcomes),
                ("EVL-V2-EVAL", v2_outcomes),
            ):
                ok, dec, mtype, gr = outcomes[idx]
                session.add(
                    AgentRunClaimRecord(
                        run_id=run_id,
                        claim_id=f"{run_id}-{tmpl.claim_id}",
                        source_claim_id=tmpl.claim_id,
                        status="decided",
                        decision=dec,
                        handler_decision="approve",
                        is_right=ok,
                        mistake_type=mtype,
                        judge_grade=gr,
                    )
                )
        session.add(
            AgentRunClaimRecord(
                run_id="EVL-V2-HO",
                claim_id=f"EVL-V2-HO-{ho_template.claim_id}",
                source_claim_id=ho_template.claim_id,
                status="decided",
                decision="decline",
                handler_decision="approve",
                handler_reason="SECRET_HELD_OUT_PRIOR_SENTINEL",
                is_right=False,
                mistake_type="wrongful_decline",
            )
        )
        session.commit()
        return [t.claim_id for t in eval_templates], ho_template.claim_id


def _create_round1_with_rejected_and_approved_v2(client: TestClient) -> None:
    """Create Round 1 with one rejected proposal and one approved v2 candidate."""
    base_instructions = client.get("/api/agent/config/active").json()["instructions"]
    client.post(
        "/api/improver/rounds",
        json={
            "round_id": "RND-HIST-1",
            "thread_id": "thr-hist-1",
            "mode": "manual",
            "auto_session_id": None,
            "started_by": "HND-01",
            "started_by_name": "Dana Whitfield",
        },
    )
    proposals = [
        (
            "tc-rej",
            "medium",
            f"{base_instructions}\n- Too long rule text for specific airports.",
            "First overly broad attempt.",
            "reject",
            "Do not mention specific airports.",
        ),
        (
            "tc-app",
            "low",
            (
                f"{base_instructions}\n"
                "- Check carrier delay proof and verify baggage custody carefully."
            ),
            "Tighten carrier proof and custody check.",
            "approve",
            "",
        ),
    ]
    for tc_id, effort, text, reason, decision, note in proposals:
        st = client.post(
            "/api/improver/rounds/RND-HIST-1/state",
            json={
                "status": "waiting_approval",
                "stage": "waiting_config_approval",
                "stage_detail": "Waiting",
                "add_improver_cost_usd": 0.01,
                "error_message": None,
                "pending_proposal": {
                    "kind": "config",
                    "tool_call_id": tc_id,
                    "proposed_model": "openai/gpt-6-luna",
                    "proposed_reasoning_effort": effort,
                    "proposed_text": text,
                    "reason": reason,
                },
            },
        )
        prop_id = st.json()["pending_proposal"]["id"]
        client.post(
            f"/api/improver/rounds/RND-HIST-1/proposals/{prop_id}/decide",
            json={
                "decision": decision,
                "handler_id": "HND-01",
                "handler_name": "Dana Whitfield",
                "note": note,
            },
        )


def test_optimizer_context_learns_from_prior_tests_without_held_out_leakage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Improver receives prior diffs, claim deltas, manual evals, and rollbacks."""
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / "hist.db"))
    monkeypatch.delenv("MODEL_NAME", raising=False)
    install_fake_jwks(monkeypatch)
    install_test_api_key(monkeypatch)
    db.init_db()
    client = TestClient(app, headers=agent_headers())
    dana = auth_headers(DANA_EMAIL)

    _create_round1_with_rejected_and_approved_v2(client)
    (c0, c1, c2, c3), ho_cid = _seed_prior_eval_outcomes()

    client.post("/api/improver/rounds/RND-HIST-1/verdict")
    client.post(
        "/api/improver/rounds/RND-HIST-1/state",
        json={
            "status": "completed",
            "stage": "completed",
            "stage_detail": "Done",
            "add_improver_cost_usd": 0.0,
            "error_message": None,
            "pending_proposal": None,
        },
    )
    rb = client.post(
        "/api/config-versions/2/rollback",
        json={"reason": "Manual test switch to v2 after Scoreboard check."},
        headers=dana,
    )
    assert rb.status_code == 200

    client.post(
        "/api/improver/rounds",
        json={
            "round_id": "RND-HIST-2",
            "thread_id": "thr-hist-2",
            "mode": "manual",
            "auto_session_id": None,
            "started_by": "HND-01",
            "started_by_name": "Dana Whitfield",
        },
    )
    ctx_res = client.get("/api/improver/rounds/RND-HIST-2/context")
    assert ctx_res.status_code == 200
    ctx = ctx_res.json()

    # 1. Earlier round includes exact candidate diff, eval deltas & rejected feedback
    r1 = ctx["earlier_rounds"][0]
    assert r1["base_version"] == 1
    assert r1["candidate_version"] == 2
    assert "verify baggage custody carefully" in r1["candidate_diff"]
    assert r1["rejected_proposals"][0]["handler_feedback"] == (
        "Do not mention specific airports."
    )
    assert "Too long rule text" in r1["rejected_proposals"][0]["diff_summary"]
    deltas = r1["eval_claim_deltas"]
    assert [d["source_claim_id"] for d in deltas["fixed_claims"]] == [c0]
    assert [d["source_claim_id"] for d in deltas["regressed_claims"]] == [c1]
    assert [d["source_claim_id"] for d in deltas["grade_improved_claims"]] == [c2]
    assert [d["source_claim_id"] for d in deltas["grade_worsened_claims"]] == [c3]

    # 2. Tested versions include v2 and v1 with diffs, scores & manual eval count
    versions_by_num = {v["version"]: v for v in ctx["tested_versions"]}
    assert {1, 2}.issubset(versions_by_num)
    assert versions_by_num[2]["manual_eval_runs_count"] == 1
    assert "verify baggage custody carefully" in versions_by_num[2]["diff_from_parent"]

    # 3. Recent Scoreboard evals include both round and manual runs
    run_ids = {r["run_id"] for r in ctx["recent_scoreboard_evals"]}
    assert {"EVL-V1-EVAL", "EVL-V2-EVAL", "EVL-V2-MANUAL", "EVL-V2-HO"}.issubset(
        run_ids
    )

    # 4. Manual rollbacks are surfaced with handler reason
    assert ctx["manual_rollbacks"][0]["reason"] == (
        "Manual test switch to v2 after Scoreboard check."
    )

    # 5. Strict held-out isolation: zero held-out claim IDs or reasons leak
    blob = json.dumps(ctx)
    assert "SECRET_HELD_OUT_PRIOR_SENTINEL" not in blob
    assert ho_cid not in blob
