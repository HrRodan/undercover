"""Run lifecycle, per-run aggregations, and deterministic dispatch summaries."""

import threading
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.models import (
    AgentRunClaimRecord,
    AgentRunRecord,
    ClaimModelCallRecord,
    ClaimRecord,
    ClaimWorkSegmentRecord,
)
from backend.schemas import (
    AgentRunDetail,
    AgentRunSummary,
    CreateRunRequest,
    DispatchSummary,
    PendingSignOffItem,
    RunClaimDetail,
)


def _utc_now() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(UTC).isoformat()


def _parse_iso(ts: str | None) -> datetime | None:
    """Parse an ISO-8601 timestamp string or return None."""
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts)
    except ValueError:
        return None


def _run_claim_to_detail(row: AgentRunClaimRecord) -> RunClaimDetail:
    """Convert an AgentRunClaimRecord ORM row into a RunClaimDetail schema."""
    return RunClaimDetail(
        claim_id=row.claim_id,
        source_claim_id=row.source_claim_id,
        status=row.status,
        decision=row.decision,
        payout=row.payout,
        policy_section=row.policy_section,
        reason=row.reason,
        attempts=row.attempts,
        model_calls_count=row.model_calls_count,
        input_tokens=row.input_tokens,
        output_tokens=row.output_tokens,
        reasoning_tokens=row.reasoning_tokens,
        cached_tokens=row.cached_tokens,
        total_tokens=row.total_tokens,
        cost_usd=row.cost_usd,
        work_duration_seconds=row.work_duration_seconds,
        started_at=row.started_at,
        finished_at=row.finished_at,
        handler_decision=row.handler_decision,
        handler_payout=row.handler_payout,
        handler_reason=row.handler_reason,
        handler_reference=row.handler_reference,
        decision_match=row.decision_match,
        is_right=row.is_right,
        mistake_cost=row.mistake_cost,
        mistake_type=row.mistake_type,
        judge_grade=row.judge_grade,
        judge_letter=row.judge_letter,
        judge_same_grounds=row.judge_same_grounds,
        judge_same_section=row.judge_same_section,
        judge_cost_usd=row.judge_cost_usd,
    )


def _run_to_summary(row: AgentRunRecord) -> AgentRunSummary:
    """Convert an AgentRunRecord ORM row into an AgentRunSummary schema."""
    return AgentRunSummary(
        run_id=row.run_id,
        kind=row.kind,
        status=row.status,
        dataset=row.dataset,
        tiny_only=bool(row.tiny_only),
        concurrency=row.concurrency,
        config_version=int(row.config_version),
        improvement_round_id=row.improvement_round_id,
        is_round_eval=bool(row.is_round_eval),
        model_name=row.model_name,
        reasoning_effort=row.reasoning_effort,
        claim_count=row.claim_count,
        completed_count=row.completed_count,
        approved_count=row.approved_count,
        declined_count=row.declined_count,
        referred_count=row.referred_count,
        waiting_sign_off_count=row.waiting_sign_off_count,
        left_for_handler_count=row.left_for_handler_count,
        in_progress_count=row.in_progress_count,
        total_model_calls=row.total_model_calls,
        total_input_tokens=row.total_input_tokens,
        total_output_tokens=row.total_output_tokens,
        total_reasoning_tokens=row.total_reasoning_tokens,
        total_cached_tokens=row.total_cached_tokens,
        total_tokens=row.total_tokens,
        total_cost_usd=row.total_cost_usd,
        avg_cost_per_claim_usd=row.avg_cost_per_claim_usd,
        min_cost_per_claim_usd=row.min_cost_per_claim_usd,
        max_cost_per_claim_usd=row.max_cost_per_claim_usd,
        wall_duration_seconds=row.wall_duration_seconds,
        sum_claim_duration_seconds=row.sum_claim_duration_seconds,
        avg_claim_duration_seconds=row.avg_claim_duration_seconds,
        min_claim_duration_seconds=row.min_claim_duration_seconds,
        max_claim_duration_seconds=row.max_claim_duration_seconds,
        decision_accuracy=row.decision_accuracy,
        accuracy=row.accuracy,
        cost_of_mistakes=row.cost_of_mistakes,
        straight_through_rate=row.straight_through_rate,
        cohens_kappa=row.cohens_kappa,
        precision_approve=row.precision_approve,
        recall_approve=row.recall_approve,
        avg_grade=row.avg_grade,
        graded_count=int(row.graded_count or 0),
        judge_cost_usd=float(row.judge_cost_usd or 0.0),
        started_at=row.started_at,
        finished_at=row.finished_at,
    )


def get_run_or_404(session: Session, run_id: str) -> AgentRunRecord:
    """Fetch an AgentRunRecord by run_id or raise HTTP 404."""
    run = session.scalar(select(AgentRunRecord).where(AgentRunRecord.run_id == run_id))
    if run is None:
        raise HTTPException(status_code=404, detail=f"Run {run_id} not found")
    return run


def _sync_single_run_claim(
    rc: AgentRunClaimRecord,
    claim: ClaimRecord | None,
    calls: list[ClaimModelCallRecord],
    segments: list[ClaimWorkSegmentRecord],
) -> None:
    """Update one AgentRunClaimRecord from its live ClaimRecord and run telemetry."""
    if claim is not None:
        rc.status = claim.status
        rc.decision = claim.decision
        rc.payout = claim.payout
        rc.policy_section = claim.policy_section
        rc.reason = claim.reason
        rc.attempts = claim.attempts
    rc.model_calls_count = len(calls)
    rc.input_tokens = sum(int(c.input_tokens) for c in calls)
    rc.output_tokens = sum(int(c.output_tokens) for c in calls)
    rc.reasoning_tokens = sum(int(c.reasoning_tokens) for c in calls)
    rc.cached_tokens = sum(int(c.cached_tokens) for c in calls)
    rc.total_tokens = sum(int(c.total_tokens) for c in calls)
    rc.cost_usd = round(sum(float(c.cost_usd) for c in calls), 6)
    if segments:
        rc.work_duration_seconds = round(
            sum(float(s.duration_seconds) for s in segments), 3
        )
        rc.started_at = min(s.started_at for s in segments)
        rc.finished_at = max(s.finished_at for s in segments)
    elif calls:
        rc.work_duration_seconds = round(
            sum(float(c.duration_seconds) for c in calls), 3
        )
        rc.started_at = calls[0].created_at
        rc.finished_at = calls[-1].created_at


def _compute_wall_duration(
    run: AgentRunRecord,
    run_claims: list[AgentRunClaimRecord],
    end_fallback: str | None,
) -> float:
    """Compute wall-clock duration from earliest start to latest finish."""
    starts = [
        dt for dt in (_parse_iso(rc.started_at) for rc in run_claims) if dt is not None
    ]
    finishes = [
        dt for dt in (_parse_iso(rc.finished_at) for rc in run_claims) if dt is not None
    ]
    if starts and finishes:
        return round(max(0.0, (max(finishes) - min(starts)).total_seconds()), 3)
    start_dt = _parse_iso(run.started_at)
    end_dt = _parse_iso(run.finished_at or end_fallback)
    if start_dt and end_dt:
        return round(max(0.0, (end_dt - start_dt).total_seconds()), 3)
    return 0.0


def _apply_run_totals(
    run: AgentRunRecord,
    run_claims: list[AgentRunClaimRecord],
    calls: list[ClaimModelCallRecord],
    end_fallback: str | None,
) -> None:
    """Aggregate claim counts, costs, tokens, and durations onto AgentRunRecord."""
    terminal = {"decided", "waiting_for_sign_off", "waiting_for_handler"}
    run.claim_count = len(run_claims)
    run.completed_count = sum(1 for rc in run_claims if rc.status in terminal)
    run.approved_count = sum(1 for rc in run_claims if rc.decision == "approve")
    run.declined_count = sum(1 for rc in run_claims if rc.decision == "decline")
    run.referred_count = sum(1 for rc in run_claims if rc.decision == "refer")
    run.waiting_sign_off_count = sum(
        1 for rc in run_claims if rc.status == "waiting_for_sign_off"
    )
    run.left_for_handler_count = sum(
        1 for rc in run_claims if rc.status == "left_for_handler"
    )
    run.in_progress_count = sum(1 for rc in run_claims if rc.status == "in_progress")

    run.total_model_calls = len(calls)
    run.total_input_tokens = sum(int(c.input_tokens) for c in calls)
    run.total_output_tokens = sum(int(c.output_tokens) for c in calls)
    run.total_reasoning_tokens = sum(int(c.reasoning_tokens) for c in calls)
    run.total_cached_tokens = sum(int(c.cached_tokens) for c in calls)
    run.total_tokens = sum(int(c.total_tokens) for c in calls)
    total_cost = round(sum(float(c.cost_usd) for c in calls), 6)
    run.total_cost_usd = total_cost

    n_claims = len(run_claims)
    costs = [float(rc.cost_usd) for rc in run_claims]
    durations = [float(rc.work_duration_seconds) for rc in run_claims]
    tracked_durs = [d for d in durations if d > 0.0]

    run.avg_cost_per_claim_usd = round(total_cost / n_claims, 6) if n_claims else 0.0
    run.min_cost_per_claim_usd = round(min(costs), 6) if costs else 0.0
    run.max_cost_per_claim_usd = round(max(costs), 6) if costs else 0.0

    sum_dur = round(sum(durations), 3)
    run.sum_claim_duration_seconds = sum_dur
    run.avg_claim_duration_seconds = round(sum_dur / n_claims, 3) if n_claims else 0.0
    run.min_claim_duration_seconds = (
        round(min(tracked_durs), 3) if tracked_durs else 0.0
    )
    run.max_claim_duration_seconds = round(max(durations), 3) if durations else 0.0
    run.wall_duration_seconds = _compute_wall_duration(run, run_claims, end_fallback)


def refresh_run_aggregates(
    session: Session,
    run: AgentRunRecord,
    *,
    end_fallback: str | None = None,
) -> list[AgentRunClaimRecord]:
    """Recompute per-claim and run-level aggregates strictly from DB rows."""
    run_claims = list(
        session.scalars(
            select(AgentRunClaimRecord)
            .where(AgentRunClaimRecord.run_id == run.run_id)
            .order_by(AgentRunClaimRecord.id)
        )
    )
    claim_ids = [rc.claim_id for rc in run_claims]
    claims_by_id: dict[str, ClaimRecord] = {}
    if claim_ids:
        for row in session.scalars(
            select(ClaimRecord).where(ClaimRecord.claim_id.in_(claim_ids))
        ):
            claims_by_id[row.claim_id] = row

    calls = list(
        session.scalars(
            select(ClaimModelCallRecord)
            .where(ClaimModelCallRecord.run_id == run.run_id)
            .order_by(ClaimModelCallRecord.id)
        )
    )
    segments = list(
        session.scalars(
            select(ClaimWorkSegmentRecord)
            .where(ClaimWorkSegmentRecord.run_id == run.run_id)
            .order_by(ClaimWorkSegmentRecord.id)
        )
    )
    calls_by_claim: dict[str, list[ClaimModelCallRecord]] = {}
    for c in calls:
        calls_by_claim.setdefault(c.claim_id, []).append(c)
    segs_by_claim: dict[str, list[ClaimWorkSegmentRecord]] = {}
    for s in segments:
        segs_by_claim.setdefault(s.claim_id, []).append(s)

    for rc in run_claims:
        _sync_single_run_claim(
            rc,
            claims_by_id.get(rc.claim_id),
            calls_by_claim.get(rc.claim_id, []),
            segs_by_claim.get(rc.claim_id, []),
        )
    _apply_run_totals(run, run_claims, calls, end_fallback)
    return run_claims


def _build_dispatch_summary(
    session: Session, run_claims: list[AgentRunClaimRecord]
) -> DispatchSummary:
    """Build the deterministic dispatch summary purely from database records."""
    sign_off_ids = [
        rc.claim_id for rc in run_claims if rc.status == "waiting_for_sign_off"
    ]
    summaries_by_id: dict[str, str] = {}
    if sign_off_ids:
        for c in session.scalars(
            select(ClaimRecord).where(ClaimRecord.claim_id.in_(sign_off_ids))
        ):
            summaries_by_id[c.claim_id] = c.summary

    pending_sign_offs = [
        PendingSignOffItem(
            claim_id=rc.claim_id,
            payout=float(rc.payout or 0.0),
            summary=summaries_by_id.get(rc.claim_id, ""),
        )
        for rc in run_claims
        if rc.status == "waiting_for_sign_off"
    ]
    return DispatchSummary(
        approved_count=sum(1 for rc in run_claims if rc.decision == "approve"),
        declined_count=sum(1 for rc in run_claims if rc.decision == "decline"),
        referred_count=sum(1 for rc in run_claims if rc.decision == "refer"),
        pending_sign_offs=pending_sign_offs,
        left_for_handler_claims=[
            rc.claim_id for rc in run_claims if rc.status == "left_for_handler"
        ],
        in_progress_claims=[
            rc.claim_id for rc in run_claims if rc.status == "in_progress"
        ],
    )


def build_run_detail(
    session: Session, run: AgentRunRecord, run_claims: list[AgentRunClaimRecord]
) -> AgentRunDetail:
    """Serialize an AgentRunRecord with its per-claim rows and deterministic summary."""
    return AgentRunDetail(
        **_run_to_summary(run).model_dump(),
        claims=[_run_claim_to_detail(rc) for rc in run_claims],
        summary=_build_dispatch_summary(session, run_claims),
    )


def create_run(
    session: Session,
    payload: CreateRunRequest,
    write_lock: threading.RLock,
) -> AgentRunDetail:
    """Create a new persisted dispatch or evaluation run record."""
    with write_lock:
        existing = session.scalar(
            select(AgentRunRecord).where(AgentRunRecord.run_id == payload.run_id)
        )
        if existing is not None:
            raise HTTPException(
                status_code=409, detail=f"Run {payload.run_id} already exists"
            )
        now = _utc_now()
        run = AgentRunRecord(
            run_id=payload.run_id,
            kind=payload.kind,
            status="running",
            dataset=payload.dataset,
            tiny_only=payload.tiny_only,
            concurrency=max(1, min(25, int(payload.concurrency))),
            config_version=max(1, int(payload.config_version)),
            model_name=payload.model_name,
            reasoning_effort=payload.reasoning_effort,
            claim_count=len(dict.fromkeys(payload.claim_ids)),
            started_at=now,
            finished_at=None,
        )
        session.add(run)
        for cid in dict.fromkeys(payload.claim_ids):
            claim = session.scalar(
                select(ClaimRecord).where(ClaimRecord.claim_id == cid)
            )
            session.add(
                AgentRunClaimRecord(
                    run_id=payload.run_id,
                    claim_id=cid,
                    status=claim.status if claim is not None else "waiting",
                )
            )
        session.flush()
        run_claims = refresh_run_aggregates(session, run, end_fallback=now)
        session.commit()
        return build_run_detail(session, run, run_claims)


def register_run_claims(
    session: Session,
    run_id: str,
    claim_ids: list[str],
    write_lock: threading.RLock,
) -> AgentRunDetail:
    """Idempotently register claim IDs against an existing run."""
    with write_lock:
        run = get_run_or_404(session, run_id)
        existing_ids = set(
            session.scalars(
                select(AgentRunClaimRecord.claim_id).where(
                    AgentRunClaimRecord.run_id == run_id
                )
            )
        )
        for cid in dict.fromkeys(claim_ids):
            if cid in existing_ids:
                continue
            claim = session.scalar(
                select(ClaimRecord).where(ClaimRecord.claim_id == cid)
            )
            session.add(
                AgentRunClaimRecord(
                    run_id=run_id,
                    claim_id=cid,
                    status=claim.status if claim is not None else "waiting",
                )
            )
            existing_ids.add(cid)
        session.flush()
        run_claims = refresh_run_aggregates(session, run, end_fallback=_utc_now())
        session.commit()
        return build_run_detail(session, run, run_claims)


def finish_run(
    session: Session,
    run_id: str,
    status: str,
    write_lock: threading.RLock,
) -> AgentRunDetail:
    """Finalize a run's aggregates and terminal status."""
    with write_lock:
        run = get_run_or_404(session, run_id)
        now = _utc_now()
        run.status = status
        run.finished_at = now
        run_claims = refresh_run_aggregates(session, run, end_fallback=now)
        session.commit()
        return build_run_detail(session, run, run_claims)


def get_run_detail(
    session: Session, run_id: str, write_lock: threading.RLock
) -> AgentRunDetail:
    """Return full run details, refreshing live aggregates while a run is active."""
    run = get_run_or_404(session, run_id)
    if run.status == "running":
        with write_lock:
            run_claims = refresh_run_aggregates(session, run, end_fallback=_utc_now())
            session.commit()
            return build_run_detail(session, run, run_claims)
    run_claims = list(
        session.scalars(
            select(AgentRunClaimRecord)
            .where(AgentRunClaimRecord.run_id == run_id)
            .order_by(AgentRunClaimRecord.id)
        )
    )
    return build_run_detail(session, run, run_claims)


def list_runs(session: Session, kind: str | None = None) -> list[AgentRunSummary]:
    """Return runs newest first, optionally filtered by run kind."""
    stmt = select(AgentRunRecord).order_by(desc(AgentRunRecord.started_at))
    if kind is not None:
        stmt = stmt.where(AgentRunRecord.kind == kind)
    return [_run_to_summary(row) for row in session.scalars(stmt)]


def stop_running_runs(session: Session, write_lock: threading.RLock) -> list[str]:
    """Mark every run currently in 'running' status as 'stopped'."""
    with write_lock:
        running = list(
            session.scalars(
                select(AgentRunRecord).where(AgentRunRecord.status == "running")
            )
        )
        stopped_ids: list[str] = []
        now = _utc_now()
        for run in running:
            run.status = "stopped"
            run.finished_at = now
            refresh_run_aggregates(session, run, end_fallback=now)
            stopped_ids.append(run.run_id)
        if stopped_ids:
            session.commit()
        return stopped_ids
