"""Self-improvement governance, spending guardrails, and Optimizer context."""

import json
import threading
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend import config_versions, settings_store
from backend.models import (
    AgentRunClaimRecord,
    AgentRunRecord,
    AutoImprovementSessionRecord,
    ClaimModelCallRecord,
    ClaimRecord,
    ConfigRollbackRecord,
    ConfigVersionRecord,
    ImprovementProposalRecord,
    ImprovementRoundRecord,
    RecipeVersionRecord,
)
from backend.schemas import (
    AgentRuntimeConfig,
    AllowedModelWithEstimate,
    AutoImprovementSessionDetail,
    ClaimDeltaSummary,
    ConfigRollbackDetail,
    CreateAutoSessionInternalRequest,
    CreateRoundInternalRequest,
    DecideProposalRequest,
    EarlierRoundSummary,
    EvalBudgetCheckRequest,
    EvalBudgetCheckResponse,
    EvalClaimDeltas,
    EvalDiagnosticClaim,
    EvalSetDiagnostics,
    ImprovementProposalDetail,
    ImprovementRoundDetail,
    OptimizerContextResponse,
    PendingProposalInput,
    PlatformSettingsDetail,
    ScoreboardEvalSummary,
    StopStaleRoundsResponse,
    TestedVersionSummary,
    UpdateAutoSessionInternalRequest,
    UpdateRoundStateRequest,
    VerdictResponse,
    VersionScoreSummary,
)

KEEP_RULE_TEXT = (
    "A new version is kept when it meets the objectives on the held-out set, "
    "at least one score improves by more than the noise, and none gets worse "
    "by more than the tolerance."
)
_OPEN_ROUND_STATUSES = ("running", "waiting_approval")
_TERMINAL_ROUND_STATUSES = ("completed", "stopped", "failed")
_DEFAULT_EST_COST_PER_CLAIM = 0.002
_THREE_RUN_CLAIMS = 75
_WEAKEST_RIGHT_LIMIT = 5
_MAX_DIFF_CHARS = 4000
_MAX_REJECTED_DIFF_CHARS = 1500
_MAX_TESTED_VERSIONS = 15
_MAX_EARLIER_ROUNDS = 15
_MAX_RECENT_EVALS = 25
_MAX_MANUAL_ROLLBACKS = 10
_SIGNIFICANT_GRADE_DELTA = 0.5


def _utc_now() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(UTC).isoformat()


def get_version_scores(
    session: Session, version: int
) -> dict[str, VersionScoreSummary | None]:
    """Return whole-set round-eval score averages for eval and held_out sets."""
    return {
        "eval": config_versions.aggregate_version_scores(session, version, "eval"),
        "held_out": config_versions.aggregate_version_scores(
            session, version, "held_out"
        ),
    }


def compare_scores(
    new: VersionScoreSummary,
    old: VersionScoreSummary,
    settings: PlatformSettingsDetail,
) -> tuple[list[str], list[str]]:
    """Return (better, worse) measure names using differences and relative ratios."""
    better: list[str] = []
    worse: list[str] = []

    diff_checks = [
        (
            "accuracy",
            new.accuracy,
            old.accuracy,
            settings.noise_accuracy,
            settings.tolerance_accuracy,
        ),
        ("grade", new.grade, old.grade, settings.noise_grade, settings.tolerance_grade),
    ]
    for name, new_val, old_val, noise, tol in diff_checks:
        if new_val is None or old_val is None:
            continue
        if new_val > old_val + noise:
            better.append(name)
        if new_val < old_val - tol:
            worse.append(name)

    ratio_checks = [
        (
            "cost_per_claim",
            new.cost_per_claim,
            old.cost_per_claim,
            settings.noise_cost_per_claim,
            settings.tolerance_cost_per_claim,
        ),
        (
            "seconds_per_claim",
            new.seconds_per_claim,
            old.seconds_per_claim,
            settings.noise_seconds_per_claim,
            settings.tolerance_seconds_per_claim,
        ),
    ]
    for name, new_val, old_val, noise, tol in ratio_checks:
        if new_val is None or old_val is None or old_val <= 0.0:
            continue
        if new_val < old_val * (1.0 - noise):
            better.append(name)
        if new_val > old_val * (1.0 + tol):
            worse.append(name)

    return better, worse


def keep_or_roll_back(
    new: VersionScoreSummary | None,
    old: VersionScoreSummary | None,
    settings: PlatformSettingsDetail,
) -> tuple[bool, str]:
    """Decide whether to keep a candidate version from its held-out scores."""
    if new is None or new.accuracy is None:
        return False, "held-out evaluation scores were incomplete"
    if new.grade is None:
        return False, "explanation grade was unavailable on the held-out set"

    missed: list[str] = []
    if new.accuracy < settings.objective_accuracy:
        missed.append("accuracy")
    if new.grade < settings.objective_grade:
        missed.append("grade")
    if missed:
        return False, f"it missed the objectives on {', '.join(missed)}"

    if old is None or old.accuracy is None or old.grade is None:
        return True, "met objectives without a complete baseline grade"

    better, worse = compare_scores(new, old, settings)
    if worse:
        decision = (False, f"{', '.join(worse)} got worse")
    elif not better:
        decision = (False, "no score improved by more than the noise")
    else:
        decision = (True, f"{', '.join(better)} improved")
    return decision


def _max_observed_cost_per_claim(
    session: Session, model_name: str | None = None
) -> float | None:
    """Return the highest observed avg_cost_per_claim_usd across completed eval runs."""
    stmt = select(AgentRunRecord.avg_cost_per_claim_usd).where(
        AgentRunRecord.kind == "evaluation",
        AgentRunRecord.avg_cost_per_claim_usd > 0.0,
    )
    if model_name is not None:
        stmt = stmt.where(AgentRunRecord.model_name == model_name)
    values = [float(v) for v in session.scalars(stmt) if v is not None]
    return max(values) if values else None


def estimate_cost_per_claim(session: Session, model_name: str) -> float:
    """Estimate worst-case per-claim cost from history or allowed-model pricing."""
    observed = _max_observed_cost_per_claim(session, model_name=model_name)
    if observed is not None:
        return round(observed, 6)

    current_cfg = config_versions.get_active_config_record(session)
    current_cost = _max_observed_cost_per_claim(session, model_name=current_cfg.model)
    if current_cost is None:
        current_cost = (
            _max_observed_cost_per_claim(session) or _DEFAULT_EST_COST_PER_CLAIM
        )

    models = {m.model: m for m in settings_store.get_allowed_models()}
    cur_meta = models.get(current_cfg.model)
    new_meta = models.get(model_name)
    if cur_meta is None or new_meta is None:
        return round(current_cost, 6)

    in_ratio = (
        new_meta.input_price_per_million / cur_meta.input_price_per_million
        if cur_meta.input_price_per_million > 0.0
        else 1.0
    )
    out_ratio = (
        new_meta.output_price_per_million / cur_meta.output_price_per_million
        if cur_meta.output_price_per_million > 0.0
        else 1.0
    )
    scale = max(
        in_ratio, out_ratio, 1.0 if in_ratio == 0.0 and out_ratio == 0.0 else 0.0
    )
    return round(current_cost * scale, 6)


def estimate_eval_cost(session: Session, model_name: str, claim_count: int) -> float:
    """Estimate cost of running claim_count claims with model_name."""
    if claim_count <= 0:
        return 0.0
    return round(estimate_cost_per_claim(session, model_name) * claim_count, 6)


def compute_live_round_spend(
    session: Session, rnd: ImprovementRoundRecord
) -> tuple[float, float, float, float]:
    """Compute (improver_usd, eval_usd, judge_usd, total_usd) live from DB rows."""
    round_runs = list(
        session.scalars(
            select(AgentRunRecord).where(
                AgentRunRecord.improvement_round_id == rnd.round_id
            )
        )
    )
    run_ids = [r.run_id for r in round_runs]
    eval_usd = 0.0
    if run_ids:
        call_costs = list(
            session.scalars(
                select(ClaimModelCallRecord.cost_usd).where(
                    ClaimModelCallRecord.run_id.in_(run_ids)
                )
            )
        )
        call_sum = sum(float(c or 0.0) for c in call_costs)
        run_sum = sum(float(r.total_cost_usd or 0.0) for r in round_runs)
        eval_usd = max(call_sum, run_sum)
    judge_usd = sum(float(r.judge_cost_usd or 0.0) for r in round_runs)
    improver_usd = float(rnd.improver_cost_usd or 0.0)
    total_usd = improver_usd + eval_usd + judge_usd
    return (
        round(improver_usd, 6),
        round(eval_usd, 6),
        round(judge_usd, 6),
        round(total_usd, 6),
    )


def _sync_round_spend(session: Session, rnd: ImprovementRoundRecord) -> None:
    """Refresh persisted spend columns on an ImprovementRoundRecord."""
    imp, ev, jdg, tot = compute_live_round_spend(session, rnd)
    rnd.improver_cost_usd = imp
    rnd.eval_cost_usd = ev
    rnd.judge_cost_usd = jdg
    rnd.total_cost_usd = tot
    if rnd.auto_session_id:
        auto_sess = session.scalar(
            select(AutoImprovementSessionRecord).where(
                AutoImprovementSessionRecord.session_id == rnd.auto_session_id
            )
        )
        if auto_sess is not None:
            session_rounds = list(
                session.scalars(
                    select(ImprovementRoundRecord).where(
                        ImprovementRoundRecord.auto_session_id == rnd.auto_session_id
                    )
                )
            )
            auto_sess.total_cost_usd = round(
                sum(float(r.total_cost_usd or 0.0) for r in session_rounds), 6
            )


def _parse_settings(raw: str) -> PlatformSettingsDetail:
    """Deserialize frozen PlatformSettingsDetail JSON from a round record."""
    return PlatformSettingsDetail.model_validate_json(raw)


def _parse_score_json(raw: str | None) -> VersionScoreSummary | None:
    """Deserialize optional VersionScoreSummary JSON."""
    if not raw:
        return None
    return VersionScoreSummary.model_validate_json(raw)


def _proposal_to_detail(row: ImprovementProposalRecord) -> ImprovementProposalDetail:
    """Serialize an ImprovementProposalRecord with its structured TextDiffDetail."""
    kind = "recipe" if row.kind == "recipe" else "config"
    return ImprovementProposalDetail(
        id=row.id,
        round_id=row.round_id,
        kind=kind,
        status=row.status,
        tool_call_id=row.tool_call_id,
        proposed_model=row.proposed_model,
        proposed_reasoning_effort=row.proposed_reasoning_effort,
        proposed_text=row.proposed_text,
        base_model=row.base_model,
        base_reasoning_effort=row.base_reasoning_effort,
        reason=row.reason,
        decision_by=row.decision_by,
        decision_by_name=row.decision_by_name,
        decision_note=row.decision_note,
        resulting_version=row.resulting_version,
        diff=config_versions.compute_text_diff(row.base_text, row.proposed_text),
        created_at=row.created_at,
        decided_at=row.decided_at,
    )


def _round_to_detail(
    session: Session, row: ImprovementRoundRecord
) -> ImprovementRoundDetail:
    """Serialize an ImprovementRoundRecord with live spend and all proposals."""
    imp, ev, jdg, tot = compute_live_round_spend(session, row)
    prop_rows = list(
        session.scalars(
            select(ImprovementProposalRecord)
            .where(ImprovementProposalRecord.round_id == row.round_id)
            .order_by(ImprovementProposalRecord.id)
        )
    )
    proposals = [_proposal_to_detail(p) for p in prop_rows]
    pending = next((p for p in reversed(proposals) if p.status == "pending"), None)
    return ImprovementRoundDetail(
        round_id=row.round_id,
        round_number=int(row.round_number),
        thread_id=row.thread_id,
        mode=row.mode,
        auto_session_id=row.auto_session_id,
        status=row.status,
        stage=row.stage,
        stage_detail=row.stage_detail,
        base_version=int(row.base_version),
        candidate_version=row.candidate_version,
        recipe_version=int(row.recipe_version),
        new_recipe_version=row.new_recipe_version,
        started_by=row.started_by,
        started_by_name=row.started_by_name,
        kept=row.kept,
        verdict_reason=row.verdict_reason,
        held_out_before=_parse_score_json(row.held_out_before_json),
        held_out_after=_parse_score_json(row.held_out_after_json),
        settings_snapshot=_parse_settings(row.settings_snapshot_json),
        improver_cost_usd=imp,
        eval_cost_usd=ev,
        judge_cost_usd=jdg,
        total_cost_usd=tot,
        error_message=row.error_message,
        pending_proposal=pending,
        proposals=proposals,
        started_at=row.started_at,
        finished_at=row.finished_at,
    )


def _auto_session_to_detail(
    row: AutoImprovementSessionRecord,
) -> AutoImprovementSessionDetail:
    """Serialize an AutoImprovementSessionRecord."""
    return AutoImprovementSessionDetail(
        session_id=row.session_id,
        status=row.status,
        target_rounds=int(row.target_rounds),
        completed_rounds=int(row.completed_rounds),
        allow_auto_recipe=bool(row.allow_auto_recipe),
        started_by=row.started_by,
        started_by_name=row.started_by_name,
        stop_reason=row.stop_reason,
        total_cost_usd=float(row.total_cost_usd or 0.0),
        started_at=row.started_at,
        finished_at=row.finished_at,
    )


def _get_round_or_404(session: Session, round_id: str) -> ImprovementRoundRecord:
    """Fetch an ImprovementRoundRecord or raise 404."""
    row = session.scalar(
        select(ImprovementRoundRecord).where(
            ImprovementRoundRecord.round_id == round_id
        )
    )
    if row is None:
        raise HTTPException(
            status_code=404, detail=f"Improvement round {round_id} not found."
        )
    return row


def list_rounds(session: Session) -> list[ImprovementRoundDetail]:
    """Return all improvement rounds ordered newest first."""
    rows = list(
        session.scalars(
            select(ImprovementRoundRecord).order_by(
                desc(ImprovementRoundRecord.round_number)
            )
        )
    )
    return [_round_to_detail(session, r) for r in rows]


def get_round_detail(session: Session, round_id: str) -> ImprovementRoundDetail:
    """Return one improvement round with full proposal diffs."""
    return _round_to_detail(session, _get_round_or_404(session, round_id))


def get_active_auto_session(
    session: Session,
) -> AutoImprovementSessionDetail | None:
    """Return the active (running) Auto Mode session, or latest if none running."""
    active = session.scalar(
        select(AutoImprovementSessionRecord)
        .where(AutoImprovementSessionRecord.status == "running")
        .order_by(desc(AutoImprovementSessionRecord.started_at))
    )
    if active is None:
        return None
    return _auto_session_to_detail(active)


def create_auto_session(
    session: Session,
    payload: CreateAutoSessionInternalRequest,
    write_lock: threading.RLock,
) -> AutoImprovementSessionDetail:
    """Register a new multi-round Auto Mode session, refusing if one is already open."""
    with write_lock:
        open_round = session.scalar(
            select(ImprovementRoundRecord).where(
                ImprovementRoundRecord.status.in_(_OPEN_ROUND_STATUSES)
            )
        )
        if open_round is not None:
            raise HTTPException(
                status_code=409,
                detail=f"Improvement round {open_round.round_id} is still open.",
            )
        open_auto = session.scalar(
            select(AutoImprovementSessionRecord).where(
                AutoImprovementSessionRecord.status == "running"
            )
        )
        if open_auto is not None:
            raise HTTPException(
                status_code=409,
                detail=f"Auto session {open_auto.session_id} is already running.",
            )
        row = AutoImprovementSessionRecord(
            session_id=payload.session_id,
            status="running",
            target_rounds=payload.target_rounds,
            completed_rounds=0,
            allow_auto_recipe=payload.allow_auto_recipe,
            started_by=payload.started_by,
            started_by_name=payload.started_by_name,
            stop_reason=None,
            total_cost_usd=0.0,
            started_at=_utc_now(),
            finished_at=None,
        )
        session.add(row)
        session.commit()
        session.refresh(row)
        return _auto_session_to_detail(row)


def update_auto_session(
    session: Session,
    session_id: str,
    payload: UpdateAutoSessionInternalRequest,
    write_lock: threading.RLock,
) -> AutoImprovementSessionDetail:
    """Update an Auto Mode session's status, completed count, and stop reason."""
    with write_lock:
        row = session.scalar(
            select(AutoImprovementSessionRecord).where(
                AutoImprovementSessionRecord.session_id == session_id
            )
        )
        if row is None:
            raise HTTPException(
                status_code=404, detail=f"Auto session {session_id} not found."
            )
        if row.status == "stopped" and payload.status != "stopped":
            raise HTTPException(
                status_code=409, detail=f"Auto session {session_id} has been stopped."
            )
        row.status = payload.status
        row.completed_rounds = payload.completed_rounds
        row.stop_reason = payload.stop_reason
        if payload.status in _TERMINAL_ROUND_STATUSES and row.finished_at is None:
            row.finished_at = _utc_now()
        session.commit()
        session.refresh(row)
        return _auto_session_to_detail(row)


def create_round(
    session: Session,
    payload: CreateRoundInternalRequest,
    write_lock: threading.RLock,
) -> ImprovementRoundDetail:
    """Start a new round, enforcing single open round and snapshotting settings."""
    with write_lock:
        open_round = session.scalar(
            select(ImprovementRoundRecord).where(
                ImprovementRoundRecord.status.in_(_OPEN_ROUND_STATUSES)
            )
        )
        if open_round is not None:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Improvement round {open_round.round_id} "
                    f"(Round {open_round.round_number}) is already open."
                ),
            )
        latest_num = (
            session.scalar(
                select(ImprovementRoundRecord.round_number).order_by(
                    desc(ImprovementRoundRecord.round_number)
                )
            )
            or 0
        )
        current_cfg = config_versions.get_active_config_record(session)
        current_rec = session.scalar(
            select(RecipeVersionRecord).where(RecipeVersionRecord.is_current.is_(True))
        )
        settings_snap = settings_store.get_settings(session)
        row = ImprovementRoundRecord(
            round_id=payload.round_id,
            round_number=int(latest_num) + 1,
            thread_id=payload.thread_id,
            mode=payload.mode,
            auto_session_id=payload.auto_session_id,
            status="running",
            stage="baseline",
            stage_detail="Checking baseline evaluations for current version",
            base_version=current_cfg.version,
            candidate_version=None,
            recipe_version=current_rec.version if current_rec is not None else 1,
            new_recipe_version=None,
            started_by=payload.started_by,
            started_by_name=payload.started_by_name,
            kept=None,
            verdict_reason=None,
            held_out_before_json=None,
            held_out_after_json=None,
            settings_snapshot_json=settings_snap.model_dump_json(),
            improver_cost_usd=0.0,
            eval_cost_usd=0.0,
            judge_cost_usd=0.0,
            total_cost_usd=0.0,
            error_message=None,
            started_at=_utc_now(),
            finished_at=None,
        )
        session.add(row)
        session.commit()
        session.refresh(row)
        return _round_to_detail(session, row)


def _create_pending_proposal(
    session: Session,
    rnd: ImprovementRoundRecord,
    proposal_in: PendingProposalInput,
) -> None:
    """Create a pending proposal snapshotted against current instructions or recipe."""
    if proposal_in.kind == "config":
        current_cfg = config_versions.get_active_config_record(session)
        base_text = current_cfg.instructions
        base_model: str | None = current_cfg.model
        base_effort: str | None = current_cfg.reasoning_effort
    else:
        current_rec = session.scalar(
            select(RecipeVersionRecord).where(RecipeVersionRecord.is_current.is_(True))
        )
        base_text = current_rec.content if current_rec is not None else ""
        base_model = None
        base_effort = None

    session.add(
        ImprovementProposalRecord(
            round_id=rnd.round_id,
            kind=proposal_in.kind,
            status="pending",
            tool_call_id=proposal_in.tool_call_id,
            proposed_model=proposal_in.proposed_model,
            proposed_reasoning_effort=proposal_in.proposed_reasoning_effort,
            proposed_text=proposal_in.proposed_text,
            base_text=base_text,
            base_model=base_model,
            base_reasoning_effort=base_effort,
            reason=proposal_in.reason,
            decision_by=None,
            decision_by_name=None,
            decision_note=None,
            resulting_version=None,
            created_at=_utc_now(),
            decided_at=None,
        )
    )


def update_round_state(
    session: Session,
    round_id: str,
    payload: UpdateRoundStateRequest,
    write_lock: threading.RLock,
) -> ImprovementRoundDetail:
    """Update stage, status, cost, or pending proposal; refuse writes if stopped."""
    with write_lock:
        rnd = _get_round_or_404(session, round_id)
        if rnd.status == "stopped":
            raise HTTPException(
                status_code=409,
                detail=f"Round {round_id} was stopped and cannot be updated.",
            )
        rnd.status = payload.status
        rnd.stage = payload.stage
        rnd.stage_detail = payload.stage_detail
        if payload.add_improver_cost_usd > 0.0:
            rnd.improver_cost_usd = round(
                float(rnd.improver_cost_usd or 0.0)
                + float(payload.add_improver_cost_usd),
                6,
            )
        if payload.error_message is not None:
            rnd.error_message = payload.error_message
        if payload.pending_proposal is not None:
            _create_pending_proposal(session, rnd, payload.pending_proposal)
        if payload.status in _TERMINAL_ROUND_STATUSES and rnd.finished_at is None:
            rnd.finished_at = _utc_now()
        _sync_round_spend(session, rnd)
        session.commit()
        session.refresh(rnd)
        return _round_to_detail(session, rnd)


def decide_proposal(
    session: Session,
    round_id: str,
    proposal_id: int,
    payload: DecideProposalRequest,
    write_lock: threading.RLock,
) -> ImprovementRoundDetail:
    """Record approval or rejection on a pending proposal and version if approved."""
    with write_lock:
        rnd = _get_round_or_404(session, round_id)
        if rnd.status == "stopped":
            raise HTTPException(
                status_code=409,
                detail=f"Improvement round {round_id} was stopped.",
            )
        prop = session.scalar(
            select(ImprovementProposalRecord).where(
                ImprovementProposalRecord.id == proposal_id,
                ImprovementProposalRecord.round_id == round_id,
            )
        )
        if prop is None:
            raise HTTPException(
                status_code=404,
                detail=f"Proposal {proposal_id} not found on round {round_id}.",
            )
        if prop.status != "pending":
            raise HTTPException(
                status_code=409,
                detail=f"Proposal {proposal_id} is already {prop.status}.",
            )

        now = _utc_now()
        prop.decision_by = payload.handler_id
        prop.decision_by_name = payload.handler_name
        prop.decision_note = payload.note.strip() or None
        prop.decided_at = now

        if payload.decision == "approve":
            prop.status = "approved"
            if prop.kind == "config":
                spec = config_versions.NewConfigVersionSpec(
                    parent_version=rnd.base_version,
                    instructions=prop.proposed_text,
                    model=prop.proposed_model or "",
                    reasoning_effort=prop.proposed_reasoning_effort or "low",
                    reason=prop.reason,
                    source="auto" if rnd.mode == "auto" else "improver",
                    proposed_by="Improver Agent",
                    approved_by=payload.handler_id,
                    approved_by_name=payload.handler_name,
                    round_id=round_id,
                )
                created_cfg = config_versions.create_candidate_config_version(
                    session, spec, write_lock
                )
                prop.resulting_version = created_cfg.version
                rnd.candidate_version = created_cfg.version
            else:
                rec_spec = config_versions.NewRecipeVersionSpec(
                    content=prop.proposed_text,
                    reason=prop.reason,
                    proposed_by="Improver Agent",
                    approved_by=payload.handler_id,
                    approved_by_name=payload.handler_name,
                    round_id=round_id,
                )
                created_rec = config_versions.create_recipe_version(
                    session, rec_spec, write_lock
                )
                prop.resulting_version = created_rec.version
                rnd.new_recipe_version = created_rec.version
            rnd.stage = "analyzing"
            rnd.stage_detail = f"Approved {prop.kind} proposal; resuming improver"
        else:
            prop.status = "rejected"
            rnd.stage = "analyzing"
            rnd.stage_detail = f"Rejected {prop.kind} proposal; notifying improver"

        rnd.status = "running"
        _sync_round_spend(session, rnd)
        session.commit()
        session.refresh(rnd)
        return _round_to_detail(session, rnd)


def check_round_budget(
    session: Session,
    round_id: str,
    payload: EvalBudgetCheckRequest,
) -> EvalBudgetCheckResponse:
    """Check whether round is active and within its remaining spending limit."""
    rnd = _get_round_or_404(session, round_id)
    settings_snap = _parse_settings(rnd.settings_snapshot_json)
    limit = float(settings_snap.round_spending_limit_usd)
    _, _, _, spent = compute_live_round_spend(session, rnd)
    remaining = round(max(0.0, limit - spent), 6)
    estimate = estimate_eval_cost(session, payload.model_name, payload.claim_count)

    if rnd.status == "stopped":
        return EvalBudgetCheckResponse(
            allowed=False,
            stopped=True,
            estimated_cost_usd=estimate,
            spent_usd=spent,
            remaining_usd=remaining,
            limit_usd=limit,
            message=f"Round {round_id} has been stopped.",
        )

    if spent >= limit or (payload.claim_count > 0 and spent + estimate > limit):
        return EvalBudgetCheckResponse(
            allowed=False,
            stopped=False,
            estimated_cost_usd=estimate,
            spent_usd=spent,
            remaining_usd=remaining,
            limit_usd=limit,
            message=(
                f"Refused: estimated evaluation cost ${estimate:.4f} exceeds "
                f"remaining round budget ${remaining:.4f} (limit ${limit:.2f})."
            ),
        )

    return EvalBudgetCheckResponse(
        allowed=True,
        stopped=False,
        estimated_cost_usd=estimate,
        spent_usd=spent,
        remaining_usd=remaining,
        limit_usd=limit,
        message="Within round spending limit.",
    )


def apply_round_verdict(
    session: Session,
    round_id: str,
    write_lock: threading.RLock,
) -> VerdictResponse:
    """Compute keep-or-rollback verdict on held-out scores and activate or roll back."""
    with write_lock:
        rnd = _get_round_or_404(session, round_id)
        if rnd.status == "stopped":
            raise HTTPException(
                status_code=409,
                detail=f"Improvement round {round_id} was stopped before verdict.",
            )
        if rnd.candidate_version is None:
            raise HTTPException(
                status_code=409,
                detail=f"Round {round_id} has no candidate configuration version.",
            )

        settings_snap = _parse_settings(rnd.settings_snapshot_json)
        before_scores = config_versions.aggregate_version_scores(
            session, rnd.base_version, "held_out"
        )
        after_scores = config_versions.aggregate_version_scores(
            session, rnd.candidate_version, "held_out"
        )
        eval_after = config_versions.aggregate_version_scores(
            session, rnd.candidate_version, "eval"
        )

        kept, why = keep_or_roll_back(after_scores, before_scores, settings_snap)
        config_versions.activate_or_rollback_candidate(
            session,
            candidate_version=rnd.candidate_version,
            keep=kept,
            write_lock=write_lock,
        )

        rnd.kept = kept
        rnd.verdict_reason = why
        rnd.held_out_before_json = (
            before_scores.model_dump_json() if before_scores is not None else None
        )
        rnd.held_out_after_json = (
            after_scores.model_dump_json() if after_scores is not None else None
        )
        rnd.stage = "verdict"
        verdict_label = "Kept" if kept else "Rolled back"
        rnd.stage_detail = f"{verdict_label} v{rnd.candidate_version}: {why}"
        _sync_round_spend(session, rnd)
        session.commit()

        active_row = config_versions.get_active_config_record(session)
        return VerdictResponse(
            round_id=round_id,
            candidate_version=rnd.candidate_version,
            active_version=active_row.version,
            kept=kept,
            why=why,
            held_out_before=before_scores,
            held_out_after=after_scores,
            eval_after=eval_after,
        )


def stop_round(
    session: Session,
    round_id: str,
    reason: str,
    write_lock: threading.RLock,
) -> ImprovementRoundDetail:
    """Stop a round: roll back unverified candidate, keep finished verdict."""
    with write_lock:
        rnd = _get_round_or_404(session, round_id)
        now = _utc_now()
        rnd.status = "stopped"
        rnd.stage = "stopped"
        rnd.stage_detail = reason
        if rnd.finished_at is None:
            rnd.finished_at = now

        # Cancel any pending proposals
        pending_props = list(
            session.scalars(
                select(ImprovementProposalRecord).where(
                    ImprovementProposalRecord.round_id == round_id,
                    ImprovementProposalRecord.status == "pending",
                )
            )
        )
        for prop in pending_props:
            prop.status = "cancelled"
            prop.decided_at = now

        # If stopped BEFORE verdict, ensure candidate is marked rolled_back
        # and base_version stays active; if stopped AFTER verdict, preserve it!
        if rnd.kept is None and rnd.candidate_version is not None:
            cand = session.scalar(
                select(ConfigVersionRecord).where(
                    ConfigVersionRecord.version == rnd.candidate_version
                )
            )
            if cand is not None and cand.status in ("pending", "candidate"):
                cand.status = "rolled_back"
                cand.is_current = False

        # Also stop parent auto session if active
        if rnd.auto_session_id:
            auto_sess = session.scalar(
                select(AutoImprovementSessionRecord).where(
                    AutoImprovementSessionRecord.session_id == rnd.auto_session_id
                )
            )
            if auto_sess is not None and auto_sess.status == "running":
                auto_sess.status = "stopped"
                auto_sess.stop_reason = reason
                auto_sess.finished_at = now

        _sync_round_spend(session, rnd)
        session.commit()
        session.refresh(rnd)
        return _round_to_detail(session, rnd)


def stop_stale_running_rounds(
    session: Session, write_lock: threading.RLock
) -> StopStaleRoundsResponse:
    """Stop stale 'running' rounds/sessions on startup; keep 'waiting_approval'."""
    with write_lock:
        running_rounds = list(
            session.scalars(
                select(ImprovementRoundRecord).where(
                    ImprovementRoundRecord.status == "running"
                )
            )
        )
        stopped_round_ids: list[str] = []
        for rnd in running_rounds:
            stop_round(
                session,
                rnd.round_id,
                "Stopped after agent service restart.",
                write_lock,
            )
            stopped_round_ids.append(rnd.round_id)

        running_sessions = list(
            session.scalars(
                select(AutoImprovementSessionRecord).where(
                    AutoImprovementSessionRecord.status == "running"
                )
            )
        )
        stopped_session_ids: list[str] = []
        now = _utc_now()
        for sess in running_sessions:
            sess.status = "stopped"
            sess.stop_reason = "Stopped after agent service restart."
            sess.finished_at = now
            stopped_session_ids.append(sess.session_id)
        if stopped_session_ids:
            session.commit()
        return StopStaleRoundsResponse(
            stopped_round_ids=stopped_round_ids,
            stopped_session_ids=stopped_session_ids,
        )


def _to_diag_claim(
    rc: AgentRunClaimRecord, claim: ClaimRecord | None
) -> EvalDiagnosticClaim:
    """Convert one eval AgentRunClaimRecord + ClaimRecord into EvalDiagnosticClaim."""
    return EvalDiagnosticClaim(
        source_claim_id=rc.source_claim_id or rc.claim_id,
        claim_type=claim.claim_type if claim is not None else "",
        amount_claimed=float(claim.amount_claimed) if claim is not None else 0.0,
        summary=claim.summary if claim is not None else "",
        story=claim.story if claim is not None else "",
        agent_decision=rc.decision,
        agent_payout=rc.payout,
        agent_policy_section=rc.policy_section,
        agent_reason=rc.reason,
        handler_decision=rc.handler_decision,
        handler_payout=rc.handler_payout,
        handler_reference=rc.handler_reference,
        handler_reason=rc.handler_reason,
        mistake_type=rc.mistake_type,
        mistake_cost=rc.mistake_cost,
        judge_grade=rc.judge_grade,
        judge_letter=rc.judge_letter,
        judge_same_grounds=rc.judge_same_grounds,
        judge_same_section=rc.judge_same_section,
        model_calls_count=int(rc.model_calls_count or 0),
        cost_usd=float(rc.cost_usd or 0.0),
        work_duration_seconds=float(rc.work_duration_seconds or 0.0),
    )


def _truncate_text(text: str, limit: int) -> str:
    """Truncate long unified diffs cleanly while indicating omitted characters."""
    if len(text) <= limit:
        return text
    omitted = len(text) - limit
    return f"{text[:limit]}\n... ({omitted} more characters omitted)"


def _latest_completed_eval_run(
    session: Session,
    version: int,
    *,
    prefer_round_eval: bool = True,
    allow_tiny_fallback: bool = False,
) -> AgentRunRecord | None:
    """Return latest completed eval-set run for version (strictly dataset == 'eval')."""
    base_where = [
        AgentRunRecord.kind == "evaluation",
        AgentRunRecord.status == "completed",
        AgentRunRecord.dataset == "eval",
        AgentRunRecord.config_version == version,
    ]
    if prefer_round_eval:
        round_run = session.scalar(
            select(AgentRunRecord)
            .where(
                *base_where,
                AgentRunRecord.tiny_only.is_(False),
                AgentRunRecord.is_round_eval.is_(True),
            )
            .order_by(desc(AgentRunRecord.started_at))
        )
        if round_run is not None:
            return round_run

    whole_run = session.scalar(
        select(AgentRunRecord)
        .where(*base_where, AgentRunRecord.tiny_only.is_(False))
        .order_by(desc(AgentRunRecord.started_at))
    )
    if whole_run is not None or not allow_tiny_fallback:
        return whole_run

    return session.scalar(
        select(AgentRunRecord)
        .where(*base_where)
        .order_by(desc(AgentRunRecord.started_at))
    )


def _aggregate_any_whole_set_scores(
    session: Session, version: int, dataset: str
) -> VersionScoreSummary | None:
    """Average completed whole-set runs (round or manual) for one version/dataset."""
    round_scores = config_versions.aggregate_version_scores(session, version, dataset)
    if round_scores is not None:
        return round_scores
    rows = list(
        session.scalars(
            select(AgentRunRecord).where(
                AgentRunRecord.kind == "evaluation",
                AgentRunRecord.status == "completed",
                AgentRunRecord.config_version == version,
                AgentRunRecord.dataset == dataset,
                AgentRunRecord.tiny_only.is_(False),
            )
        )
    )
    if not rows:
        return None
    count = len(rows)

    def _mean(vals: list[float | None]) -> float | None:
        present = [float(v) for v in vals if v is not None]
        return round(sum(present) / len(present), 4) if present else None

    return VersionScoreSummary(
        runs_counted=count,
        decision_accuracy=_mean([r.decision_accuracy for r in rows]),
        accuracy=_mean([r.accuracy for r in rows]),
        grade=_mean([r.avg_grade for r in rows]),
        cost_of_mistakes=_mean([r.cost_of_mistakes for r in rows]),
        straight_through_rate=_mean([r.straight_through_rate for r in rows]),
        cost_per_claim=round(
            sum(float(r.avg_cost_per_claim_usd) for r in rows) / count, 6
        ),
        seconds_per_claim=round(
            sum(float(r.avg_claim_duration_seconds) for r in rows) / count, 3
        ),
    )


def _classify_claim_delta(
    prev: AgentRunClaimRecord, curr: AgentRunClaimRecord
) -> str | None:
    """Classify one eval-set claim transition between two versions."""
    if prev.is_right is False and curr.is_right is True:
        return "fixed"
    if prev.is_right is True and curr.is_right is False:
        return "regressed"
    if (
        prev.is_right is True
        and curr.is_right is True
        and prev.judge_grade is not None
        and curr.judge_grade is not None
    ):
        diff_grade = float(curr.judge_grade) - float(prev.judge_grade)
        if diff_grade >= _SIGNIFICANT_GRADE_DELTA:
            return "grade_up"
        if diff_grade <= -_SIGNIFICANT_GRADE_DELTA:
            return "grade_down"
    return None


def _compute_eval_claim_deltas(
    session: Session, from_version: int, to_version: int
) -> EvalClaimDeltas | None:
    """Compare eval-set per-claim outcomes between two versions (never held-out)."""
    before_run = _latest_completed_eval_run(session, from_version)
    after_run = _latest_completed_eval_run(session, to_version)
    if before_run is None or after_run is None:
        return None

    before_rows = {
        (rc.source_claim_id or rc.claim_id): rc
        for rc in session.scalars(
            select(AgentRunClaimRecord).where(
                AgentRunClaimRecord.run_id == before_run.run_id
            )
        )
    }
    after_rows = {
        (rc.source_claim_id or rc.claim_id): rc
        for rc in session.scalars(
            select(AgentRunClaimRecord).where(
                AgentRunClaimRecord.run_id == after_run.run_id
            )
        )
    }
    shared_ids = sorted(set(before_rows).intersection(after_rows))
    if not shared_ids:
        return None

    claim_ids = [after_rows[sid].claim_id for sid in shared_ids]
    types_by_claim_id = {
        row.claim_id: row.claim_type
        for row in session.scalars(
            select(ClaimRecord).where(ClaimRecord.claim_id.in_(claim_ids))
        )
    }

    buckets: dict[str, list[ClaimDeltaSummary]] = {
        "fixed": [],
        "regressed": [],
        "grade_up": [],
        "grade_down": [],
    }
    for sid in shared_ids:
        prev = before_rows[sid]
        curr = after_rows[sid]
        bucket = _classify_claim_delta(prev, curr)
        if bucket is None:
            continue
        buckets[bucket].append(
            ClaimDeltaSummary(
                source_claim_id=sid,
                claim_type=types_by_claim_id.get(curr.claim_id, ""),
                before_decision=prev.decision,
                after_decision=curr.decision,
                handler_decision=curr.handler_decision or prev.handler_decision,
                before_is_right=prev.is_right,
                after_is_right=curr.is_right,
                before_mistake=prev.mistake_type,
                after_mistake=curr.mistake_type,
                before_grade=prev.judge_grade,
                after_grade=curr.judge_grade,
            )
        )

    return EvalClaimDeltas(
        compared_from_version=from_version,
        compared_to_version=to_version,
        fixed_claims=buckets["fixed"],
        regressed_claims=buckets["regressed"],
        grade_improved_claims=buckets["grade_up"],
        grade_worsened_claims=buckets["grade_down"],
    )


def _unified_diff_between_versions(
    configs_by_version: dict[int, ConfigVersionRecord],
    from_version: int | None,
    to_version: int | None,
    *,
    limit: int = _MAX_DIFF_CHARS,
) -> str:
    """Compute a truncated unified diff between two ConfigVersionRecord entries."""
    if from_version is None or to_version is None:
        return ""
    old_cfg = configs_by_version.get(from_version)
    new_cfg = configs_by_version.get(to_version)
    if old_cfg is None or new_cfg is None:
        return ""
    diff = config_versions.compute_text_diff(old_cfg.instructions, new_cfg.instructions)
    return _truncate_text(diff.unified_diff, limit)


def _build_eval_diagnostics(
    session: Session, version: int
) -> EvalSetDiagnostics | None:
    """Build eval-only failure patterns, wrong claims, and 5 weakest right claims."""
    # STRICT ISOLATION: dataset == "eval" ONLY (never "held_out").
    latest_eval = _latest_completed_eval_run(
        session, version, prefer_round_eval=True, allow_tiny_fallback=True
    )
    if latest_eval is None:
        return None

    run_claims = list(
        session.scalars(
            select(AgentRunClaimRecord)
            .where(AgentRunClaimRecord.run_id == latest_eval.run_id)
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

    failure_patterns: dict[str, int] = {}
    confusion: dict[str, int] = {}
    wrong_claims: list[EvalDiagnosticClaim] = []
    right_claims: list[EvalDiagnosticClaim] = []

    for rc in run_claims:
        diag = _to_diag_claim(rc, claims_by_id.get(rc.claim_id))
        if rc.is_right is False:
            wrong_claims.append(diag)
            mtype = rc.mistake_type or "unknown"
            failure_patterns[mtype] = failure_patterns.get(mtype, 0) + 1
            key = f"{rc.handler_decision or 'none'} -> {rc.decision or 'undecided'}"
            confusion[key] = confusion.get(key, 0) + 1
        elif rc.is_right is True:
            right_claims.append(diag)

    graded_right = [c for c in right_claims if c.judge_grade is not None]
    graded_right.sort(key=lambda c: float(c.judge_grade or 0.0))
    weakest_right = graded_right[:_WEAKEST_RIGHT_LIMIT]

    return EvalSetDiagnostics(
        run_id=latest_eval.run_id,
        claim_count=int(latest_eval.claim_count),
        accuracy=latest_eval.accuracy,
        decision_accuracy=latest_eval.decision_accuracy,
        avg_grade=latest_eval.avg_grade,
        cost_of_mistakes=latest_eval.cost_of_mistakes,
        failure_patterns=failure_patterns,
        decision_confusion=confusion,
        wrong_claims=wrong_claims,
        weakest_right_claims=weakest_right,
    )


def _build_earlier_rounds(
    session: Session,
    exclude_round_id: str,
    configs_by_version: dict[int, ConfigVersionRecord],
) -> list[EarlierRoundSummary]:
    """Summarize earlier rounds, diffs, eval deltas, and handler rejections."""
    past = list(
        session.scalars(
            select(ImprovementRoundRecord)
            .where(ImprovementRoundRecord.round_id != exclude_round_id)
            .order_by(desc(ImprovementRoundRecord.round_number))
            .limit(_MAX_EARLIER_ROUNDS)
        )
    )
    past.reverse()
    summaries: list[EarlierRoundSummary] = []
    for rnd in past:
        cand_cfg = (
            configs_by_version.get(rnd.candidate_version)
            if rnd.candidate_version is not None
            else None
        )
        rejected = list(
            session.scalars(
                select(ImprovementProposalRecord)
                .where(
                    ImprovementProposalRecord.round_id == rnd.round_id,
                    ImprovementProposalRecord.status == "rejected",
                )
                .order_by(ImprovementProposalRecord.id)
            )
        )
        cand_diff = _unified_diff_between_versions(
            configs_by_version, rnd.base_version, rnd.candidate_version
        )
        eval_before = _aggregate_any_whole_set_scores(session, rnd.base_version, "eval")
        eval_after = (
            _aggregate_any_whole_set_scores(session, rnd.candidate_version, "eval")
            if rnd.candidate_version is not None
            else None
        )
        deltas = (
            _compute_eval_claim_deltas(session, rnd.base_version, rnd.candidate_version)
            if rnd.candidate_version is not None
            else None
        )
        summaries.append(
            EarlierRoundSummary(
                round_id=rnd.round_id,
                round_number=int(rnd.round_number),
                mode=rnd.mode,
                recipe_version=int(rnd.recipe_version),
                base_version=int(rnd.base_version),
                candidate_version=rnd.candidate_version,
                model=cand_cfg.model if cand_cfg is not None else None,
                reasoning_effort=(
                    cand_cfg.reasoning_effort if cand_cfg is not None else None
                ),
                reason=cand_cfg.reason if cand_cfg is not None else None,
                candidate_diff=cand_diff,
                kept=rnd.kept,
                verdict_reason=rnd.verdict_reason,
                eval_before=eval_before,
                eval_after=eval_after,
                held_out_before=_parse_score_json(rnd.held_out_before_json),
                held_out_after=_parse_score_json(rnd.held_out_after_json),
                eval_claim_deltas=deltas,
                rejected_proposals=[
                    {
                        "kind": p.kind,
                        "proposed_model": p.proposed_model or "",
                        "proposed_reasoning_effort": p.proposed_reasoning_effort or "",
                        "reason": p.reason,
                        "handler_feedback": p.decision_note or "",
                        "diff_summary": _truncate_text(
                            config_versions.compute_text_diff(
                                p.base_text, p.proposed_text
                            ).unified_diff,
                            _MAX_REJECTED_DIFF_CHARS,
                        ),
                    }
                    for p in rejected
                ],
            )
        )
    return summaries


def _build_tested_versions(
    session: Session, configs_by_version: dict[int, ConfigVersionRecord]
) -> list[TestedVersionSummary]:
    """Summarize all tested config versions with diffs, scores, and eval deltas."""
    ordered = sorted(configs_by_version.values(), key=lambda c: c.version, reverse=True)
    manual_counts: dict[int, int] = {}
    for cfg_ver in session.scalars(
        select(AgentRunRecord.config_version).where(
            AgentRunRecord.kind == "evaluation",
            AgentRunRecord.status == "completed",
            AgentRunRecord.is_round_eval.is_(False),
            AgentRunRecord.config_version.is_not(None),
        )
    ):
        if cfg_ver is not None:
            manual_counts[int(cfg_ver)] = manual_counts.get(int(cfg_ver), 0) + 1

    results: list[TestedVersionSummary] = []
    for cfg in ordered[:_MAX_TESTED_VERSIONS]:
        eval_scores = _aggregate_any_whole_set_scores(session, cfg.version, "eval")
        held_out_scores = _aggregate_any_whole_set_scores(
            session, cfg.version, "held_out"
        )
        deltas = (
            _compute_eval_claim_deltas(session, cfg.parent_version, cfg.version)
            if cfg.parent_version is not None
            else None
        )
        results.append(
            TestedVersionSummary(
                version=int(cfg.version),
                parent_version=cfg.parent_version,
                status=cfg.status,
                is_current=bool(cfg.is_current),
                model=cfg.model,
                reasoning_effort=cfg.reasoning_effort,
                reason=cfg.reason,
                diff_added_lines=int(cfg.diff_added_lines),
                diff_removed_lines=int(cfg.diff_removed_lines),
                diff_from_parent=_unified_diff_between_versions(
                    configs_by_version, cfg.parent_version, cfg.version
                ),
                eval_scores=eval_scores,
                held_out_scores=held_out_scores,
                manual_eval_runs_count=manual_counts.get(int(cfg.version), 0),
                eval_claim_deltas_vs_parent=deltas,
            )
        )
    return results


def _build_recent_scoreboard_evals(session: Session) -> list[ScoreboardEvalSummary]:
    """Summarize recent completed Scoreboard & round eval runs (aggregates only)."""
    rows = list(
        session.scalars(
            select(AgentRunRecord)
            .where(
                AgentRunRecord.kind == "evaluation",
                AgentRunRecord.status == "completed",
            )
            .order_by(desc(AgentRunRecord.started_at))
            .limit(_MAX_RECENT_EVALS)
        )
    )
    return [
        ScoreboardEvalSummary(
            run_id=r.run_id,
            config_version=r.config_version,
            dataset=r.dataset or "eval",
            is_round_eval=bool(r.is_round_eval),
            tiny_only=bool(r.tiny_only),
            claim_count=int(r.claim_count),
            model_name=r.model_name,
            reasoning_effort=r.reasoning_effort,
            accuracy=r.accuracy,
            decision_accuracy=r.decision_accuracy,
            avg_grade=r.avg_grade,
            cost_of_mistakes=r.cost_of_mistakes,
            straight_through_rate=r.straight_through_rate,
            avg_cost_per_claim_usd=float(r.avg_cost_per_claim_usd or 0.0),
            avg_claim_duration_seconds=float(r.avg_claim_duration_seconds or 0.0),
            started_at=r.started_at,
        )
        for r in rows
    ]


def _build_manual_rollbacks(session: Session) -> list[ConfigRollbackDetail]:
    """Return recent manual rollbacks so the Improver knows human overrides."""
    rows = list(
        session.scalars(
            select(ConfigRollbackRecord)
            .order_by(desc(ConfigRollbackRecord.id))
            .limit(_MAX_MANUAL_ROLLBACKS)
        )
    )
    return [
        ConfigRollbackDetail(
            id=r.id,
            from_version=r.from_version,
            to_version=r.to_version,
            reason=r.reason,
            handler_id=r.handler_id,
            handler_name=r.handler_name,
            created_at=r.created_at,
        )
        for r in rows
    ]


def build_optimizer_context(
    session: Session, round_id: str
) -> OptimizerContextResponse:
    """Build the complete diagnostic report for the Improver (zero held-out claims)."""
    rnd = _get_round_or_404(session, round_id)
    settings_snap = _parse_settings(rnd.settings_snapshot_json)
    current_cfg = config_versions.get_active_config_record(session)
    current_rec = session.scalar(
        select(RecipeVersionRecord).where(RecipeVersionRecord.is_current.is_(True))
    )
    all_configs = {
        int(c.version): c for c in session.scalars(select(ConfigVersionRecord))
    }
    _, _, _, spent = compute_live_round_spend(session, rnd)
    limit = float(settings_snap.round_spending_limit_usd)

    allowed = [
        AllowedModelWithEstimate(
            model=m.model,
            reasoning_efforts=m.reasoning_efforts,
            input_price_per_million=m.input_price_per_million,
            output_price_per_million=m.output_price_per_million,
            estimated_three_run_cost_usd=estimate_eval_cost(
                session, m.model, _THREE_RUN_CLAIMS
            ),
        )
        for m in settings_store.get_allowed_models()
    ]

    return OptimizerContextResponse(
        round_id=rnd.round_id,
        round_number=int(rnd.round_number),
        current_version=AgentRuntimeConfig(
            version=current_cfg.version,
            instructions=current_cfg.instructions,
            model=current_cfg.model,
            reasoning_effort=current_cfg.reasoning_effort,
        ),
        current_recipe_version=current_rec.version if current_rec is not None else 1,
        scores=get_version_scores(session, current_cfg.version),
        evaluation_set=_build_eval_diagnostics(session, current_cfg.version),
        earlier_rounds=_build_earlier_rounds(
            session, exclude_round_id=round_id, configs_by_version=all_configs
        ),
        tested_versions=_build_tested_versions(session, all_configs),
        recent_scoreboard_evals=_build_recent_scoreboard_evals(session),
        manual_rollbacks=_build_manual_rollbacks(session),
        objectives_on_held_out={
            "accuracy": settings_snap.objective_accuracy,
            "grade": settings_snap.objective_grade,
        },
        noise={
            "accuracy": settings_snap.noise_accuracy,
            "grade": settings_snap.noise_grade,
            "cost_per_claim": settings_snap.noise_cost_per_claim,
            "seconds_per_claim": settings_snap.noise_seconds_per_claim,
        },
        tolerance={
            "accuracy": settings_snap.tolerance_accuracy,
            "grade": settings_snap.tolerance_grade,
            "cost_per_claim": settings_snap.tolerance_cost_per_claim,
            "seconds_per_claim": settings_snap.tolerance_seconds_per_claim,
        },
        rule=KEEP_RULE_TEXT,
        budget_limit_usd=limit,
        spent_usd=spent,
        budget_left_usd=round(max(0.0, limit - spent), 6),
        models_allowed=allowed,
    )


def format_optimizer_context_json(session: Session, round_id: str) -> str:
    """Serialize build_optimizer_context as pretty JSON."""
    return json.dumps(build_optimizer_context(session, round_id).model_dump(), indent=2)
