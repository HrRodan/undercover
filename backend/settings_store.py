"""Database-backed platform & improvement settings and read-only allowed models."""

import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import get_backend_config
from backend.models import CompanyRecord, PlatformSettingsRecord
from backend.schemas import (
    AllowedModelDetail,
    HandlerDetail,
    PlatformSettingsDetail,
    UpdateSettingsRequest,
)


def _utc_now() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(UTC).isoformat()


def _resolve_data_path(filename: str) -> Path:
    """Resolve an absolute or data-directory-relative file path."""
    candidate = Path(filename)
    if candidate.is_absolute():
        return candidate
    return get_backend_config().data_dir / filename


def get_allowed_models() -> list[AllowedModelDetail]:
    """Return models allowed for the Claim Agent (respecting MODEL_NAME override)."""
    cfg = get_backend_config()
    if cfg.model_name_override:
        return [
            AllowedModelDetail(
                model=cfg.model_name_override,
                reasoning_efforts=["default"],
                input_price_per_million=0.0,
                output_price_per_million=0.0,
            )
        ]
    raw: list[dict[str, Any]] = json.loads(
        _resolve_data_path(cfg.allowed_models_file).read_text(encoding="utf-8")
    )
    return [AllowedModelDetail.model_validate(item) for item in raw]


def is_model_and_effort_allowed(model: str, reasoning_effort: str) -> bool:
    """Return True if (model, reasoning_effort) is permitted by allowed_models."""
    return any(
        item.model == model and reasoning_effort in item.reasoning_efforts
        for item in get_allowed_models()
    )


def _settings_to_detail(row: PlatformSettingsRecord) -> PlatformSettingsDetail:
    """Serialize a PlatformSettingsRecord ORM row into PlatformSettingsDetail."""
    return PlatformSettingsDetail(
        payout_approval_limit=float(row.payout_approval_limit),
        objective_accuracy=float(row.objective_accuracy),
        objective_grade=float(row.objective_grade),
        noise_accuracy=float(row.noise_accuracy),
        noise_grade=float(row.noise_grade),
        noise_cost_per_claim=float(row.noise_cost_per_claim),
        noise_seconds_per_claim=float(row.noise_seconds_per_claim),
        tolerance_accuracy=float(row.tolerance_accuracy),
        tolerance_grade=float(row.tolerance_grade),
        tolerance_cost_per_claim=float(row.tolerance_cost_per_claim),
        tolerance_seconds_per_claim=float(row.tolerance_seconds_per_claim),
        round_spending_limit_usd=float(row.round_spending_limit_usd),
        improver_eval_concurrency=int(row.improver_eval_concurrency),
        default_auto_rounds=int(row.default_auto_rounds),
        updated_by=row.updated_by,
        updated_by_name=row.updated_by_name,
        updated_at=row.updated_at,
    )


def get_settings(session: Session) -> PlatformSettingsDetail:
    """Return the active platform & improvement settings."""
    row = session.scalar(
        select(PlatformSettingsRecord).where(PlatformSettingsRecord.id == 1)
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Platform settings not seeded.")
    return _settings_to_detail(row)


def update_settings(
    session: Session,
    payload: UpdateSettingsRequest,
    handler: HandlerDetail,
    write_lock: threading.RLock,
) -> PlatformSettingsDetail:
    """Persist updated operational and improvement settings with handler audit."""
    with write_lock:
        row = session.scalar(
            select(PlatformSettingsRecord).where(PlatformSettingsRecord.id == 1)
        )
        if row is None:
            raise HTTPException(status_code=404, detail="Platform settings not seeded.")
        row.payout_approval_limit = round(float(payload.payout_approval_limit), 2)
        row.objective_accuracy = round(float(payload.objective_accuracy), 4)
        row.objective_grade = round(float(payload.objective_grade), 4)
        row.noise_accuracy = round(float(payload.noise_accuracy), 4)
        row.noise_grade = round(float(payload.noise_grade), 4)
        row.noise_cost_per_claim = round(float(payload.noise_cost_per_claim), 4)
        row.noise_seconds_per_claim = round(float(payload.noise_seconds_per_claim), 4)
        row.tolerance_accuracy = round(float(payload.tolerance_accuracy), 4)
        row.tolerance_grade = round(float(payload.tolerance_grade), 4)
        row.tolerance_cost_per_claim = round(float(payload.tolerance_cost_per_claim), 4)
        row.tolerance_seconds_per_claim = round(
            float(payload.tolerance_seconds_per_claim), 4
        )
        row.round_spending_limit_usd = round(float(payload.round_spending_limit_usd), 4)
        row.improver_eval_concurrency = int(payload.improver_eval_concurrency)
        row.default_auto_rounds = int(payload.default_auto_rounds)
        row.updated_by = handler.handler_id
        row.updated_by_name = handler.name
        row.updated_at = _utc_now()

        company = session.scalar(select(CompanyRecord).where(CompanyRecord.id == 1))
        if company is not None:
            company.payout_approval_limit = row.payout_approval_limit

        session.commit()
        session.refresh(row)
        return _settings_to_detail(row)
