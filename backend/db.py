"""SQLAlchemy database engine, session management, and durable ORM operations."""

import json
import threading
from collections.abc import Generator, Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy import (
    Connection,
    Engine,
    create_engine,
    delete,
    func,
    inspect,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from backend import documents, evaluations, runs, telemetry
from backend.config import (
    DEFAULT_DATA_DIR,
    get_backend_config,
    validate_schema_name,
)
from backend.models import (
    Base,
    ClaimModelCallRecord,
    ClaimNoteRecord,
    ClaimRecord,
    ClaimStepRecord,
    ClaimWorkSegmentRecord,
    CompanyRecord,
    HandlerInboxItemRecord,
    HandlerRecord,
    PaymentRecord,
)
from backend.queries import (
    claim_to_detail,
    claim_to_summary,
    get_approval_limit,
    get_claim_detail,
    get_claim_or_404,
    get_config_response,
    get_customer_detail,
    get_filing_window_days,
    get_policy_detail,
    inbox_item_to_detail,
    list_claims,
    list_handlers,
    list_inbox_items,
    list_payments,
)
from backend.schemas import (
    AgentRunDetail,
    AgentRunSummary,
    AggregateMetricsSummary,
    ClaimDetail,
    ClaimModelCallDetail,
    ClaimsManualResponse,
    ClaimSummary,
    ClaimWorkSegmentDetail,
    CreateRunRequest,
    DecisionRequest,
    DocumentSectionDetail,
    DocumentSectionSummary,
    HandlerInboxItemDetail,
    InboxRespondRequest,
    InstructionsResponse,
    PolicyWordingResponse,
    PrepareEvaluationRequest,
    PrepareEvaluationResponse,
    RecordModelCallRequest,
    RecordWorkSegmentRequest,
    UpsertInboxItemRequest,
)
from backend.seed import (
    CLAIM_INSTRUCTIONS,
    DEFAULT_INSTRUCTIONS,
    seed_all,
    sync_docs_and_instructions,
)

DATA_DIR = DEFAULT_DATA_DIR

_ENGINES: dict[str, Engine] = {}
_INITIALIZED_ENGINES: set[Engine] = set()
_INIT_LOCK = threading.Lock()
_WRITE_LOCK = threading.RLock()
_MAX_ATTEMPTS_BEFORE_HANDLER = 2
_AMOUNT_EPSILON = 0.01

__all__ = [
    "CLAIM_INSTRUCTIONS",
    "DATA_DIR",
    "DEFAULT_INSTRUCTIONS",
    "claim_to_detail",
    "claim_to_summary",
    "get_approval_limit",
    "get_claim_detail",
    "get_claim_or_404",
    "get_config_response",
    "get_customer_detail",
    "get_filing_window_days",
    "get_policy_detail",
    "list_claims",
    "list_handlers",
    "list_inbox_items",
    "list_payments",
]


def _utc_now() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(UTC).isoformat()


def get_db_path() -> Path:
    """Return the configured SQLite database file path."""
    return get_backend_config().db_path


def _is_postgres_engine(engine: Engine) -> bool:
    """Return True when the SQLAlchemy engine targets PostgreSQL."""
    return engine.dialect.name == "postgresql"


def _ensure_postgres_schema(engine: Engine, schema: str) -> None:
    """Create the target Postgres schema if it does not already exist."""
    safe_schema = validate_schema_name(schema)
    with engine.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {safe_schema}"))


def get_engine() -> Engine:
    """Return a cached SQLAlchemy engine for Postgres (Supabase) or local SQLite."""
    cfg = get_backend_config()
    if cfg.database_url:
        cache_key = (
            f"{cfg.database_url}|schema={cfg.database_schema}|lambda={cfg.is_lambda}"
        )
        with _INIT_LOCK:
            if cache_key not in _ENGINES:
                if cfg.is_lambda:
                    _ENGINES[cache_key] = create_engine(
                        cfg.database_url,
                        poolclass=NullPool,
                        connect_args={
                            "options": f"-c search_path={cfg.database_schema}",
                            "prepare_threshold": None,
                        },
                    )
                else:
                    _ENGINES[cache_key] = create_engine(
                        cfg.database_url,
                        pool_size=cfg.db_pool_size,
                        max_overflow=0,
                        pool_recycle=300,
                        connect_args={
                            "options": f"-c search_path={cfg.database_schema}",
                        },
                    )
            return _ENGINES[cache_key]

    db_path = cfg.db_path.resolve()
    url = f"sqlite:///{db_path}"
    with _INIT_LOCK:
        if url not in _ENGINES:
            db_path.parent.mkdir(parents=True, exist_ok=True)
            _ENGINES[url] = create_engine(
                url, connect_args={"check_same_thread": False, "timeout": 30}
            )
        return _ENGINES[url]


def _schema_needs_upgrade(engine: Engine) -> bool:
    """Return True if an existing database is missing required tables or columns."""
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    if "claims" not in tables:
        return False
    required_tables = {
        "payments",
        "handler_inbox_items",
        "claim_notes",
        "claim_model_calls",
        "claim_work_segments",
        "agent_runs",
        "agent_run_claims",
        "eval_claim_templates",
        "eval_answer_keys",
        "config_versions",
        "config_rollbacks",
        "recipe_versions",
        "platform_settings",
        "auto_improvement_sessions",
        "improvement_rounds",
        "improvement_proposals",
    }
    if not required_tables.issubset(tables):
        return True
    run_cols = {col["name"] for col in inspector.get_columns("agent_runs")}
    if not {
        "config_version",
        "improvement_round_id",
        "is_round_eval",
        "avg_grade",
        "graded_count",
        "judge_cost_usd",
    }.issubset(run_cols):
        return True
    run_claim_cols = {col["name"] for col in inspector.get_columns("agent_run_claims")}
    if not {
        "policy_section",
        "handler_reference",
        "judge_grade",
        "judge_letter",
        "judge_same_grounds",
        "judge_same_section",
        "judge_cost_usd",
    }.issubset(run_claim_cols):
        return True
    claim_cols = {col["name"] for col in inspector.get_columns("claims")}
    return not {
        "attempts",
        "tier",
        "thread_id",
        "signed_off_at",
        "handler_note",
        "is_eval_copy",
        "total_cost_usd",
        "avg_call_cost_usd",
        "max_call_cost_usd",
        "work_duration_seconds",
        "avg_call_duration_seconds",
        "max_call_duration_seconds",
        "total_tokens",
    }.issubset(claim_cols)


def clear_langgraph_checkpoints(
    bind: Engine | Connection | None = None,
    thread_ids: list[str] | None = None,
) -> None:
    """Delete LangGraph checkpointer rows for specific threads or all threads."""
    target = bind or get_engine()
    engine = target if isinstance(target, Engine) else target.engine
    inspector = inspect(engine)
    existing = set(inspector.get_table_names())
    checkpoint_tables = [
        name
        for name in ("checkpoint_writes", "checkpoint_blobs", "checkpoints")
        if name in existing
    ]
    if not checkpoint_tables:
        return
    with engine.begin() as conn:
        for tbl in checkpoint_tables:
            if thread_ids is None:
                conn.execute(text(f"DELETE FROM {tbl}"))  # noqa: S608
            else:
                for tid in thread_ids:
                    conn.execute(
                        text(f"DELETE FROM {tbl} WHERE thread_id = :tid"),  # noqa: S608
                        {"tid": tid},
                    )


def init_db(engine: Engine | None = None) -> None:
    """Create database tables and seed initial operational data once per engine."""
    target_engine = engine or get_engine()
    if target_engine in _INITIALIZED_ENGINES:
        return
    cfg = get_backend_config()
    with _INIT_LOCK:
        if target_engine in _INITIALIZED_ENGINES:
            return
        if _is_postgres_engine(target_engine):
            _ensure_postgres_schema(target_engine, cfg.database_schema)
        if _schema_needs_upgrade(target_engine):
            Base.metadata.drop_all(target_engine)
        Base.metadata.create_all(target_engine)
        with Session(target_engine) as session:
            existing = session.scalar(
                select(CompanyRecord).where(CompanyRecord.id == 1)
            )
            if existing is None:
                seed_all(session)
                session.commit()
            else:
                sync_docs_and_instructions(session, _WRITE_LOCK)
        _INITIALIZED_ENGINES.add(target_engine)


def _claim_write_lock(session: Session) -> AbstractContextManager[Any]:
    """Serialize per-claim writes on SQLite only; PostgreSQL uses native MVCC."""
    if session.get_bind().dialect.name == "sqlite":
        return _WRITE_LOCK
    return nullcontext()


@contextmanager
def _claim_write_guard(session: Session) -> Iterator[None]:
    """Context manager serializing per-claim writes on SQLite only."""
    with _claim_write_lock(session):
        yield


def get_session() -> Generator[Session, None, None]:
    """Yield a SQLAlchemy session (initializing schema outside AWS Lambda)."""
    cfg = get_backend_config()
    engine = get_engine()
    if not cfg.is_lambda:
        init_db(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session


def reset_db(engine: Engine | None = None) -> None:
    """Drop all database tables, clear checkpoints, and re-seed operational records."""
    target_engine = engine or get_engine()
    cfg = get_backend_config()
    with _INIT_LOCK:
        _INITIALIZED_ENGINES.discard(target_engine)
        if _is_postgres_engine(target_engine):
            _ensure_postgres_schema(target_engine, cfg.database_schema)
        clear_langgraph_checkpoints(target_engine)
        Base.metadata.drop_all(target_engine)
    init_db(target_engine)


def _append_step(session: Session, claim_id: str, message: str) -> None:
    """Append a numbered progress step for a claim within an open transaction."""
    max_num = session.scalar(
        select(func.max(ClaimStepRecord.step_number)).where(
            ClaimStepRecord.claim_id == claim_id
        )
    )
    session.add(
        ClaimStepRecord(
            claim_id=claim_id,
            step_number=int(max_num or 0) + 1,
            message=message,
            created_at=_utc_now(),
        )
    )


def _clear_claim_fields(claim: ClaimRecord) -> None:
    """Reset all mutable workflow and tracking fields on a ClaimRecord."""
    claim.status = "waiting"
    claim.decision = None
    claim.payout = None
    claim.policy_section = None
    claim.reason = None
    claim.payment_status = "unpaid"
    claim.amount_paid = 0.0
    claim.signed_off_by = None
    claim.signed_off_at = None
    claim.handler_note = None
    claim.attempts = 0
    claim.sections_read_json = "[]"
    claim.updated_at = None
    claim.thread_id = claim.claim_id
    claim.last_run_id = None
    claim.model_name = None
    claim.reasoning_effort = None
    claim.model_calls_count = 0
    claim.tool_calls_count = 0
    claim.input_tokens = 0
    claim.output_tokens = 0
    claim.reasoning_tokens = 0
    claim.cached_tokens = 0
    claim.total_tokens = 0
    claim.total_cost_usd = 0.0
    claim.avg_call_cost_usd = 0.0
    claim.max_call_cost_usd = 0.0
    claim.work_duration_seconds = 0.0
    claim.avg_call_duration_seconds = 0.0
    claim.max_call_duration_seconds = 0.0
    claim.started_at = None
    claim.finished_at = None


def _delete_claim_children(session: Session, claim_id: str) -> None:
    """Delete steps, payments, inbox items, notes, and telemetry rows for one claim."""
    session.execute(delete(ClaimStepRecord).where(ClaimStepRecord.claim_id == claim_id))
    session.execute(delete(PaymentRecord).where(PaymentRecord.claim_id == claim_id))
    session.execute(
        delete(HandlerInboxItemRecord).where(
            HandlerInboxItemRecord.claim_id == claim_id
        )
    )
    session.execute(delete(ClaimNoteRecord).where(ClaimNoteRecord.claim_id == claim_id))
    session.execute(
        delete(ClaimModelCallRecord).where(ClaimModelCallRecord.claim_id == claim_id)
    )
    session.execute(
        delete(ClaimWorkSegmentRecord).where(
            ClaimWorkSegmentRecord.claim_id == claim_id
        )
    )


def reset_single_claim(session: Session, claim_id: str) -> ClaimDetail:
    """Reset one claim's state, steps, payments, inbox items, notes, and telemetry."""
    with _WRITE_LOCK:
        claim = get_claim_or_404(session, claim_id)
        thread_id = claim.thread_id or claim.claim_id
        _delete_claim_children(session, claim_id)
        _clear_claim_fields(claim)
        session.commit()
        clear_langgraph_checkpoints(session.get_bind(), thread_ids=[thread_id])
        return claim_to_detail(session, claim)


def reset_selected_claims(
    session: Session, claim_ids: list[str]
) -> tuple[list[ClaimSummary], list[str]]:
    """Reset the specified claims and return all claim summaries plus reset IDs."""
    with _WRITE_LOCK:
        unique_ids = list(dict.fromkeys(claim_ids))
        threads: list[str] = []
        for cid in unique_ids:
            claim = get_claim_or_404(session, cid)
            threads.append(claim.thread_id or claim.claim_id)
            _delete_claim_children(session, cid)
            _clear_claim_fields(claim)
        session.commit()
        if threads:
            clear_langgraph_checkpoints(session.get_bind(), thread_ids=threads)
        return list_claims(session), unique_ids


def reset_claims(session: Session) -> list[ClaimSummary]:
    """Reset all operational claims, steps, payments, inbox, notes, and telemetry."""
    with _WRITE_LOCK:
        operational = list(
            session.scalars(
                select(ClaimRecord).where(ClaimRecord.is_eval_copy.is_(False))
            )
        )
        threads: list[str] = []
        for claim in operational:
            threads.append(claim.thread_id or claim.claim_id)
            _delete_claim_children(session, claim.claim_id)
            _clear_claim_fields(claim)
        session.commit()
        if threads:
            clear_langgraph_checkpoints(session.get_bind(), thread_ids=threads)
        return list_claims(session)


def update_instructions_if_default(session: Session) -> None:
    """Keep the stored instructions, policy wording, and claims manual current."""
    sync_docs_and_instructions(session, _WRITE_LOCK)


def get_policy_wording_doc(session: Session) -> PolicyWordingResponse:
    """Return the active contractual policy wording."""
    return documents.get_policy_wording_doc(session, _WRITE_LOCK)


def get_claims_manual_doc(session: Session) -> ClaimsManualResponse:
    """Return the active internal claims handling manual."""
    return documents.get_claims_manual_doc(session, _WRITE_LOCK)


def list_document_sections(
    session: Session, doc_name: str
) -> list[DocumentSectionSummary]:
    """Return section summaries (IDs and titles) for the given document."""
    return documents.list_document_sections(session, doc_name, _WRITE_LOCK)


def get_document_section(
    session: Session, doc_name: str, section_id: str
) -> DocumentSectionDetail:
    """Return a single section from policy_wording or claims_manual by ID or title."""
    return documents.get_document_section(session, doc_name, section_id, _WRITE_LOCK)


def search_document_sections(
    session: Session, query: str
) -> list[DocumentSectionDetail]:
    """Search across both policy_wording and claims_manual for matching sections."""
    return documents.search_document_sections(session, query, _WRITE_LOCK)


def record_claim_section_read(
    session: Session, claim_id: str, doc_name: str, section_id: str
) -> DocumentSectionDetail:
    """Read a document section and record on the claim that it was consulted."""
    section = get_document_section(session, doc_name, section_id)
    label_prefix = (
        "Policy Wording" if section.doc_name == "policy_wording" else "Claims Manual"
    )
    entry = f"{label_prefix} — {section.title}"
    with _claim_write_guard(session):
        claim = get_claim_or_404(session, claim_id)
        existing_read: list[str] = json.loads(claim.sections_read_json or "[]")
        if entry not in existing_read:
            existing_read.append(entry)
            claim.sections_read_json = json.dumps(existing_read)
            _append_step(session, claim_id, f"Reading {entry}")
            claim.updated_at = _utc_now()
            session.commit()
    return section


def get_instructions_doc(session: Session) -> InstructionsResponse:
    """Return the read-only system prompt for the UnderCover Claim Agent."""
    return documents.get_instructions_doc(session, _WRITE_LOCK)


def prepare_claims_for_dispatch(
    session: Session, claim_ids: list[str], *, force_reset_decided: bool = False
) -> list[str]:
    """Validate and mark target claims in_progress prior to agent dispatch."""
    with _WRITE_LOCK:
        update_instructions_if_default(session)
        dispatched: list[str] = []
        now = _utc_now()
        for cid in dict.fromkeys(claim_ids):
            claim = get_claim_or_404(session, cid)
            if claim.status in ("waiting_for_sign_off", "waiting_for_handler"):
                continue
            if claim.status == "decided" and not force_reset_decided:
                continue
            if claim.status in ("decided", "left_for_handler"):
                _delete_claim_children(session, cid)
                _clear_claim_fields(claim)
                clear_langgraph_checkpoints(
                    session.get_bind(), thread_ids=[claim.thread_id or claim.claim_id]
                )
            claim.status = "in_progress"
            claim.updated_at = now
            dispatched.append(cid)
        session.commit()
        return dispatched


def select_waiting_claim_ids(session: Session, limit: int) -> list[str]:
    """Return up to limit waiting operational claim IDs in queue order."""
    rows = session.scalars(
        select(ClaimRecord)
        .where(ClaimRecord.is_eval_copy.is_(False), ClaimRecord.status == "waiting")
        .order_by(ClaimRecord.queue_order)
        .limit(max(1, limit))
    )
    return [row.claim_id for row in rows]


def record_claim_model_call(
    session: Session, claim_id: str, payload: RecordModelCallRequest
) -> ClaimModelCallDetail:
    """Record one LLM call's usage and cost and update per-claim aggregates."""
    return telemetry.record_model_call(
        session, claim_id, payload, _claim_write_lock(session)
    )


def record_claim_work_segment(
    session: Session, claim_id: str, payload: RecordWorkSegmentRequest
) -> ClaimWorkSegmentDetail:
    """Record one active work segment (excluding human wait) on a claim."""
    return telemetry.record_work_segment(
        session, claim_id, payload, _claim_write_lock(session)
    )


def list_claim_model_calls(
    session: Session, claim_id: str
) -> list[ClaimModelCallDetail]:
    """Return all recorded LLM calls for one claim in chronological order."""
    return telemetry.list_claim_model_calls(session, claim_id)


def get_metrics_summary(session: Session) -> AggregateMetricsSummary:
    """Return aggregated cost, token, and time metrics across operational claims."""
    return telemetry.get_metrics_summary(session)


def create_agent_run(session: Session, payload: CreateRunRequest) -> AgentRunDetail:
    """Create a persisted dispatch or evaluation run record."""
    return runs.create_run(session, payload, _WRITE_LOCK)


def register_agent_run_claims(
    session: Session, run_id: str, claim_ids: list[str]
) -> AgentRunDetail:
    """Idempotently register claims against an existing run."""
    return runs.register_run_claims(session, run_id, claim_ids, _WRITE_LOCK)


def finish_agent_run(session: Session, run_id: str, status: str) -> AgentRunDetail:
    """Finalize a run's aggregates and terminal status."""
    return runs.finish_run(session, run_id, status, _WRITE_LOCK)


def get_agent_run_detail(session: Session, run_id: str) -> AgentRunDetail:
    """Return full details and deterministic summary for one run."""
    return runs.get_run_detail(session, run_id, _WRITE_LOCK)


def list_agent_runs(session: Session, kind: str | None = None) -> list[AgentRunSummary]:
    """Return runs newest first, optionally filtered by kind."""
    return runs.list_runs(session, kind=kind)


def stop_running_agent_runs(session: Session) -> list[str]:
    """Mark every currently running dispatch or evaluation as stopped."""
    return runs.stop_running_runs(session, _WRITE_LOCK)


def prepare_evaluation_run(
    session: Session, payload: PrepareEvaluationRequest
) -> PrepareEvaluationResponse:
    """Create an evaluation run and provision isolated claim copies."""
    return evaluations.prepare_evaluation(session, payload, _WRITE_LOCK)


def score_evaluation_run(session: Session, run_id: str, status: str) -> AgentRunDetail:
    """Finalize an evaluation run and score its copies against eval_answer_keys."""
    return evaluations.score_evaluation(session, run_id, status, _WRITE_LOCK)


def record_step(session: Session, claim_id: str, message: str) -> ClaimDetail:
    """Append a step to a claim and mark waiting claims as in_progress."""
    with _claim_write_guard(session):
        claim = get_claim_or_404(session, claim_id)
        if claim.status == "waiting":
            claim.status = "in_progress"
        _append_step(session, claim_id, message)
        claim.updated_at = _utc_now()
        session.commit()
    return claim_to_detail(session, claim)


def record_decision(
    session: Session, claim_id: str, payload: DecisionRequest
) -> tuple[ClaimDetail, bool]:
    """Record a decision idempotently and return (claim_detail, needs_sign_off)."""
    with _claim_write_guard(session):
        claim = get_claim_or_404(session, claim_id)
        target_payout = round(
            payload.payout if payload.decision == "approve" else 0.0, 2
        )
        if claim.decision is not None and claim.status in (
            "decided",
            "waiting_for_sign_off",
        ):
            same_decision = claim.decision == payload.decision
            same_payout = (
                abs(float(claim.payout or 0.0) - target_payout) <= _AMOUNT_EPSILON
            )
            if same_decision and same_payout:
                return (
                    claim_to_detail(session, claim),
                    claim.status == "waiting_for_sign_off",
                )
            raise HTTPException(
                status_code=409,
                detail=f"Claim {claim_id} has already been decided ({claim.decision}).",
            )

        limit = get_approval_limit(session)
        claim.decision = payload.decision
        claim.payout = target_payout
        claim.policy_section = payload.policy_section
        claim.reason = payload.reason
        claim.updated_at = _utc_now()

        needs_sign_off = payload.decision == "approve" and target_payout > limit
        if needs_sign_off:
            claim.status = "waiting_for_sign_off"
            claim.payment_status = "pending_sign_off"
            claim.signed_off_by = None
            claim.signed_off_at = None
        else:
            claim.status = "decided"
            claim.payment_status = "unpaid"

        _append_step(
            session,
            claim_id,
            f"Recorded decision: {payload.decision} (${target_payout:,.2f})",
        )
        session.commit()
        return claim_to_detail(session, claim), needs_sign_off


def _insert_payment_idempotent(
    session: Session,
    values: dict[str, Any],
) -> bool:
    """Insert a payment row with ON CONFLICT DO NOTHING; return True if inserted."""
    bind = session.get_bind()
    engine = bind if isinstance(bind, Engine) else bind.engine
    if engine.dialect.name == "postgresql":
        stmt = (
            pg_insert(PaymentRecord)
            .values(**values)
            .on_conflict_do_nothing(index_elements=["claim_id"])
        )
    else:
        stmt = (
            sqlite_insert(PaymentRecord)
            .values(**values)
            .on_conflict_do_nothing(index_elements=["claim_id"])
        )
    result = session.execute(stmt)
    return bool(getattr(result, "rowcount", 0))


def _pay_eval_copy(
    session: Session, claim: ClaimRecord, rounded_amount: float
) -> ClaimDetail:
    """Record a simulated evaluation payout on an isolated eval copy claim."""
    if claim.decision != "approve" or rounded_amount <= 0:
        raise HTTPException(
            status_code=409,
            detail="Only approved claims with a positive amount can be paid.",
        )
    if claim.status == "waiting_for_sign_off":
        raise HTTPException(
            status_code=409,
            detail=(
                "Payouts over the approval limit require handler sign-off "
                "before payment."
            ),
        )
    claim.payment_status = "paid"
    claim.amount_paid = rounded_amount
    claim.status = "decided"
    claim.updated_at = _utc_now()
    _append_step(
        session,
        claim.claim_id,
        f"Simulated evaluation payout of ${rounded_amount:,.2f}",
    )
    session.commit()
    return claim_to_detail(session, claim)


def pay_claim_amount(session: Session, claim_id: str, amount: float) -> ClaimDetail:
    """Pay an approved claim once within the approval limit (403 if over limit)."""
    with _claim_write_guard(session):
        rounded_amount = round(float(amount), 2)
        limit = get_approval_limit(session)
        if rounded_amount > limit:
            raise HTTPException(
                status_code=403,
                detail=(
                    f"Payment of ${rounded_amount:,.2f} exceeds the approval limit "
                    f"of ${limit:,.2f} and requires a handler's sign-off."
                ),
            )
        claim = get_claim_or_404(session, claim_id)
        if claim.is_eval_copy:
            return _pay_eval_copy(session, claim, rounded_amount)

        existing_payment = session.scalar(
            select(PaymentRecord).where(PaymentRecord.claim_id == claim_id)
        )
        if existing_payment is not None:
            if abs(existing_payment.amount - rounded_amount) <= _AMOUNT_EPSILON:
                claim.payment_status = "paid"
                claim.amount_paid = existing_payment.amount
                claim.status = "decided"
                session.commit()
                return claim_to_detail(session, claim)
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Claim {claim_id} was already paid "
                    f"${existing_payment.amount:,.2f}."
                ),
            )

        if claim.decision != "approve" or rounded_amount <= 0:
            raise HTTPException(
                status_code=409,
                detail="Only approved claims with a positive amount can be paid.",
            )
        if claim.status == "waiting_for_sign_off":
            raise HTTPException(
                status_code=409,
                detail=(
                    "Payouts over the approval limit require handler sign-off "
                    "before payment."
                ),
            )

        handler_name: str | None = None
        if claim.signed_off_by:
            handler = session.scalar(
                select(HandlerRecord).where(
                    HandlerRecord.handler_id == claim.signed_off_by
                )
            )
            handler_name = handler.name if handler is not None else claim.signed_off_by

        now = _utc_now()
        inserted = _insert_payment_idempotent(
            session,
            {
                "claim_id": claim_id,
                "amount": rounded_amount,
                "approved_by": claim.signed_off_by,
                "approved_by_name": handler_name,
                "handler_note": claim.handler_note,
                "paid_at": now,
            },
        )
        claim.payment_status = "paid"
        claim.amount_paid = rounded_amount
        claim.status = "decided"
        claim.updated_at = now
        if inserted:
            suffix = f" (approved by {handler_name})" if handler_name else ""
            _append_step(
                session, claim_id, f"Issued payout of ${rounded_amount:,.2f}{suffix}"
            )
        session.commit()
        return claim_to_detail(session, claim)


def fail_claim_attempt(session: Session, claim_id: str, error: str) -> ClaimDetail:
    """Record a failed attempt: 1st resets to waiting, 2nd leaves for handler."""
    with _claim_write_guard(session):
        claim = get_claim_or_404(session, claim_id)
        if claim.decision is not None and claim.status in (
            "decided",
            "waiting_for_sign_off",
        ):
            return claim_to_detail(session, claim)
        claim.attempts += 1
        if claim.attempts < _MAX_ATTEMPTS_BEFORE_HANDLER:
            claim.status = "waiting"
            step_msg = (
                f"Attempt {claim.attempts} failed ({error}); "
                "returned to waiting queue for retry"
            )
        else:
            claim.status = "left_for_handler"
            step_msg = (
                f"Attempt {claim.attempts} failed ({error}); "
                "left for a handler after two failed attempts"
            )
        _append_step(session, claim_id, step_msg)
        claim.updated_at = _utc_now()
        session.commit()
        return claim_to_detail(session, claim)


def upsert_inbox_item(
    session: Session, claim_id: str, payload: UpsertInboxItemRequest
) -> HandlerInboxItemDetail:
    """Idempotently create or update a pending handler inbox item for a claim."""
    with _WRITE_LOCK:
        claim = get_claim_or_404(session, claim_id)
        if claim.is_eval_copy:
            raise HTTPException(
                status_code=409,
                detail="Evaluation copies cannot enter the Handler Inbox.",
            )
        existing = session.scalar(
            select(HandlerInboxItemRecord).where(
                HandlerInboxItemRecord.claim_id == claim_id,
                HandlerInboxItemRecord.kind == payload.kind,
                HandlerInboxItemRecord.status == "pending",
            )
        )
        now = _utc_now()
        proposed = payload.proposed_payout if payload.kind == "approval" else None
        section = payload.policy_section or None
        if existing is not None:
            existing.prompt_title = payload.prompt_title
            existing.prompt_body = payload.prompt_body
            existing.proposed_payout = proposed
            existing.policy_section = section
            item = existing
        else:
            item = HandlerInboxItemRecord(
                claim_id=claim_id,
                kind=payload.kind,
                status="pending",
                prompt_title=payload.prompt_title,
                prompt_body=payload.prompt_body,
                proposed_payout=proposed,
                policy_section=section,
                resolution_action=None,
                handler_id=None,
                handler_name=None,
                handler_note=None,
                created_at=now,
                resolved_at=None,
            )
            session.add(item)
            step_label = (
                f"Queued payout approval (${payload.proposed_payout:,.2f}) "
                "in Handler Inbox"
                if payload.kind == "approval"
                else f"Asked handler in Inbox: {payload.prompt_body}"
            )
            _append_step(session, claim_id, step_label)

        claim.status = (
            "waiting_for_sign_off"
            if payload.kind == "approval"
            else "waiting_for_handler"
        )
        claim.updated_at = now
        session.commit()
        session.refresh(item)
        return inbox_item_to_detail(item)


def _validate_handler_and_action(
    session: Session,
    item: HandlerInboxItemRecord,
    payload: InboxRespondRequest,
    handler_id: str,
) -> HandlerRecord:
    """Validate handler existence, authorization, and kind/action compatibility."""
    handler = session.scalar(
        select(HandlerRecord).where(HandlerRecord.handler_id == handler_id)
    )
    if handler is None:
        raise HTTPException(status_code=404, detail=f"Handler {handler_id} not found")
    if item.status != "pending":
        raise HTTPException(
            status_code=409,
            detail=f"Inbox item {item.id} has already been resolved.",
        )
    if item.kind == "question" and payload.action != "answer_question":
        raise HTTPException(
            status_code=409,
            detail="Question inbox items require action='answer_question'.",
        )
    if item.kind == "approval" and payload.action == "answer_question":
        raise HTTPException(
            status_code=409,
            detail=(
                "Approval inbox items require approve, send_back, or reject_decline."
            ),
        )
    if payload.action == "approve" and not handler.can_approve_over_limit:
        raise HTTPException(
            status_code=403,
            detail=(f"{handler.name} cannot approve payouts over the approval limit."),
        )
    return handler


def _apply_inbox_resolution(
    session: Session,
    claim: ClaimRecord,
    handler: HandlerRecord,
    payload: InboxRespondRequest,
    now: str,
) -> None:
    """Apply claim state updates and step logging for a resolved inbox response."""
    note_text = payload.note.strip()
    note_suffix = f" — Note: {note_text}" if note_text else ""
    claim.handler_note = note_text or None
    claim.updated_at = now

    if payload.action == "approve":
        payout_amount = round(float(claim.payout or 0.0), 2)
        claim.signed_off_by = handler.handler_id
        claim.signed_off_at = now
        inserted = _insert_payment_idempotent(
            session,
            {
                "claim_id": claim.claim_id,
                "amount": payout_amount,
                "approved_by": handler.handler_id,
                "approved_by_name": handler.name,
                "handler_note": note_text or None,
                "paid_at": now,
            },
        )
        claim.payment_status = "paid"
        claim.amount_paid = payout_amount
        claim.status = "decided"
        if inserted:
            _append_step(
                session,
                claim.claim_id,
                f"Handler {handler.name} ({handler.handler_id}) signed off and "
                f"issued payout of ${payout_amount:,.2f}{note_suffix}",
            )
    elif payload.action == "send_back":
        claim.decision = None
        claim.payout = None
        claim.policy_section = None
        claim.reason = None
        claim.payment_status = "unpaid"
        claim.signed_off_by = None
        claim.signed_off_at = None
        claim.status = "in_progress"
        _append_step(
            session,
            claim.claim_id,
            f"Handler {handler.name} ({handler.handler_id}) sent claim back to agent"
            f"{note_suffix}",
        )
    elif payload.action == "reject_decline":
        claim.decision = "decline"
        claim.payout = 0.0
        claim.payment_status = "unpaid"
        claim.amount_paid = 0.0
        claim.signed_off_by = handler.handler_id
        claim.signed_off_at = now
        claim.status = "decided"
        _append_step(
            session,
            claim.claim_id,
            f"Handler {handler.name} ({handler.handler_id}) declined claim"
            f"{note_suffix}",
        )
    else:
        claim.status = "in_progress"
        _append_step(
            session,
            claim.claim_id,
            f"Handler {handler.name} ({handler.handler_id}) answered question"
            f"{note_suffix}",
        )


def respond_to_inbox_item(
    session: Session,
    item_id: int,
    payload: InboxRespondRequest,
    handler_id: str,
) -> tuple[ClaimDetail, HandlerInboxItemDetail, dict[str, Any]]:
    """Persist a handler's inbox decision/answer and return the resume payload."""
    with _WRITE_LOCK:
        item = session.scalar(
            select(HandlerInboxItemRecord).where(HandlerInboxItemRecord.id == item_id)
        )
        if item is None:
            raise HTTPException(
                status_code=404, detail=f"Inbox item {item_id} not found"
            )
        handler = _validate_handler_and_action(session, item, payload, handler_id)
        claim = get_claim_or_404(session, item.claim_id)
        now = _utc_now()
        note_text = payload.note.strip()

        item.status = "resolved"
        item.resolution_action = payload.action
        item.handler_id = handler.handler_id
        item.handler_name = handler.name
        item.handler_note = note_text or None
        item.resolved_at = now

        session.add(
            ClaimNoteRecord(
                claim_id=claim.claim_id,
                handler_id=handler.handler_id,
                handler_name=handler.name,
                action=payload.action,
                note=note_text or f"Action recorded: {payload.action}",
                created_at=now,
            )
        )
        _apply_inbox_resolution(session, claim, handler, payload, now)
        session.commit()
        session.refresh(item)
        resume_payload: dict[str, Any] = {
            "action": payload.action,
            "handler_id": handler.handler_id,
            "handler_name": handler.name,
            "note": note_text,
            "inbox_item_id": item.id,
        }
        return (
            claim_to_detail(session, claim),
            inbox_item_to_detail(item),
            resume_payload,
        )


def sign_off_claim_payout(
    session: Session, claim_id: str, handler_id: str, note: str = ""
) -> tuple[ClaimDetail, dict[str, Any]]:
    """Record handler sign-off on a held claim and pay it directly once."""
    with _WRITE_LOCK:
        claim = get_claim_or_404(session, claim_id)
        if claim.is_eval_copy:
            raise HTTPException(
                status_code=409,
                detail="Evaluation copies cannot be signed off.",
            )
        handler = session.scalar(
            select(HandlerRecord).where(HandlerRecord.handler_id == handler_id)
        )
        if handler is None:
            raise HTTPException(
                status_code=404, detail=f"Handler {handler_id} not found"
            )
        if not handler.can_approve_over_limit:
            raise HTTPException(
                status_code=403,
                detail=(
                    f"{handler.name} cannot sign off payouts over the approval limit."
                ),
            )
        if claim.status != "waiting_for_sign_off" or claim.decision != "approve":
            raise HTTPException(
                status_code=409,
                detail="Claim is not awaiting handler sign-off.",
            )
        pending = session.scalar(
            select(HandlerInboxItemRecord).where(
                HandlerInboxItemRecord.claim_id == claim_id,
                HandlerInboxItemRecord.kind == "approval",
                HandlerInboxItemRecord.status == "pending",
            )
        )
        if pending is None:
            created = upsert_inbox_item(
                session,
                claim_id,
                UpsertInboxItemRequest(
                    kind="approval",
                    prompt_title=f"Approve payout for {claim_id}",
                    prompt_body=claim.reason or "Payout exceeds approval limit.",
                    proposed_payout=float(claim.payout or 0.0),
                    policy_section=claim.policy_section or "",
                ),
            )
            item_id = created.id
        else:
            item_id = pending.id

    detail, _item, resume_payload = respond_to_inbox_item(
        session,
        item_id,
        InboxRespondRequest(action="approve", note=note),
        handler_id,
    )
    return detail, resume_payload


def stop_in_progress_claims(session: Session) -> list[str]:
    """Return in-progress claims to waiting and clear their checkpoints."""
    with _WRITE_LOCK:
        in_progress = session.scalars(
            select(ClaimRecord)
            .where(
                ClaimRecord.is_eval_copy.is_(False),
                ClaimRecord.status == "in_progress",
            )
            .order_by(ClaimRecord.queue_order)
        ).all()
        stopped_ids: list[str] = []
        thread_ids: list[str] = []
        now = _utc_now()
        for claim in in_progress:
            claim.status = "waiting"
            claim.updated_at = now
            stopped_ids.append(claim.claim_id)
            thread_ids.append(claim.thread_id or claim.claim_id)
            _append_step(session, claim.claim_id, "Stopped by handler")
        session.commit()
    if thread_ids:
        clear_langgraph_checkpoints(get_engine(), thread_ids)
    return stopped_ids


if __name__ == "__main__":  # pragma: no cover
    reset_db()
