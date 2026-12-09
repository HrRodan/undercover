"""SQLAlchemy 2.x ORM models for the UnderCover backend."""

from sqlalchemy import Boolean, Float, Index, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Base class for all UnderCover ORM models."""


class CompanyRecord(Base):
    """Company configuration and approval thresholds."""

    __tablename__ = "company"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    currency: Mapped[str] = mapped_column(String(16))
    payout_approval_limit: Mapped[float] = mapped_column(Float)
    claim_filing_window_days: Mapped[int] = mapped_column(Integer)
    pre_existing_look_back_days: Mapped[int] = mapped_column(Integer)
    policy_wording_version: Mapped[str] = mapped_column(String(32))
    claims_manual_version: Mapped[str] = mapped_column(String(32))
    raw_json: Mapped[str] = mapped_column(Text)


class PlanRecord(Base):
    """Insurance plan tier and benefit limits."""

    __tablename__ = "plans"

    plan: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    trip_cancellation_max: Mapped[float] = mapped_column(Float)
    trip_delay_waiting_hours: Mapped[int] = mapped_column(Integer)
    trip_delay_max: Mapped[float] = mapped_column(Float)
    baggage_delay_waiting_hours: Mapped[int] = mapped_column(Integer)
    baggage_delay_max: Mapped[float] = mapped_column(Float)
    baggage_max: Mapped[float] = mapped_column(Float)
    per_item_limit: Mapped[float] = mapped_column(Float)
    passport_max: Mapped[float] = mapped_column(Float)
    emergency_medical_max: Mapped[float] = mapped_column(Float)
    deductible: Mapped[float] = mapped_column(Float)
    deductible_applies_to_json: Mapped[str] = mapped_column(Text)


class AddOnRecord(Base):
    """Optional policy add-on coverage."""

    __tablename__ = "add_ons"

    add_on: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    effect: Mapped[str] = mapped_column(Text)
    electronics_per_item_limit: Mapped[float | None] = mapped_column(
        Float, nullable=True
    )


class PolicyRecord(Base):
    """Customer travel insurance policy record."""

    __tablename__ = "policies"

    policy_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    customer_id: Mapped[str] = mapped_column(String(64), index=True)
    plan: Mapped[str] = mapped_column(String(64))
    add_ons_json: Mapped[str] = mapped_column(Text)
    purchased_on: Mapped[str] = mapped_column(String(32))
    sold_through: Mapped[str] = mapped_column(String(200))
    trip_json: Mapped[str] = mapped_column(Text)
    travelers_json: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32))


class CustomerRecord(Base):
    """Insured customer record and prior claim history."""

    __tablename__ = "customers"

    customer_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str] = mapped_column(String(64))
    date_of_birth: Mapped[str] = mapped_column(String(32))
    address_json: Mapped[str] = mapped_column(Text)
    customer_since: Mapped[str] = mapped_column(String(32))
    previous_claims_json: Mapped[str] = mapped_column(Text)


class HandlerRecord(Base):
    """Claims handler profile."""

    __tablename__ = "handlers"

    handler_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(200))
    can_approve_over_limit: Mapped[bool] = mapped_column(Boolean)


class ClaimRecord(Base):
    """Travel insurance claim in the operational queue."""

    __tablename__ = "claims"

    claim_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    queue_order: Mapped[int] = mapped_column(Integer, index=True)
    tier: Mapped[str] = mapped_column(String(32), default="standard", index=True)
    thread_id: Mapped[str] = mapped_column(String(128), default="")
    policy_id: Mapped[str] = mapped_column(String(64), index=True)
    customer_id: Mapped[str] = mapped_column(String(64), index=True)
    claim_type: Mapped[str] = mapped_column(String(64))
    submitted_on: Mapped[str] = mapped_column(String(32))
    incident_date: Mapped[str] = mapped_column(String(32))
    incident_location: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(Text)
    story: Mapped[str] = mapped_column(Text)
    items_json: Mapped[str] = mapped_column(Text)
    amount_claimed: Mapped[float] = mapped_column(Float)
    documents_json: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(64), default="waiting", index=True)
    decision: Mapped[str | None] = mapped_column(String(32), nullable=True)
    payout: Mapped[float | None] = mapped_column(Float, nullable=True)
    policy_section: Mapped[str | None] = mapped_column(String(200), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    payment_status: Mapped[str] = mapped_column(String(64), default="unpaid")
    amount_paid: Mapped[float] = mapped_column(Float, default=0.0)
    signed_off_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    signed_off_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    handler_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    sections_read_json: Mapped[str] = mapped_column(Text, default="[]")
    updated_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_eval_copy: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    eval_run_id: Mapped[str | None] = mapped_column(
        String(64), nullable=True, index=True
    )
    last_run_id: Mapped[str | None] = mapped_column(
        String(64), nullable=True, index=True
    )
    model_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reasoning_effort: Mapped[str | None] = mapped_column(String(32), nullable=True)
    model_calls_count: Mapped[int] = mapped_column(Integer, default=0)
    tool_calls_count: Mapped[int] = mapped_column(Integer, default=0)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    reasoning_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cached_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    avg_call_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    max_call_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    work_duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    avg_call_duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    max_call_duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    started_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    finished_at: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ClaimModelCallRecord(Base):
    """Granular telemetry for a single LLM invocation on a claim."""

    __tablename__ = "claim_model_calls"
    __table_args__ = (
        Index("ix_claim_model_calls_claim_created", "claim_id", "created_at"),
        Index("ix_claim_model_calls_run_claim", "run_id", "claim_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    claim_id: Mapped[str] = mapped_column(String(64), index=True)
    run_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    attempt_number: Mapped[int] = mapped_column(Integer, default=1)
    node_name: Mapped[str] = mapped_column(String(32))
    phase: Mapped[str] = mapped_column(String(32))
    model_name: Mapped[str] = mapped_column(String(128))
    reasoning_effort: Mapped[str] = mapped_column(String(32))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    reasoning_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cached_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[str] = mapped_column(String(64))


class ClaimWorkSegmentRecord(Base):
    """Active agent execution segment on a claim, excluding human sign-off waits."""

    __tablename__ = "claim_work_segments"
    __table_args__ = (
        Index("ix_claim_work_segments_claim_started", "claim_id", "started_at"),
        Index("ix_claim_work_segments_run_claim", "run_id", "claim_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    claim_id: Mapped[str] = mapped_column(String(64), index=True)
    run_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    attempt_number: Mapped[int] = mapped_column(Integer, default=1)
    phase: Mapped[str] = mapped_column(String(32))
    outcome: Mapped[str] = mapped_column(String(32))
    started_at: Mapped[str] = mapped_column(String(64))
    finished_at: Mapped[str] = mapped_column(String(64))
    duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    model_calls_count: Mapped[int] = mapped_column(Integer, default=0)
    tool_calls_count: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)


class AgentRunRecord(Base):
    """Persisted dispatch or evaluation run with aggregated telemetry and scores."""

    __tablename__ = "agent_runs"
    __table_args__ = (Index("ix_agent_runs_kind_started", "kind", "started_at"),)

    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    status: Mapped[str] = mapped_column(String(32), default="running", index=True)
    dataset: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tiny_only: Mapped[bool] = mapped_column(Boolean, default=False)
    concurrency: Mapped[int] = mapped_column(Integer, default=3)
    config_version: Mapped[int] = mapped_column(Integer, default=1, index=True)
    improvement_round_id: Mapped[str | None] = mapped_column(
        String(64), nullable=True, index=True
    )
    is_round_eval: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    model_name: Mapped[str] = mapped_column(String(128))
    reasoning_effort: Mapped[str] = mapped_column(String(32))
    claim_count: Mapped[int] = mapped_column(Integer, default=0)
    completed_count: Mapped[int] = mapped_column(Integer, default=0)
    approved_count: Mapped[int] = mapped_column(Integer, default=0)
    declined_count: Mapped[int] = mapped_column(Integer, default=0)
    referred_count: Mapped[int] = mapped_column(Integer, default=0)
    waiting_sign_off_count: Mapped[int] = mapped_column(Integer, default=0)
    left_for_handler_count: Mapped[int] = mapped_column(Integer, default=0)
    in_progress_count: Mapped[int] = mapped_column(Integer, default=0)
    total_model_calls: Mapped[int] = mapped_column(Integer, default=0)
    total_input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_reasoning_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_cached_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    avg_cost_per_claim_usd: Mapped[float] = mapped_column(Float, default=0.0)
    min_cost_per_claim_usd: Mapped[float] = mapped_column(Float, default=0.0)
    max_cost_per_claim_usd: Mapped[float] = mapped_column(Float, default=0.0)
    wall_duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    sum_claim_duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    avg_claim_duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    min_claim_duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    max_claim_duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    decision_accuracy: Mapped[float | None] = mapped_column(Float, nullable=True)
    accuracy: Mapped[float | None] = mapped_column(Float, nullable=True)
    cost_of_mistakes: Mapped[float | None] = mapped_column(Float, nullable=True)
    straight_through_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    cohens_kappa: Mapped[float | None] = mapped_column(Float, nullable=True)
    precision_approve: Mapped[float | None] = mapped_column(Float, nullable=True)
    recall_approve: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_grade: Mapped[float | None] = mapped_column(Float, nullable=True)
    graded_count: Mapped[int] = mapped_column(Integer, default=0)
    judge_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    started_at: Mapped[str] = mapped_column(String(64))
    finished_at: Mapped[str | None] = mapped_column(String(64), nullable=True)


class AgentRunClaimRecord(Base):
    """Per-claim outcome, telemetry snapshot, and eval comparison within one run."""

    __tablename__ = "agent_run_claims"
    __table_args__ = (
        Index("ix_agent_run_claims_run_claim", "run_id", "claim_id", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True)
    claim_id: Mapped[str] = mapped_column(String(64), index=True)
    source_claim_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(64), default="waiting")
    decision: Mapped[str | None] = mapped_column(String(32), nullable=True)
    payout: Mapped[float | None] = mapped_column(Float, nullable=True)
    policy_section: Mapped[str | None] = mapped_column(String(200), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    model_calls_count: Mapped[int] = mapped_column(Integer, default=0)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    reasoning_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cached_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    work_duration_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    started_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    finished_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
    handler_decision: Mapped[str | None] = mapped_column(String(32), nullable=True)
    handler_payout: Mapped[float | None] = mapped_column(Float, nullable=True)
    handler_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    handler_reference: Mapped[str | None] = mapped_column(String(200), nullable=True)
    decision_match: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    is_right: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    mistake_cost: Mapped[float | None] = mapped_column(Float, nullable=True)
    mistake_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    judge_grade: Mapped[float | None] = mapped_column(Float, nullable=True)
    judge_letter: Mapped[str | None] = mapped_column(String(8), nullable=True)
    judge_same_grounds: Mapped[float | None] = mapped_column(Float, nullable=True)
    judge_same_section: Mapped[float | None] = mapped_column(Float, nullable=True)
    judge_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)


class ClaimStepRecord(Base):
    """Step-by-step log entry recorded while the agent processes a claim."""

    __tablename__ = "claim_steps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    claim_id: Mapped[str] = mapped_column(String(64), index=True)
    step_number: Mapped[int] = mapped_column(Integer)
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(64))


class PaymentRecord(Base):
    """Single-payment ledger enforcing at most one payout per claim."""

    __tablename__ = "payments"

    claim_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    amount: Mapped[float] = mapped_column(Float)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_by_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    handler_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    paid_at: Mapped[str] = mapped_column(String(64))


class HandlerInboxItemRecord(Base):
    """Persistent human-in-the-loop inbox item for approvals and agent questions."""

    __tablename__ = "handler_inbox_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    claim_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    prompt_title: Mapped[str] = mapped_column(String(255))
    prompt_body: Mapped[str] = mapped_column(Text)
    proposed_payout: Mapped[float | None] = mapped_column(Float, nullable=True)
    policy_section: Mapped[str | None] = mapped_column(String(200), nullable=True)
    resolution_action: Mapped[str | None] = mapped_column(String(64), nullable=True)
    handler_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    handler_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    handler_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[str] = mapped_column(String(64))
    resolved_at: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ClaimNoteRecord(Base):
    """Persistent audit log of handler notes, approvals, rejections, and answers."""

    __tablename__ = "claim_notes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    claim_id: Mapped[str] = mapped_column(String(64), index=True)
    handler_id: Mapped[str] = mapped_column(String(64))
    handler_name: Mapped[str] = mapped_column(String(200))
    action: Mapped[str] = mapped_column(String(64))
    note: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(64))


class PolicyWordingRecord(Base):
    """Contractual policy wording text."""

    __tablename__ = "policy_wording"

    version: Mapped[str] = mapped_column(String(32), primary_key=True)
    content: Mapped[str] = mapped_column(Text)


class ClaimsManualRecord(Base):
    """Internal claims handling manual text."""

    __tablename__ = "claims_manual"

    version: Mapped[str] = mapped_column(String(32), primary_key=True)
    content: Mapped[str] = mapped_column(Text)


class InstructionsRecord(Base):
    """Read-only system instructions for the UnderCover Claim Agent."""

    __tablename__ = "instructions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    instructions: Mapped[str] = mapped_column(Text)
    claim_instructions: Mapped[str] = mapped_column(Text, default="")


class EvalClaimTemplateRecord(Base):
    """Isolated claim templates used to spawn evaluation copies off the queue."""

    __tablename__ = "eval_claim_templates"
    __table_args__ = (
        Index("ix_eval_templates_dataset_order", "dataset", "sort_order"),
    )

    dataset: Mapped[str] = mapped_column(String(64), primary_key=True)
    claim_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tier: Mapped[str] = mapped_column(String(32), default="standard")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    tiny: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    claim_json: Mapped[str] = mapped_column(Text)


class EvalAnswerKeyRecord(Base):
    """Isolated ground-truth handler decisions read exclusively by backend scoring."""

    __tablename__ = "eval_answer_keys"

    dataset: Mapped[str] = mapped_column(String(64), primary_key=True)
    claim_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    decision: Mapped[str] = mapped_column(String(32))
    payout: Mapped[float] = mapped_column(Float, default=0.0)
    reason: Mapped[str] = mapped_column(Text)
    tiny: Mapped[bool] = mapped_column(Boolean, default=False)
    difficulty: Mapped[str] = mapped_column(String(64), default="")
    reference: Mapped[str] = mapped_column(String(200), default="")


class ConfigVersionRecord(Base):
    """Versioned Claim Agent configuration (instructions, model, reasoning effort)."""

    __tablename__ = "config_versions"

    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    parent_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    instructions: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(String(128))
    reasoning_effort: Mapped[str] = mapped_column(String(32))
    reason: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(32), default="seed")
    status: Mapped[str] = mapped_column(String(32), default="active")
    is_current: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    proposed_by: Mapped[str] = mapped_column(String(128))
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_by_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    round_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    diff_added_lines: Mapped[int] = mapped_column(Integer, default=0)
    diff_removed_lines: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[str] = mapped_column(String(64))
    approved_at: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ConfigRollbackRecord(Base):
    """Audit trail entry recorded whenever a handler rolls back active configuration."""

    __tablename__ = "config_rollbacks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    from_version: Mapped[int] = mapped_column(Integer)
    to_version: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text)
    handler_id: Mapped[str] = mapped_column(String(64))
    handler_name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[str] = mapped_column(String(64))


class RecipeVersionRecord(Base):
    """Versioned recipe followed by the UnderCover Improver Agent."""

    __tablename__ = "recipe_versions"

    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    parent_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    is_current: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    proposed_by: Mapped[str] = mapped_column(String(128))
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_by_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    round_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    diff_added_lines: Mapped[int] = mapped_column(Integer, default=0)
    diff_removed_lines: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[str] = mapped_column(String(64))
    approved_at: Mapped[str | None] = mapped_column(String(64), nullable=True)


class PlatformSettingsRecord(Base):
    """Editable operational and self-improvement settings persisted in the DB."""

    __tablename__ = "platform_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    payout_approval_limit: Mapped[float] = mapped_column(Float)
    objective_accuracy: Mapped[float] = mapped_column(Float)
    objective_grade: Mapped[float] = mapped_column(Float)
    noise_accuracy: Mapped[float] = mapped_column(Float)
    noise_grade: Mapped[float] = mapped_column(Float)
    noise_cost_per_claim: Mapped[float] = mapped_column(Float)
    noise_seconds_per_claim: Mapped[float] = mapped_column(Float)
    tolerance_accuracy: Mapped[float] = mapped_column(Float)
    tolerance_grade: Mapped[float] = mapped_column(Float)
    tolerance_cost_per_claim: Mapped[float] = mapped_column(Float)
    tolerance_seconds_per_claim: Mapped[float] = mapped_column(Float)
    round_spending_limit_usd: Mapped[float] = mapped_column(Float)
    improver_eval_concurrency: Mapped[int] = mapped_column(Integer)
    default_auto_rounds: Mapped[int] = mapped_column(Integer, default=3)
    updated_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_by_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    updated_at: Mapped[str | None] = mapped_column(String(64), nullable=True)


class AutoImprovementSessionRecord(Base):
    """Multi-round automatic improvement session started by a senior handler."""

    __tablename__ = "auto_improvement_sessions"

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    status: Mapped[str] = mapped_column(String(32), default="running", index=True)
    target_rounds: Mapped[int] = mapped_column(Integer, default=3)
    completed_rounds: Mapped[int] = mapped_column(Integer, default=0)
    allow_auto_recipe: Mapped[bool] = mapped_column(Boolean, default=False)
    started_by: Mapped[str] = mapped_column(String(64))
    started_by_name: Mapped[str] = mapped_column(String(200))
    stop_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    total_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    started_at: Mapped[str] = mapped_column(String(64))
    finished_at: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ImprovementRoundRecord(Base):
    """One self-improvement round (manual HITL or part of an Auto Mode session)."""

    __tablename__ = "improvement_rounds"

    round_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    round_number: Mapped[int] = mapped_column(Integer, index=True)
    thread_id: Mapped[str] = mapped_column(String(128), unique=True)
    mode: Mapped[str] = mapped_column(String(16), default="manual")
    auto_session_id: Mapped[str | None] = mapped_column(
        String(64), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(32), default="running", index=True)
    stage: Mapped[str] = mapped_column(String(64), default="baseline")
    stage_detail: Mapped[str] = mapped_column(Text, default="")
    base_version: Mapped[int] = mapped_column(Integer)
    candidate_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    recipe_version: Mapped[int] = mapped_column(Integer, default=1)
    new_recipe_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_by: Mapped[str] = mapped_column(String(64))
    started_by_name: Mapped[str] = mapped_column(String(200))
    kept: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    verdict_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    held_out_before_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    held_out_after_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    settings_snapshot_json: Mapped[str] = mapped_column(Text)
    improver_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    eval_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    judge_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    total_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[str] = mapped_column(String(64))
    finished_at: Mapped[str | None] = mapped_column(String(64), nullable=True)


class ImprovementProposalRecord(Base):
    """Config or recipe proposal raised by the Improver during one round."""

    __tablename__ = "improvement_proposals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    round_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    tool_call_id: Mapped[str] = mapped_column(String(128), default="")
    proposed_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    proposed_reasoning_effort: Mapped[str | None] = mapped_column(
        String(32), nullable=True
    )
    proposed_text: Mapped[str] = mapped_column(Text)
    base_text: Mapped[str] = mapped_column(Text)
    base_model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    base_reasoning_effort: Mapped[str | None] = mapped_column(String(32), nullable=True)
    reason: Mapped[str] = mapped_column(Text)
    decision_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    decision_by_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    resulting_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[str] = mapped_column(String(64))
    decided_at: Mapped[str | None] = mapped_column(String(64), nullable=True)
