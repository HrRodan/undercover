"""Versioned Claim Agent configurations, structured difflib diffs, and rollbacks."""

import difflib
import threading
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from backend.config import get_backend_config
from backend.models import (
    AgentRunRecord,
    ConfigRollbackRecord,
    ConfigVersionRecord,
    InstructionsRecord,
    RecipeVersionRecord,
)
from backend.schemas import (
    AgentRuntimeConfig,
    ConfigDiffResponse,
    ConfigRollbackDetail,
    ConfigVersionDetail,
    DiffLine,
    HandlerDetail,
    RecipeDiffResponse,
    RecipeVersionDetail,
    RollbackConfigResponse,
    TextDiffDetail,
    VersionScoreSummary,
)


def _utc_now() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(UTC).isoformat()


def compute_text_diff(old_text: str, new_text: str) -> TextDiffDetail:
    """Compute structured line-by-line diff lines, counts, and unified diff text."""
    old_lines = old_text.splitlines()
    new_lines = new_text.splitlines()
    matcher = difflib.SequenceMatcher(a=old_lines, b=new_lines)
    lines: list[DiffLine] = []
    added = 0
    removed = 0

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                lines.append(
                    DiffLine(
                        line_type="context",
                        old_line=i1 + offset + 1,
                        new_line=j1 + offset + 1,
                        text=old_lines[i1 + offset],
                    )
                )
        elif tag in ("delete", "replace"):
            for idx in range(i1, i2):
                lines.append(
                    DiffLine(
                        line_type="remove",
                        old_line=idx + 1,
                        new_line=None,
                        text=old_lines[idx],
                    )
                )
                removed += 1
        if tag in ("insert", "replace"):
            for idx in range(j1, j2):
                lines.append(
                    DiffLine(
                        line_type="add",
                        old_line=None,
                        new_line=idx + 1,
                        text=new_lines[idx],
                    )
                )
                added += 1

    unified = "\n".join(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile="before",
            tofile="after",
            lineterm="",
        )
    )
    return TextDiffDetail(
        added_lines=added,
        removed_lines=removed,
        lines=lines,
        unified_diff=unified,
    )


def aggregate_version_scores(
    session: Session, version: int, dataset: str
) -> VersionScoreSummary | None:
    """Average whole-set completed round evals for one config version and dataset."""
    rows = list(
        session.scalars(
            select(AgentRunRecord).where(
                AgentRunRecord.kind == "evaluation",
                AgentRunRecord.status == "completed",
                AgentRunRecord.config_version == version,
                AgentRunRecord.dataset == dataset,
                AgentRunRecord.tiny_only.is_(False),
                AgentRunRecord.is_round_eval.is_(True),
            )
        )
    )
    if not rows:
        return None
    count = len(rows)

    def _mean(vals: list[float | None]) -> float | None:
        present = [float(v) for v in vals if v is not None]
        if not present:
            return None
        return round(sum(present) / len(present), 4)

    grades = [getattr(r, "avg_grade", None) for r in rows]
    return VersionScoreSummary(
        runs_counted=count,
        decision_accuracy=_mean([r.decision_accuracy for r in rows]),
        accuracy=_mean([r.accuracy for r in rows]),
        grade=_mean(grades),
        cost_of_mistakes=_mean([r.cost_of_mistakes for r in rows]),
        straight_through_rate=_mean([r.straight_through_rate for r in rows]),
        cost_per_claim=round(
            sum(float(r.avg_cost_per_claim_usd) for r in rows) / count, 6
        ),
        seconds_per_claim=round(
            sum(float(r.avg_claim_duration_seconds) for r in rows) / count, 3
        ),
    )


def _config_to_detail(
    session: Session, row: ConfigVersionRecord
) -> ConfigVersionDetail:
    """Serialize a ConfigVersionRecord with its whole-set round scores."""
    return ConfigVersionDetail(
        version=row.version,
        parent_version=row.parent_version,
        instructions=row.instructions,
        model=row.model,
        reasoning_effort=row.reasoning_effort,
        reason=row.reason,
        source=row.source,
        status=row.status,
        is_current=bool(row.is_current),
        proposed_by=row.proposed_by,
        approved_by=row.approved_by,
        approved_by_name=row.approved_by_name,
        round_id=row.round_id,
        diff_added_lines=row.diff_added_lines,
        diff_removed_lines=row.diff_removed_lines,
        created_at=row.created_at,
        approved_at=row.approved_at,
        held_out_scores=aggregate_version_scores(session, row.version, "held_out"),
        eval_scores=aggregate_version_scores(session, row.version, "eval"),
    )


def get_config_record_or_404(session: Session, version: int) -> ConfigVersionRecord:
    """Fetch a ConfigVersionRecord by version number or raise HTTP 404."""
    row = session.scalar(
        select(ConfigVersionRecord).where(ConfigVersionRecord.version == version)
    )
    if row is None:
        raise HTTPException(
            status_code=404, detail=f"Configuration version {version} not found."
        )
    return row


def get_active_config_record(session: Session) -> ConfigVersionRecord:
    """Return the currently active ConfigVersionRecord."""
    row = session.scalar(
        select(ConfigVersionRecord)
        .where(ConfigVersionRecord.is_current.is_(True))
        .order_by(desc(ConfigVersionRecord.version))
    )
    if row is None:
        row = session.scalar(
            select(ConfigVersionRecord).order_by(desc(ConfigVersionRecord.version))
        )
    if row is None:
        raise HTTPException(status_code=404, detail="No configuration versions seeded.")
    return row


def list_config_versions(session: Session) -> list[ConfigVersionDetail]:
    """Return all configuration versions ordered newest first."""
    rows = list(
        session.scalars(
            select(ConfigVersionRecord).order_by(desc(ConfigVersionRecord.version))
        )
    )
    return [_config_to_detail(session, r) for r in rows]


def get_config_version(session: Session, version: int) -> ConfigVersionDetail:
    """Return a single configuration version with its round evaluation scores."""
    return _config_to_detail(session, get_config_record_or_404(session, version))


def get_agent_runtime_config(
    session: Session, version: int | None = None
) -> AgentRuntimeConfig:
    """Return score-free Claim Agent runtime config for the active or given version."""
    row = (
        get_active_config_record(session)
        if version is None
        else get_config_record_or_404(session, version)
    )
    override = get_backend_config().model_name_override
    effective_model = override if override else row.model
    effective_effort = "default" if override else row.reasoning_effort
    return AgentRuntimeConfig(
        version=row.version,
        instructions=row.instructions,
        model=effective_model,
        reasoning_effort=effective_effort,
    )


def diff_config_versions(
    session: Session, from_version: int, to_version: int
) -> ConfigDiffResponse:
    """Compare two Claim Agent configuration versions and return structured diffs."""
    old_cfg = get_config_record_or_404(session, from_version)
    new_cfg = get_config_record_or_404(session, to_version)
    diff = compute_text_diff(old_cfg.instructions, new_cfg.instructions)
    return ConfigDiffResponse(
        from_version=old_cfg.version,
        to_version=new_cfg.version,
        from_model=old_cfg.model,
        to_model=new_cfg.model,
        from_reasoning_effort=old_cfg.reasoning_effort,
        to_reasoning_effort=new_cfg.reasoning_effort,
        model_changed=old_cfg.model != new_cfg.model,
        reasoning_effort_changed=old_cfg.reasoning_effort != new_cfg.reasoning_effort,
        diff=diff,
    )


def _sync_legacy_instructions(session: Session, instructions: str) -> None:
    """Keep legacy instructions table aligned with the active configuration version."""
    record = session.scalar(
        select(InstructionsRecord).where(InstructionsRecord.id == 1)
    )
    if record is not None:
        record.instructions = instructions
        record.claim_instructions = instructions


def rollback_to_version(
    session: Session,
    target_version: int,
    reason: str,
    handler: HandlerDetail,
    write_lock: threading.RLock,
) -> RollbackConfigResponse:
    """Switch the active configuration pointer back to target_version with audit log."""
    cleaned_reason = reason.strip() or "Manual rollback by handler"
    with write_lock:
        current = get_active_config_record(session)
        target = get_config_record_or_404(session, target_version)
        if current.version == target.version:
            raise HTTPException(
                status_code=409,
                detail=f"Version {target_version} is already the active configuration.",
            )
        now = _utc_now()
        current.is_current = False
        if current.status == "active":
            current.status = "superseded"
        target.is_current = True
        target.status = "active"
        _sync_legacy_instructions(session, target.instructions)

        audit = ConfigRollbackRecord(
            from_version=current.version,
            to_version=target.version,
            reason=cleaned_reason,
            handler_id=handler.handler_id,
            handler_name=handler.name,
            created_at=now,
        )
        session.add(audit)
        session.commit()
        session.refresh(audit)
        return RollbackConfigResponse(
            active_version=_config_to_detail(session, target),
            rollback=ConfigRollbackDetail(
                id=audit.id,
                from_version=audit.from_version,
                to_version=audit.to_version,
                reason=audit.reason,
                handler_id=audit.handler_id,
                handler_name=audit.handler_name,
                created_at=audit.created_at,
            ),
        )


def list_config_rollbacks(session: Session) -> list[ConfigRollbackDetail]:
    """Return manual configuration rollback audit records newest first."""
    rows = list(
        session.scalars(
            select(ConfigRollbackRecord).order_by(desc(ConfigRollbackRecord.id))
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


@dataclass(frozen=True)
class NewConfigVersionSpec:
    """Parameters for persisting a newly approved candidate configuration version."""

    parent_version: int
    instructions: str
    model: str
    reasoning_effort: str
    reason: str
    proposed_by: str
    approved_by: str | None
    approved_by_name: str | None
    round_id: str | None
    source: str = "improver"


@dataclass(frozen=True)
class NewRecipeVersionSpec:
    """Parameters for persisting a newly approved improver recipe version."""

    content: str
    reason: str
    proposed_by: str
    approved_by: str | None
    approved_by_name: str | None
    round_id: str | None
    source: str = "improver"


def create_candidate_config_version(
    session: Session,
    spec: NewConfigVersionSpec,
    write_lock: threading.RLock,
) -> ConfigVersionRecord:
    """Persist a new approved candidate configuration version (not yet active)."""
    with write_lock:
        parent = get_config_record_or_404(session, spec.parent_version)
        diff = compute_text_diff(parent.instructions, spec.instructions)
        latest = session.scalar(
            select(ConfigVersionRecord).order_by(desc(ConfigVersionRecord.version))
        )
        next_ver = (latest.version if latest is not None else 0) + 1
        now = _utc_now()
        row = ConfigVersionRecord(
            version=next_ver,
            parent_version=spec.parent_version,
            instructions=spec.instructions,
            model=spec.model,
            reasoning_effort=spec.reasoning_effort,
            reason=spec.reason,
            source=spec.source,
            status="pending",
            is_current=False,
            proposed_by=spec.proposed_by,
            approved_by=spec.approved_by,
            approved_by_name=spec.approved_by_name,
            round_id=spec.round_id,
            diff_added_lines=diff.added_lines,
            diff_removed_lines=diff.removed_lines,
            created_at=now,
            approved_at=now,
        )
        session.add(row)
        session.commit()
        session.refresh(row)
        return row


def activate_or_rollback_candidate(
    session: Session,
    *,
    candidate_version: int,
    keep: bool,
    write_lock: threading.RLock,
) -> ConfigVersionRecord:
    """Promote a kept candidate to active or mark a failed candidate rolled back."""
    with write_lock:
        candidate = get_config_record_or_404(session, candidate_version)
        if keep:
            current = get_active_config_record(session)
            if current.version != candidate.version:
                current.is_current = False
                if current.status == "active":
                    current.status = "kept"
            candidate.is_current = True
            candidate.status = "active"
            _sync_legacy_instructions(session, candidate.instructions)
        else:
            candidate.is_current = False
            candidate.status = "rolled_back"
        session.commit()
        session.refresh(candidate)
        return candidate


def list_recipe_versions(session: Session) -> list[RecipeVersionDetail]:
    """Return all improver recipe versions ordered newest first."""
    rows = list(
        session.scalars(
            select(RecipeVersionRecord).order_by(desc(RecipeVersionRecord.version))
        )
    )
    return [
        RecipeVersionDetail(
            version=r.version,
            parent_version=r.parent_version,
            content=r.content,
            reason=r.reason,
            is_current=bool(r.is_current),
            proposed_by=r.proposed_by,
            approved_by=r.approved_by,
            approved_by_name=r.approved_by_name,
            round_id=r.round_id,
            diff_added_lines=r.diff_added_lines,
            diff_removed_lines=r.diff_removed_lines,
            created_at=r.created_at,
            approved_at=r.approved_at,
        )
        for r in rows
    ]


def get_active_recipe_record(session: Session) -> RecipeVersionRecord:
    """Return the currently active RecipeVersionRecord."""
    row = session.scalar(
        select(RecipeVersionRecord)
        .where(RecipeVersionRecord.is_current.is_(True))
        .order_by(desc(RecipeVersionRecord.version))
    )
    if row is None:
        raise HTTPException(status_code=404, detail="No recipe versions seeded.")
    return row


def diff_recipe_versions(
    session: Session, from_version: int, to_version: int
) -> RecipeDiffResponse:
    """Compare two improver recipe versions using difflib."""
    old_row = session.scalar(
        select(RecipeVersionRecord).where(RecipeVersionRecord.version == from_version)
    )
    new_row = session.scalar(
        select(RecipeVersionRecord).where(RecipeVersionRecord.version == to_version)
    )
    if old_row is None or new_row is None:
        raise HTTPException(status_code=404, detail="Recipe version not found.")
    return RecipeDiffResponse(
        from_version=old_row.version,
        to_version=new_row.version,
        diff=compute_text_diff(old_row.content, new_row.content),
    )


def create_recipe_version(
    session: Session,
    spec: NewRecipeVersionSpec,
    write_lock: threading.RLock,
) -> RecipeVersionRecord:
    """Persist and activate a newly approved improver recipe version."""
    with write_lock:
        current = get_active_recipe_record(session)
        diff = compute_text_diff(current.content, spec.content)
        latest = session.scalar(
            select(RecipeVersionRecord).order_by(desc(RecipeVersionRecord.version))
        )
        next_ver = (latest.version if latest is not None else 0) + 1
        now = _utc_now()
        current.is_current = False
        row = RecipeVersionRecord(
            version=next_ver,
            parent_version=current.version,
            content=spec.content,
            reason=spec.reason,
            is_current=True,
            proposed_by=spec.proposed_by,
            approved_by=spec.approved_by,
            approved_by_name=spec.approved_by_name,
            round_id=spec.round_id,
            diff_added_lines=diff.added_lines,
            diff_removed_lines=diff.removed_lines,
            created_at=now,
            approved_at=now,
        )
        session.add(row)
        session.commit()
        session.refresh(row)
        return row
