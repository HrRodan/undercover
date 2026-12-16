"""Per-claim and aggregated telemetry persistence for the UnderCover backend."""

from contextlib import AbstractContextManager
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import (
    ClaimModelCallRecord,
    ClaimRecord,
    ClaimWorkSegmentRecord,
)
from backend.queries import get_claim_or_404
from backend.schemas import (
    AggregateMetricsSummary,
    ClaimModelCallDetail,
    ClaimWorkSegmentDetail,
    RecordModelCallRequest,
    RecordWorkSegmentRequest,
    TierMetricsBreakdown,
)


def _utc_now() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(UTC).isoformat()


def model_call_to_detail(row: ClaimModelCallRecord) -> ClaimModelCallDetail:
    """Convert a ClaimModelCallRecord ORM row into a ClaimModelCallDetail schema."""
    return ClaimModelCallDetail(
        id=row.id,
        claim_id=row.claim_id,
        run_id=row.run_id,
        attempt_number=row.attempt_number,
        node_name=row.node_name,
        phase=row.phase,
        model_name=row.model_name,
        reasoning_effort=row.reasoning_effort,
        input_tokens=row.input_tokens,
        output_tokens=row.output_tokens,
        reasoning_tokens=row.reasoning_tokens,
        cached_tokens=row.cached_tokens,
        total_tokens=row.total_tokens,
        cost_usd=row.cost_usd,
        duration_seconds=row.duration_seconds,
        created_at=row.created_at,
    )


def work_segment_to_detail(row: ClaimWorkSegmentRecord) -> ClaimWorkSegmentDetail:
    """Convert a ClaimWorkSegmentRecord row into a ClaimWorkSegmentDetail schema."""
    return ClaimWorkSegmentDetail(
        id=row.id,
        claim_id=row.claim_id,
        run_id=row.run_id,
        attempt_number=row.attempt_number,
        phase=row.phase,
        outcome=row.outcome,
        started_at=row.started_at,
        finished_at=row.finished_at,
        duration_seconds=row.duration_seconds,
        model_calls_count=row.model_calls_count,
        tool_calls_count=row.tool_calls_count,
        cost_usd=row.cost_usd,
        total_tokens=row.total_tokens,
    )


def _apply_call_aggregates(
    claim: ClaimRecord, calls: list[ClaimModelCallRecord]
) -> None:
    """Apply call-level totals, averages, and maxima onto a ClaimRecord."""
    if not calls:
        claim.model_calls_count = 0
        claim.input_tokens = 0
        claim.output_tokens = 0
        claim.reasoning_tokens = 0
        claim.cached_tokens = 0
        claim.total_tokens = 0
        claim.total_cost_usd = 0.0
        claim.avg_call_cost_usd = 0.0
        claim.max_call_cost_usd = 0.0
        claim.avg_call_duration_seconds = 0.0
        claim.max_call_duration_seconds = 0.0
        return

    count = len(calls)
    total_cost = sum(float(c.cost_usd) for c in calls)
    total_dur = sum(float(c.duration_seconds) for c in calls)
    latest = calls[-1]
    claim.model_calls_count = count
    claim.input_tokens = sum(int(c.input_tokens) for c in calls)
    claim.output_tokens = sum(int(c.output_tokens) for c in calls)
    claim.reasoning_tokens = sum(int(c.reasoning_tokens) for c in calls)
    claim.cached_tokens = sum(int(c.cached_tokens) for c in calls)
    claim.total_tokens = sum(int(c.total_tokens) for c in calls)
    claim.total_cost_usd = round(total_cost, 6)
    claim.avg_call_cost_usd = round(total_cost / count, 6)
    claim.max_call_cost_usd = round(max(float(c.cost_usd) for c in calls), 6)
    claim.avg_call_duration_seconds = round(total_dur / count, 3)
    claim.max_call_duration_seconds = round(
        max(float(c.duration_seconds) for c in calls), 3
    )
    claim.model_name = latest.model_name
    claim.reasoning_effort = latest.reasoning_effort
    if latest.run_id is not None:
        claim.last_run_id = latest.run_id


def _apply_segment_aggregates(
    claim: ClaimRecord, segments: list[ClaimWorkSegmentRecord]
) -> None:
    """Apply active work-segment duration, tool counts, and timestamps to a claim."""
    if not segments:
        return
    claim.work_duration_seconds = round(
        sum(float(s.duration_seconds) for s in segments), 3
    )
    claim.tool_calls_count = sum(int(s.tool_calls_count) for s in segments)
    claim.started_at = min(s.started_at for s in segments)
    claim.finished_at = max(s.finished_at for s in segments)
    if segments[-1].run_id is not None:
        claim.last_run_id = segments[-1].run_id


def recompute_claim_tracking(session: Session, claim: ClaimRecord) -> None:
    """Recompute persisted tracking columns on a claim from its call/segment rows."""
    calls = list(
        session.scalars(
            select(ClaimModelCallRecord)
            .where(ClaimModelCallRecord.claim_id == claim.claim_id)
            .order_by(ClaimModelCallRecord.id)
        )
    )
    segments = list(
        session.scalars(
            select(ClaimWorkSegmentRecord)
            .where(ClaimWorkSegmentRecord.claim_id == claim.claim_id)
            .order_by(ClaimWorkSegmentRecord.id)
        )
    )
    _apply_call_aggregates(claim, calls)
    if segments:
        _apply_segment_aggregates(claim, segments)
    elif calls:
        claim.work_duration_seconds = round(
            sum(float(c.duration_seconds) for c in calls), 3
        )
        claim.started_at = claim.started_at or calls[0].created_at
        claim.finished_at = calls[-1].created_at


def record_model_call(
    session: Session,
    claim_id: str,
    payload: RecordModelCallRequest,
    write_lock: AbstractContextManager[Any],
) -> ClaimModelCallDetail:
    """Persist one LLM call telemetry row and refresh the claim's aggregated metrics."""
    with write_lock:
        claim = get_claim_or_404(session, claim_id)
        prior_calls = (
            list(
                session.scalars(
                    select(ClaimModelCallRecord)
                    .where(ClaimModelCallRecord.claim_id == claim_id)
                    .order_by(ClaimModelCallRecord.id)
                )
            )
            if claim.model_calls_count > 0
            else []
        )
        now = _utc_now()
        row = ClaimModelCallRecord(
            claim_id=claim_id,
            run_id=payload.run_id,
            attempt_number=max(1, int(payload.attempt_number)),
            node_name=payload.node_name,
            phase=payload.phase,
            model_name=payload.model_name,
            reasoning_effort=payload.reasoning_effort,
            input_tokens=max(0, int(payload.input_tokens)),
            output_tokens=max(0, int(payload.output_tokens)),
            reasoning_tokens=max(0, int(payload.reasoning_tokens)),
            cached_tokens=max(0, int(payload.cached_tokens)),
            total_tokens=max(0, int(payload.total_tokens)),
            cost_usd=round(max(0.0, float(payload.cost_usd)), 6),
            duration_seconds=round(max(0.0, float(payload.duration_seconds)), 3),
            created_at=now,
        )
        session.add(row)
        session.flush()
        prev_call_dur = sum(float(c.duration_seconds) for c in prior_calls)
        all_calls = [*prior_calls, row]
        _apply_call_aggregates(claim, all_calls)
        if (
            claim.started_at is None
            or claim.work_duration_seconds <= prev_call_dur + 1e-6
        ):
            claim.work_duration_seconds = round(
                sum(float(c.duration_seconds) for c in all_calls), 3
            )
            claim.started_at = claim.started_at or all_calls[0].created_at
            claim.finished_at = all_calls[-1].created_at
        claim.updated_at = now
        detail = model_call_to_detail(row)
        session.commit()
        return detail


def record_work_segment(
    session: Session,
    claim_id: str,
    payload: RecordWorkSegmentRequest,
    write_lock: AbstractContextManager[Any],
) -> ClaimWorkSegmentDetail:
    """Persist an active work segment (excluding human wait) and refresh claim stats."""
    with write_lock:
        claim = get_claim_or_404(session, claim_id)
        prior_segments = (
            []
            if claim.is_eval_copy
            else list(
                session.scalars(
                    select(ClaimWorkSegmentRecord)
                    .where(ClaimWorkSegmentRecord.claim_id == claim_id)
                    .order_by(ClaimWorkSegmentRecord.id)
                )
            )
        )
        row = ClaimWorkSegmentRecord(
            claim_id=claim_id,
            run_id=payload.run_id,
            attempt_number=max(1, int(payload.attempt_number)),
            phase=payload.phase,
            outcome=payload.outcome,
            started_at=payload.started_at,
            finished_at=payload.finished_at,
            duration_seconds=round(max(0.0, float(payload.duration_seconds)), 3),
            model_calls_count=max(0, int(payload.model_calls_count)),
            tool_calls_count=max(0, int(payload.tool_calls_count)),
            cost_usd=round(max(0.0, float(payload.cost_usd)), 6),
            total_tokens=max(0, int(payload.total_tokens)),
        )
        session.add(row)
        session.flush()
        _apply_segment_aggregates(claim, [*prior_segments, row])
        claim.updated_at = _utc_now()
        detail = work_segment_to_detail(row)
        session.commit()
        return detail


def list_claim_model_calls(
    session: Session, claim_id: str
) -> list[ClaimModelCallDetail]:
    """Return all recorded LLM calls for a claim in chronological order."""
    get_claim_or_404(session, claim_id)
    rows = session.scalars(
        select(ClaimModelCallRecord)
        .where(ClaimModelCallRecord.claim_id == claim_id)
        .order_by(ClaimModelCallRecord.id)
    )
    return [model_call_to_detail(row) for row in rows]


def _is_tracked_claim(claim: ClaimRecord) -> bool:
    """Return True if a claim has recorded model calls or active work time."""
    return claim.model_calls_count > 0 or claim.work_duration_seconds > 0.0


def _build_tier_breakdown(
    claims: list[ClaimRecord],
) -> list[TierMetricsBreakdown]:
    """Group operational claims by difficulty tier and compute cost/time stats."""
    tiers: list[str] = []
    for claim in claims:
        if claim.tier not in tiers:
            tiers.append(claim.tier)
    result: list[TierMetricsBreakdown] = []
    for tier in tiers:
        tier_claims = [c for c in claims if c.tier == tier]
        tracked = [c for c in tier_claims if _is_tracked_claim(c)]
        n_tracked = len(tracked)
        total_cost = sum(float(c.total_cost_usd) for c in tracked)
        total_tokens = sum(int(c.total_tokens) for c in tracked)
        total_work = sum(float(c.work_duration_seconds) for c in tracked)
        result.append(
            TierMetricsBreakdown(
                tier=tier,
                claim_count=len(tier_claims),
                tracked_claims=n_tracked,
                total_cost_usd=round(total_cost, 6),
                avg_cost_usd=round(total_cost / n_tracked, 6) if n_tracked else 0.0,
                max_cost_usd=round(
                    max((float(c.total_cost_usd) for c in tracked), default=0.0), 6
                ),
                total_tokens=total_tokens,
                avg_tokens=round(total_tokens / n_tracked, 1) if n_tracked else 0.0,
                total_work_seconds=round(total_work, 3),
                avg_work_seconds=round(total_work / n_tracked, 3) if n_tracked else 0.0,
                max_work_seconds=round(
                    max((float(c.work_duration_seconds) for c in tracked), default=0.0),
                    3,
                ),
            )
        )
    return result


def get_metrics_summary(session: Session) -> AggregateMetricsSummary:
    """Compute aggregated tracking metrics across all operational claims."""
    claims = list(
        session.scalars(
            select(ClaimRecord)
            .where(ClaimRecord.is_eval_copy.is_(False))
            .order_by(ClaimRecord.queue_order)
        )
    )
    tracked = [c for c in claims if _is_tracked_claim(c)]
    n_tracked = len(tracked)
    total_calls = sum(int(c.model_calls_count) for c in tracked)
    total_tokens = sum(int(c.total_tokens) for c in tracked)
    total_cost = sum(float(c.total_cost_usd) for c in tracked)
    total_work = sum(float(c.work_duration_seconds) for c in tracked)
    costs = [float(c.total_cost_usd) for c in tracked]
    durations = [float(c.work_duration_seconds) for c in tracked]

    return AggregateMetricsSummary(
        total_claims=len(claims),
        tracked_claims=n_tracked,
        total_model_calls=total_calls,
        avg_model_calls=round(total_calls / n_tracked, 2) if n_tracked else 0.0,
        max_model_calls=max((int(c.model_calls_count) for c in tracked), default=0),
        total_tool_calls=sum(int(c.tool_calls_count) for c in tracked),
        total_input_tokens=sum(int(c.input_tokens) for c in tracked),
        total_output_tokens=sum(int(c.output_tokens) for c in tracked),
        total_reasoning_tokens=sum(int(c.reasoning_tokens) for c in tracked),
        total_cached_tokens=sum(int(c.cached_tokens) for c in tracked),
        total_tokens=total_tokens,
        avg_tokens_per_claim=round(total_tokens / n_tracked, 1) if n_tracked else 0.0,
        max_tokens_per_claim=max((int(c.total_tokens) for c in tracked), default=0),
        total_cost_usd=round(total_cost, 6),
        avg_cost_usd=round(total_cost / n_tracked, 6) if n_tracked else 0.0,
        min_cost_usd=round(min(costs), 6) if costs else 0.0,
        max_cost_usd=round(max(costs), 6) if costs else 0.0,
        total_work_seconds=round(total_work, 3),
        avg_work_seconds=round(total_work / n_tracked, 3) if n_tracked else 0.0,
        min_work_seconds=round(min(durations), 3) if durations else 0.0,
        max_work_seconds=round(max(durations), 3) if durations else 0.0,
        by_tier=_build_tier_breakdown(claims),
    )
