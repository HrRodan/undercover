"""Isolated evaluation copy provisioning and backend scoring against answer keys."""

import json
import threading
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend import judge, runs
from backend.models import (
    AgentRunClaimRecord,
    AgentRunRecord,
    ClaimRecord,
    EvalAnswerKeyRecord,
    EvalClaimTemplateRecord,
)
from backend.schemas import (
    AgentRunDetail,
    PrepareEvaluationRequest,
    PrepareEvaluationResponse,
)

WRONGFUL_DECLINE_COST = 1500.0
NEEDLESS_REFERRAL_COST = 50.0
PAYOUT_TOLERANCE = 1.0
_DECISIONS: tuple[str, str, str] = ("approve", "decline", "refer")
_EVAL_QUEUE_ORDER_OFFSET = 100_000


def _utc_now() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(UTC).isoformat()


def _safe_ratio(numerator: float, denominator: float) -> float:
    """Return numerator / denominator or 0.0 when denominator is zero."""
    return float(numerator) / float(denominator) if denominator else 0.0


def _make_copy_id(run_id: str, source_claim_id: str) -> str:
    """Create a unique claim ID for an isolated evaluation copy."""
    suffix = run_id.rsplit("-", maxsplit=1)[-1][:8]
    return f"EVAL-{suffix}-{source_claim_id}"


def prepare_evaluation(
    session: Session,
    payload: PrepareEvaluationRequest,
    write_lock: threading.RLock,
) -> PrepareEvaluationResponse:
    """Create an evaluation run and spawn isolated ClaimRecord copies."""
    with write_lock:
        existing = session.scalar(
            select(AgentRunRecord).where(AgentRunRecord.run_id == payload.run_id)
        )
        if existing is not None:
            raise HTTPException(
                status_code=409, detail=f"Run {payload.run_id} already exists"
            )

        stmt = (
            select(EvalClaimTemplateRecord)
            .where(EvalClaimTemplateRecord.dataset == payload.dataset)
            .order_by(EvalClaimTemplateRecord.sort_order)
        )
        if payload.tiny_only:
            stmt = stmt.where(EvalClaimTemplateRecord.tiny.is_(True))
        templates = list(session.scalars(stmt))
        if not templates:
            raise HTTPException(
                status_code=404,
                detail=f"No evaluation templates for dataset '{payload.dataset}'.",
            )

        now = _utc_now()
        run = AgentRunRecord(
            run_id=payload.run_id,
            kind="evaluation",
            status="running",
            dataset=payload.dataset,
            tiny_only=payload.tiny_only,
            concurrency=max(1, min(25, int(payload.concurrency))),
            config_version=max(1, int(payload.config_version)),
            improvement_round_id=payload.improvement_round_id,
            is_round_eval=bool(payload.is_round_eval),
            model_name=payload.model_name,
            reasoning_effort=payload.reasoning_effort,
            claim_count=len(templates),
            started_at=now,
            finished_at=None,
        )
        session.add(run)

        copy_ids: list[str] = []
        for idx, tmpl in enumerate(templates):
            clm: dict[str, Any] = json.loads(tmpl.claim_json)
            copy_id = _make_copy_id(payload.run_id, tmpl.claim_id)
            copy_ids.append(copy_id)
            session.add(
                ClaimRecord(
                    claim_id=copy_id,
                    queue_order=_EVAL_QUEUE_ORDER_OFFSET + idx,
                    tier=tmpl.tier,
                    thread_id=copy_id,
                    policy_id=str(clm["policy_id"]),
                    customer_id=str(clm["customer_id"]),
                    claim_type=str(clm["claim_type"]),
                    submitted_on=str(clm["submitted_on"]),
                    incident_date=str(clm["incident_date"]),
                    incident_location=str(clm["incident_location"]),
                    summary=str(clm["summary"]),
                    story=str(clm["story"]),
                    items_json=json.dumps(clm["items"]),
                    amount_claimed=float(clm["amount_claimed"]),
                    documents_json=json.dumps(clm["documents"]),
                    status="waiting",
                    decision=None,
                    payout=None,
                    policy_section=None,
                    reason=None,
                    payment_status="unpaid",
                    amount_paid=0.0,
                    signed_off_by=None,
                    signed_off_at=None,
                    handler_note=None,
                    attempts=0,
                    sections_read_json="[]",
                    updated_at=None,
                    is_eval_copy=True,
                    eval_run_id=payload.run_id,
                    last_run_id=payload.run_id,
                )
            )
            session.add(
                AgentRunClaimRecord(
                    run_id=payload.run_id,
                    claim_id=copy_id,
                    source_claim_id=tmpl.claim_id,
                    status="waiting",
                )
            )
        session.commit()
        return PrepareEvaluationResponse(
            run_id=payload.run_id,
            dataset=payload.dataset,
            tiny_only=payload.tiny_only,
            claim_ids=copy_ids,
        )


def _score_one_claim(
    agent_dec: str,
    agent_pay: float,
    handler_dec: str,
    handler_pay: float,
) -> tuple[bool, bool, float, str]:
    """Return (decision_match, is_right, mistake_cost, mistake_type)."""
    decision_match = agent_dec == handler_dec
    right = decision_match and abs(agent_pay - handler_pay) <= PAYOUT_TOLERANCE
    if right:
        return True, True, 0.0, "exact_match"
    if decision_match:
        diff = round(abs(agent_pay - handler_pay), 2) if agent_dec == "approve" else 0.0
        return True, False, diff, "wrong_payout"
    if agent_dec == "decline":
        return False, False, WRONGFUL_DECLINE_COST, "wrongful_decline"
    if agent_dec == "approve":
        return False, False, round(agent_pay, 2), "wrongful_payment"
    return False, False, NEEDLESS_REFERRAL_COST, "needless_referral"


def _cohens_kappa(pairs: list[tuple[str, str]]) -> float:
    """Compute Cohen's kappa over (handler_decision, agent_decision) pairs."""
    total = len(pairs)
    if total == 0:
        return 0.0
    observed = sum(1 for h, a in pairs if h == a) / total
    expected = 0.0
    for dec in _DECISIONS:
        h_share = sum(1 for h, _ in pairs if h == dec) / total
        a_share = sum(1 for _, a in pairs if a == dec) / total
        expected += h_share * a_share
    if expected >= 1.0:
        return 1.0 if observed >= 1.0 else 0.0
    return (observed - expected) / (1.0 - expected)


def _apply_eval_scores(
    run: AgentRunRecord,
    run_claims: list[AgentRunClaimRecord],
    keys_by_id: dict[str, EvalAnswerKeyRecord],
) -> None:
    """Score every claim in run_claims against keys_by_id and populate run metrics."""
    pairs: list[tuple[str, str]] = []
    decision_matches = 0
    exact_matches = 0
    straight_through = 0
    total_mistake_cost = 0.0
    agent_approves = 0
    handler_approves = 0
    matched_approves = 0

    for rc in run_claims:
        source_id = rc.source_claim_id or rc.claim_id
        key = keys_by_id.get(source_id)
        if key is None:
            continue
        effective_dec = rc.decision if rc.decision in _DECISIONS else "refer"
        effective_pay = (
            round(float(rc.payout or 0.0), 2) if effective_dec == "approve" else 0.0
        )
        d_match, is_ok, m_cost, m_type = _score_one_claim(
            effective_dec, effective_pay, key.decision, float(key.payout)
        )
        rc.handler_decision = key.decision
        rc.handler_payout = round(float(key.payout), 2)
        rc.handler_reason = key.reason
        rc.handler_reference = key.reference
        rc.decision_match = d_match
        rc.is_right = is_ok
        rc.mistake_cost = m_cost
        rc.mistake_type = m_type

        pairs.append((key.decision, effective_dec))
        decision_matches += int(d_match)
        exact_matches += int(is_ok)
        straight_through += int(effective_dec != "refer")
        total_mistake_cost += m_cost
        if effective_dec == "approve":
            agent_approves += 1
        if key.decision == "approve":
            handler_approves += 1
        if effective_dec == "approve" and key.decision == "approve":
            matched_approves += 1

    total = len(pairs)
    run.decision_accuracy = round(_safe_ratio(decision_matches, total), 4)
    run.accuracy = round(_safe_ratio(exact_matches, total), 4)
    run.cost_of_mistakes = round(total_mistake_cost, 2)
    run.straight_through_rate = round(_safe_ratio(straight_through, total), 4)
    run.cohens_kappa = round(_cohens_kappa(pairs), 4)
    run.precision_approve = round(_safe_ratio(matched_approves, agent_approves), 4)
    run.recall_approve = round(_safe_ratio(matched_approves, handler_approves), 4)


def _build_judge_inputs(
    run_claims: list[AgentRunClaimRecord],
    keys_by_id: dict[str, EvalAnswerKeyRecord],
) -> list[judge.JudgeClaimInput]:
    """Construct judge inputs for every evaluation claim with a reference key."""
    inputs: list[judge.JudgeClaimInput] = []
    for rc in run_claims:
        source_id = rc.source_claim_id or rc.claim_id
        key = keys_by_id.get(source_id)
        if key is None:
            continue
        inputs.append(
            judge.JudgeClaimInput(
                claim_id=rc.claim_id,
                agent_decision=rc.decision,
                agent_rationale=rc.reason,
                agent_section=rc.policy_section,
                handler_decision=key.decision,
                handler_reason=key.reason,
                handler_reference=key.reference,
            )
        )
    return inputs


def _apply_judge_grades(
    run: AgentRunRecord,
    run_claims: list[AgentRunClaimRecord],
    grades_by_claim: dict[str, judge.JudgeClaimResult],
) -> None:
    """Persist per-claim judge grades and run-level avg_grade and judge_cost_usd."""
    graded_scores: list[float] = []
    total_judge_cost = 0.0
    for rc in run_claims:
        res = grades_by_claim.get(rc.claim_id)
        if res is None:
            continue
        rc.judge_grade = res.grade
        rc.judge_letter = res.letter
        rc.judge_same_grounds = res.same_grounds
        rc.judge_same_section = res.same_section
        rc.judge_cost_usd = res.cost_usd
        total_judge_cost += float(res.cost_usd)
        if res.grade is not None:
            graded_scores.append(float(res.grade))

    run.graded_count = len(graded_scores)
    run.avg_grade = (
        round(sum(graded_scores) / len(graded_scores), 4) if graded_scores else None
    )
    run.judge_cost_usd = round(total_judge_cost, 6)


def score_evaluation(
    session: Session,
    run_id: str,
    status: str,
    write_lock: threading.RLock,
) -> AgentRunDetail:
    """Finalize an evaluation run, score against keys, and grade explanations."""
    with write_lock:
        run = runs.get_run_or_404(session, run_id)
        if run.kind != "evaluation":
            raise HTTPException(
                status_code=409,
                detail=f"Run {run_id} is not an evaluation run.",
            )
        now = _utc_now()
        run.status = status
        run.finished_at = now
        run_claims = runs.refresh_run_aggregates(session, run, end_fallback=now)

        keys = list(
            session.scalars(
                select(EvalAnswerKeyRecord).where(
                    EvalAnswerKeyRecord.dataset == (run.dataset or "eval")
                )
            )
        )
        keys_by_id = {k.claim_id: k for k in keys}
        _apply_eval_scores(run, run_claims, keys_by_id)
        judge_inputs = _build_judge_inputs(run_claims, keys_by_id)
        session.commit()

    grades_by_claim = judge.grade_evaluation_claims(judge_inputs)

    with write_lock:
        run = runs.get_run_or_404(session, run_id)
        run_claims = list(
            session.scalars(
                select(AgentRunClaimRecord)
                .where(AgentRunClaimRecord.run_id == run_id)
                .order_by(AgentRunClaimRecord.id)
            )
        )
        _apply_judge_grades(run, run_claims, grades_by_claim)
        session.commit()
        return runs.build_run_detail(session, run, run_claims)
