"""Pydantic schemas for UnderCover API requests and responses."""

from typing import Literal

from pydantic import BaseModel, Field

Benefit = Literal[
    "trip_cancellation",
    "trip_interruption",
    "trip_delay",
    "baggage_delay",
    "baggage",
    "passport",
    "emergency_medical",
]
PayoutLineKind = Literal[
    "item",
    "electronics",
    "cash",
    "expense",
    "hotel",
    "meals_without_receipts",
]
InboxKind = Literal["approval", "question"]
InboxStatus = Literal["pending", "resolved"]
InboxAction = Literal["approve", "send_back", "reject_decline", "answer_question"]


class ClaimItem(BaseModel):
    """Single expense item claimed by the customer."""

    description: str
    category: str
    amount: float


class ClaimDocument(BaseModel):
    """Supporting text document attached to a claim."""

    name: str
    type: str
    content: str


class ClaimStep(BaseModel):
    """Single step logged while the agent or handler works on a claim."""

    step_number: int
    message: str
    created_at: str


class PaymentDetail(BaseModel):
    """Persisted single-payout ledger entry for an approved claim."""

    claim_id: str
    amount: float
    approved_by: str | None
    approved_by_name: str | None
    handler_note: str | None
    paid_at: str


class ClaimNoteDetail(BaseModel):
    """Handler note or audit entry recorded on a claim."""

    id: int
    claim_id: str
    handler_id: str
    handler_name: str
    action: str
    note: str
    created_at: str


class HandlerInboxItemDetail(BaseModel):
    """Human-in-the-loop inbox item for an approval or agent question."""

    id: int
    claim_id: str
    kind: InboxKind
    status: InboxStatus
    prompt_title: str
    prompt_body: str
    proposed_payout: float | None
    policy_section: str | None
    resolution_action: str | None
    handler_id: str | None
    handler_name: str | None
    handler_note: str | None
    created_at: str
    resolved_at: str | None


class ClaimTrackingSummary(BaseModel):
    """Per-claim tracking parameters and call-level aggregations persisted in DB."""

    last_run_id: str | None
    model_name: str | None
    reasoning_effort: str | None
    model_calls_count: int
    tool_calls_count: int
    input_tokens: int
    output_tokens: int
    reasoning_tokens: int
    cached_tokens: int
    total_tokens: int
    total_cost_usd: float
    avg_call_cost_usd: float
    max_call_cost_usd: float
    work_duration_seconds: float
    avg_call_duration_seconds: float
    max_call_duration_seconds: float
    started_at: str | None
    finished_at: str | None


class ClaimModelCallDetail(BaseModel):
    """Granular telemetry record for a single LLM call on a claim."""

    id: int
    claim_id: str
    run_id: str | None
    attempt_number: int
    node_name: str
    phase: str
    model_name: str
    reasoning_effort: str
    input_tokens: int
    output_tokens: int
    reasoning_tokens: int
    cached_tokens: int
    total_tokens: int
    cost_usd: float
    duration_seconds: float
    created_at: str


class ClaimWorkSegmentDetail(BaseModel):
    """Active agent work segment on a claim, excluding human sign-off wait."""

    id: int
    claim_id: str
    run_id: str | None
    attempt_number: int
    phase: str
    outcome: str
    started_at: str
    finished_at: str
    duration_seconds: float
    model_calls_count: int
    tool_calls_count: int
    cost_usd: float
    total_tokens: int


class RecordModelCallRequest(BaseModel):
    """Request body for recording one LLM call's token usage, cost, and latency."""

    run_id: str | None
    attempt_number: int
    node_name: str
    phase: str
    model_name: str
    reasoning_effort: str
    input_tokens: int
    output_tokens: int
    reasoning_tokens: int
    cached_tokens: int
    total_tokens: int
    cost_usd: float
    duration_seconds: float


class RecordWorkSegmentRequest(BaseModel):
    """Request body for recording one active agent execution segment on a claim."""

    run_id: str | None
    attempt_number: int
    phase: str
    outcome: str
    started_at: str
    finished_at: str
    duration_seconds: float
    model_calls_count: int
    tool_calls_count: int
    cost_usd: float
    total_tokens: int


class TierMetricsBreakdown(BaseModel):
    """Aggregated tracking metrics for one operational claim difficulty tier."""

    tier: str
    claim_count: int
    tracked_claims: int
    total_cost_usd: float
    avg_cost_usd: float
    max_cost_usd: float
    total_tokens: int
    avg_tokens: float
    total_work_seconds: float
    avg_work_seconds: float
    max_work_seconds: float


class AggregateMetricsSummary(BaseModel):
    """Aggregated tracking metrics across all operational claims in the database."""

    total_claims: int
    tracked_claims: int
    total_model_calls: int
    avg_model_calls: float
    max_model_calls: int
    total_tool_calls: int
    total_input_tokens: int
    total_output_tokens: int
    total_reasoning_tokens: int
    total_cached_tokens: int
    total_tokens: int
    avg_tokens_per_claim: float
    max_tokens_per_claim: int
    total_cost_usd: float
    avg_cost_usd: float
    min_cost_usd: float
    max_cost_usd: float
    total_work_seconds: float
    avg_work_seconds: float
    min_work_seconds: float
    max_work_seconds: float
    by_tier: list[TierMetricsBreakdown]


class ClaimSummary(BaseModel):
    """Summary representation of a claim in the queue."""

    claim_id: str
    tier: str
    thread_id: str
    policy_id: str
    customer_id: str
    claim_type: str
    submitted_on: str
    incident_date: str
    incident_location: str
    summary: str
    amount_claimed: float
    status: str
    decision: str | None
    payout: float | None
    policy_section: str | None
    reason: str | None
    payment_status: str
    amount_paid: float
    signed_off_by: str | None
    signed_off_at: str | None
    handler_note: str | None
    attempts: int
    sections_read: list[str]
    updated_at: str | None
    is_eval_copy: bool
    eval_run_id: str | None
    tracking: ClaimTrackingSummary


class ClaimDetail(ClaimSummary):
    """Full claim record with story, items, documents, steps, notes, and inbox."""

    story: str
    items: list[ClaimItem]
    documents: list[ClaimDocument]
    steps: list[ClaimStep]
    notes: list[ClaimNoteDetail]
    pending_inbox_item: HandlerInboxItemDetail | None
    payment: PaymentDetail | None
    model_calls: list[ClaimModelCallDetail]


class PlanDetails(BaseModel):
    """Benefit limits, waiting periods, and deductible for a policy plan."""

    plan: str
    name: str
    trip_cancellation_max: float
    trip_delay_waiting_hours: int
    trip_delay_max: float
    baggage_delay_waiting_hours: int
    baggage_delay_max: float
    baggage_max: float
    per_item_limit: float
    passport_max: float
    emergency_medical_max: float
    deductible: float
    deductible_applies_to: list[str]


class AddOnDetails(BaseModel):
    """Optional coverage add-on details."""

    add_on: str
    name: str
    effect: str
    electronics_per_item_limit: float | None


class TripDetails(BaseModel):
    """Covered trip destination, dates, and cost."""

    destination: str
    departs_on: str
    returns_on: str
    trip_cost: float


class PolicyDetail(BaseModel):
    """Policy record resolved with its plan and add-on details."""

    policy_id: str
    customer_id: str
    plan: str
    add_ons: list[str]
    purchased_on: str
    sold_through: str
    trip: TripDetails
    travelers: list[str]
    status: str
    plan_details: PlanDetails
    add_on_details: list[AddOnDetails]


class AddressDetails(BaseModel):
    """Customer mailing address."""

    street: str
    city: str
    state: str
    zip: str


class PreviousClaim(BaseModel):
    """Summary of an earlier claim filed by a customer."""

    claim_id: str
    filed_on: str
    incident_date: str
    claim_type: str
    summary: str
    outcome: str
    amount_paid: float


class CustomerDetail(BaseModel):
    """Customer contact details and claim history."""

    customer_id: str
    name: str
    email: str
    phone: str
    date_of_birth: str
    address: AddressDetails
    customer_since: str
    previous_claims: list[PreviousClaim]


class HandlerDetail(BaseModel):
    """Claims handler profile."""

    handler_id: str
    name: str
    role: str
    email: str
    can_approve_over_limit: bool


class PolicyWordingResponse(BaseModel):
    """Contractual policy wording document."""

    version: str
    content: str


class ClaimsManualResponse(BaseModel):
    """Internal claims handling manual document."""

    version: str
    content: str


class DocumentSectionSummary(BaseModel):
    """Heading metadata for a single section of the wording or manual."""

    doc_name: str
    section_id: str
    title: str


class DocumentSectionDetail(DocumentSectionSummary):
    """Full markdown content of a single section of the wording or manual."""

    content: str


class DocumentSearchRequest(BaseModel):
    """Request body for searching across the policy wording and claims manual."""

    query: str


class SectionReadRequest(BaseModel):
    """Request body for recording that a claim read a specific document section."""

    doc_name: str
    section_id: str


class InstructionsResponse(BaseModel):
    """Read-only system prompt for the UnderCover Claim Agent."""

    instructions: str
    claim_instructions: str


class ConfigResponse(BaseModel):
    """Active file, model, database, and concurrency configuration."""

    policy_wording_file: str
    claims_manual_file: str
    claims_file: str
    policies_file: str
    customers_file: str
    plans_file: str
    handlers_file: str
    company_file: str
    default_model: str
    claim_model_name: str
    claim_reasoning_effort: str | None
    max_concurrency: int
    database_backend: str
    agent_service_url: str


class StepRequest(BaseModel):
    """Request body for recording an agent progress step."""

    message: str


class DecisionRequest(BaseModel):
    """Request body for recording a claim decision."""

    decision: Literal["approve", "decline", "refer"]
    payout: float
    policy_section: str
    reason: str


class ClaimDecisionResponse(BaseModel):
    """Updated claim plus whether the payout requires handler approval."""

    claim: ClaimDetail
    needs_sign_off: bool


class PayRequest(BaseModel):
    """Request body for paying an approved claim."""

    amount: float


class SignOffRequest(BaseModel):
    """Request body for handler sign-off on payouts over the approval limit."""

    note: str


class FailClaimRequest(BaseModel):
    """Request body for recording a failed attempt on a claim."""

    error: str


class UpsertInboxItemRequest(BaseModel):
    """Request body for creating or updating a pending handler inbox item."""

    kind: InboxKind
    prompt_title: str
    prompt_body: str
    proposed_payout: float
    policy_section: str


class InboxRespondRequest(BaseModel):
    """Request body for a handler responding to an inbox approval or question."""

    action: InboxAction
    note: str


class InboxRespondResponse(BaseModel):
    """Result of resolving an inbox item and notifying the Agent Service."""

    claim: ClaimDetail
    inbox_item: HandlerInboxItemDetail
    agent_notified: bool


class RunSelectedClaimsRequest(BaseModel):
    """Request body for running a selected group of claim IDs in parallel."""

    claim_ids: list[str]


class RunAllClaimsRequest(BaseModel):
    """Request body for running up to limit waiting claims in parallel."""

    limit: int


class RunAcceptedResponse(BaseModel):
    """Response returned when one or more claims are dispatched to the Agent Service."""

    status: str
    claim_ids: list[str]
    agent_notified: bool


class StopAllResponse(BaseModel):
    """Response returned after stopping all running and queued claim agents."""

    status: str
    stopped_claim_ids: list[str]
    agent_notified: bool


class ResetSelectedClaimsRequest(BaseModel):
    """Request body for resetting a selected group of claims."""

    claim_ids: list[str]


class ClaimResetResponse(BaseModel):
    """Response returned after resetting a single claim."""

    claim: ClaimDetail
    agent_notified: bool


class BulkResetResponse(BaseModel):
    """Response returned after resetting multiple or all claims."""

    claims: list[ClaimSummary]
    agent_notified: bool


class AgentStatusResponse(BaseModel):
    """Live status of the parallel UnderCover Agent Service."""

    status: str
    active_workers: int
    queued_claims: int = 0
    max_concurrency: int
    active_claims: list[str]
    active_run_id: str | None = None
    active_run_kind: str | None = None


class StartDispatchRequest(BaseModel):
    """Request body for starting a swarm dispatch with concurrency and claim cap."""

    concurrency: int = Field(ge=1, le=25)
    max_claims: int = Field(ge=1, le=100)


class StartRunAcceptedResponse(BaseModel):
    """Response returned when the Agent Service accepts a dispatch or evaluation."""

    status: str
    run_id: str
    kind: str
    concurrency: int
    message: str


class CreateRunRequest(BaseModel):
    """Request body for creating a persisted dispatch or evaluation run record."""

    run_id: str
    kind: Literal["dispatch", "evaluation"]
    dataset: str | None
    tiny_only: bool
    concurrency: int
    config_version: int = 1
    model_name: str
    reasoning_effort: str
    claim_ids: list[str]


class RegisterRunClaimsRequest(BaseModel):
    """Request body registering claims worked by a run."""

    claim_ids: list[str]


class FinishRunRequest(BaseModel):
    """Request body finalizing a run with its terminal status."""

    status: Literal["completed", "stopped", "failed"]


class PendingSignOffItem(BaseModel):
    """Approved payout awaiting handler sign-off in a dispatch summary."""

    claim_id: str
    payout: float
    summary: str


class DispatchSummary(BaseModel):
    """Deterministic dispatch summary built strictly from database records."""

    approved_count: int
    declined_count: int
    referred_count: int
    pending_sign_offs: list[PendingSignOffItem]
    left_for_handler_claims: list[str]
    in_progress_claims: list[str]


class RunClaimDetail(BaseModel):
    """Per-claim status, telemetry, and optional eval comparison for one run."""

    claim_id: str
    source_claim_id: str | None
    status: str
    decision: str | None
    payout: float | None
    policy_section: str | None = None
    reason: str | None
    attempts: int
    model_calls_count: int
    input_tokens: int
    output_tokens: int
    reasoning_tokens: int
    cached_tokens: int
    total_tokens: int
    cost_usd: float
    work_duration_seconds: float
    started_at: str | None
    finished_at: str | None
    handler_decision: str | None
    handler_payout: float | None
    handler_reason: str | None
    handler_reference: str | None = None
    decision_match: bool | None
    is_right: bool | None
    mistake_cost: float | None
    mistake_type: str | None
    judge_grade: float | None = None
    judge_letter: str | None = None
    judge_same_grounds: float | None = None
    judge_same_section: float | None = None
    judge_cost_usd: float = 0.0


class AgentRunSummary(BaseModel):
    """Summary of one dispatch or evaluation run with aggregated tracking metrics."""

    run_id: str
    kind: str
    status: str
    dataset: str | None
    tiny_only: bool
    concurrency: int
    config_version: int
    improvement_round_id: str | None
    is_round_eval: bool
    model_name: str
    reasoning_effort: str
    claim_count: int
    completed_count: int
    approved_count: int
    declined_count: int
    referred_count: int
    waiting_sign_off_count: int
    left_for_handler_count: int
    in_progress_count: int
    total_model_calls: int
    total_input_tokens: int
    total_output_tokens: int
    total_reasoning_tokens: int
    total_cached_tokens: int
    total_tokens: int
    total_cost_usd: float
    avg_cost_per_claim_usd: float
    min_cost_per_claim_usd: float
    max_cost_per_claim_usd: float
    wall_duration_seconds: float
    sum_claim_duration_seconds: float
    avg_claim_duration_seconds: float
    min_claim_duration_seconds: float
    max_claim_duration_seconds: float
    decision_accuracy: float | None
    accuracy: float | None
    cost_of_mistakes: float | None
    straight_through_rate: float | None
    cohens_kappa: float | None
    precision_approve: float | None
    recall_approve: float | None
    avg_grade: float | None = None
    graded_count: int = 0
    judge_cost_usd: float = 0.0
    started_at: str
    finished_at: str | None


class AgentRunDetail(AgentRunSummary):
    """Full run record including per-claim statuses and deterministic summary."""

    claims: list[RunClaimDetail]
    summary: DispatchSummary


class StopRunningRunsResponse(BaseModel):
    """Response listing stale running runs marked stopped."""

    stopped_run_ids: list[str]


EvalDatasetName = Literal["eval", "held_out", "harder", "even_harder"]


class StartEvaluationRequest(BaseModel):
    """Request body for starting an evaluation run on a labelled dataset."""

    dataset: EvalDatasetName
    tiny_only: bool
    concurrency: int = Field(ge=1, le=25)


class PrepareEvaluationRequest(BaseModel):
    """Request body for provisioning isolated claim copies for one evaluation run."""

    run_id: str
    dataset: EvalDatasetName
    tiny_only: bool
    concurrency: int = Field(ge=1, le=25)
    config_version: int = 1
    improvement_round_id: str | None = None
    is_round_eval: bool = False
    model_name: str
    reasoning_effort: str


class PrepareEvaluationResponse(BaseModel):
    """Isolated claim copy IDs provisioned for an evaluation run."""

    run_id: str
    dataset: EvalDatasetName
    tiny_only: bool
    claim_ids: list[str]


class ScoreEvaluationRequest(BaseModel):
    """Request body finalizing and scoring an evaluation run."""

    status: Literal["completed", "stopped", "failed"]


class PayoutLine(BaseModel):
    """One covered item or expense included in a payout calculation."""

    description: str = Field(description="What the item or expense is")
    amount: float = Field(
        description=(
            "Total claimed for the line in US dollars before limits. "
            "For multiple separate items, the total for all of them."
        )
    )
    quantity: int = Field(
        default=1,
        ge=1,
        description=(
            "How many separate items the line holds, such as 3 for three shirts. "
            "A pair or a set counts as 1 item."
        ),
    )
    kind: PayoutLineKind = Field(
        description=(
            "item: a belonging, or a pair or set counting as one item. "
            "electronics: only a phone, tablet, laptop, camera or lens, e-reader, "
            "or smartwatch; any other device is an item. "
            "cash: lost or stolen cash. "
            "expense: any other receipted cost (medical bill, meal, taxi, fee, "
            "prepaid trip cost). "
            "hotel: hotel during a trip delay. "
            "meals_without_receipts: unreceipted meals during a trip delay."
        )
    )
    nights: int = Field(default=0, ge=0, description="Number of hotel nights")
    hours: float = Field(
        default=0.0,
        ge=0.0,
        description="Length of delay in hours for meals without receipts",
    )


class PayoutCalculationStep(BaseModel):
    """Single step in the itemized payout calculation."""

    step: str
    amount: float


class PayoutCalculationRequest(BaseModel):
    """Request body for calculating an approved claim payout."""

    policy_id: str
    benefit: Benefit
    lines: list[PayoutLine]
    paid_by_others: float


class PayoutCalculationResponse(BaseModel):
    """Itemized payout calculation, final payout, and sign-off flag."""

    calculation: list[PayoutCalculationStep]
    payout: float
    needs_sign_off: bool


class ClaimPrechecks(BaseModel):
    """Deterministic rule pre-checks computed from claim, policy, and history."""

    policy_purchased_on: str
    days_to_file: int
    within_filing_window: bool
    incident_within_trip_dates: bool
    trip_timing_note: str
    prior_claims_in_12_months: int
    triggers_siu_repeat_rule: bool
    possible_duplicate_claims: list[str]
    item_count: int
    item_descriptions: list[str]


class ClaimContextResponse(BaseModel):
    """Bundled claim, policy, customer history, and deterministic pre-checks."""

    claim: ClaimDetail
    policy: PolicyDetail
    customer: CustomerDetail
    prechecks: ClaimPrechecks


class AllowedModelDetail(BaseModel):
    """Model allowed for the Claim Agent with reasoning efforts and token pricing."""

    model: str
    reasoning_efforts: list[str]
    input_price_per_million: float
    output_price_per_million: float


class PlatformSettingsDetail(BaseModel):
    """Operational approval limit and self-improvement governance settings."""

    payout_approval_limit: float
    objective_accuracy: float
    objective_grade: float
    noise_accuracy: float
    noise_grade: float
    noise_cost_per_claim: float
    noise_seconds_per_claim: float
    tolerance_accuracy: float
    tolerance_grade: float
    tolerance_cost_per_claim: float
    tolerance_seconds_per_claim: float
    round_spending_limit_usd: float
    improver_eval_concurrency: int
    default_auto_rounds: int
    updated_by: str | None
    updated_by_name: str | None
    updated_at: str | None


class UpdateSettingsRequest(BaseModel):
    """Request body for updating editable platform and improvement settings."""

    payout_approval_limit: float = Field(gt=0)
    objective_accuracy: float = Field(ge=0.0, le=1.0)
    objective_grade: float = Field(ge=0.0, le=3.0)
    noise_accuracy: float = Field(ge=0.0, le=1.0)
    noise_grade: float = Field(ge=0.0, le=3.0)
    noise_cost_per_claim: float = Field(ge=0.0, le=10.0)
    noise_seconds_per_claim: float = Field(ge=0.0, le=10.0)
    tolerance_accuracy: float = Field(ge=0.0, le=1.0)
    tolerance_grade: float = Field(ge=0.0, le=3.0)
    tolerance_cost_per_claim: float = Field(ge=0.0, le=10.0)
    tolerance_seconds_per_claim: float = Field(ge=0.0, le=10.0)
    round_spending_limit_usd: float = Field(gt=0.0)
    improver_eval_concurrency: int = Field(ge=1, le=25)
    default_auto_rounds: int = Field(ge=1, le=10)


class DiffLine(BaseModel):
    """Single line inside a structured unified/side-by-side text diff."""

    line_type: Literal["context", "add", "remove"]
    old_line: int | None
    new_line: int | None
    text: str


class TextDiffDetail(BaseModel):
    """Structured line-by-line diff with summary counts and unified diff text."""

    added_lines: int
    removed_lines: int
    lines: list[DiffLine]
    unified_diff: str


class VersionScoreSummary(BaseModel):
    """Aggregated whole-set round evaluation scores for one configuration version."""

    runs_counted: int
    decision_accuracy: float | None
    accuracy: float | None
    grade: float | None
    cost_of_mistakes: float | None
    straight_through_rate: float | None
    cost_per_claim: float | None
    seconds_per_claim: float | None


class ConfigVersionDetail(BaseModel):
    """Versioned Claim Agent configuration with lineage, provenance, and scores."""

    version: int
    parent_version: int | None
    instructions: str
    model: str
    reasoning_effort: str
    reason: str
    source: str
    status: str
    is_current: bool
    proposed_by: str
    approved_by: str | None
    approved_by_name: str | None
    round_id: str | None
    diff_added_lines: int
    diff_removed_lines: int
    created_at: str
    approved_at: str | None
    held_out_scores: VersionScoreSummary | None
    eval_scores: VersionScoreSummary | None


class ConfigDiffResponse(BaseModel):
    """Comparison between two Claim Agent configuration versions."""

    from_version: int
    to_version: int
    from_model: str
    to_model: str
    from_reasoning_effort: str
    to_reasoning_effort: str
    model_changed: bool
    reasoning_effort_changed: bool
    diff: TextDiffDetail


class ConfigRollbackDetail(BaseModel):
    """Audit record for a manual configuration version rollback."""

    id: int
    from_version: int
    to_version: int
    reason: str
    handler_id: str
    handler_name: str
    created_at: str


class RollbackConfigRequest(BaseModel):
    """Request body for rolling back the active Claim Agent configuration."""

    reason: str


class RollbackConfigResponse(BaseModel):
    """Result of rolling back to an earlier Claim Agent configuration version."""

    active_version: ConfigVersionDetail
    rollback: ConfigRollbackDetail


class AgentRuntimeConfig(BaseModel):
    """Score-free configuration fetched by the Claim Agent (zero eval leakage)."""

    version: int
    instructions: str
    model: str
    reasoning_effort: str


class RecipeVersionDetail(BaseModel):
    """Versioned recipe followed by the Improver Agent."""

    version: int
    parent_version: int | None
    content: str
    reason: str
    is_current: bool
    proposed_by: str
    approved_by: str | None
    approved_by_name: str | None
    round_id: str | None
    diff_added_lines: int
    diff_removed_lines: int
    created_at: str
    approved_at: str | None


class RecipeDiffResponse(BaseModel):
    """Comparison between two Improver recipe versions."""

    from_version: int
    to_version: int
    diff: TextDiffDetail


class AutoImprovementSessionDetail(BaseModel):
    """Persisted multi-round Auto Mode session state."""

    session_id: str
    status: str
    target_rounds: int
    completed_rounds: int
    allow_auto_recipe: bool
    started_by: str
    started_by_name: str
    stop_reason: str | None
    total_cost_usd: float
    started_at: str
    finished_at: str | None


class ImprovementProposalDetail(BaseModel):
    """Config or recipe proposal with structured diff and decision audit trail."""

    id: int
    round_id: str
    kind: Literal["config", "recipe"]
    status: str
    tool_call_id: str
    proposed_model: str | None
    proposed_reasoning_effort: str | None
    proposed_text: str
    base_model: str | None
    base_reasoning_effort: str | None
    reason: str
    decision_by: str | None
    decision_by_name: str | None
    decision_note: str | None
    resulting_version: int | None
    diff: TextDiffDetail
    created_at: str
    decided_at: str | None


class ImprovementRoundDetail(BaseModel):
    """Complete record of one self-improvement round."""

    round_id: str
    round_number: int
    thread_id: str
    mode: str
    auto_session_id: str | None
    status: str
    stage: str
    stage_detail: str
    base_version: int
    candidate_version: int | None
    recipe_version: int
    new_recipe_version: int | None
    started_by: str
    started_by_name: str
    kept: bool | None
    verdict_reason: str | None
    held_out_before: VersionScoreSummary | None
    held_out_after: VersionScoreSummary | None
    settings_snapshot: PlatformSettingsDetail
    improver_cost_usd: float
    eval_cost_usd: float
    judge_cost_usd: float
    total_cost_usd: float
    error_message: str | None
    pending_proposal: ImprovementProposalDetail | None
    proposals: list[ImprovementProposalDetail]
    started_at: str
    finished_at: str | None


class StartAutoImprovementRequest(BaseModel):
    """Request body for starting an Auto Mode multi-round improvement session."""

    target_rounds: int = Field(ge=1, le=10)
    allow_auto_recipe: bool


class RejectProposalRequest(BaseModel):
    """Request body for rejecting an improver proposal with handler feedback."""

    reason: str


class CreateRoundInternalRequest(BaseModel):
    """Internal request for Agent Service to register a new improvement round."""

    round_id: str
    thread_id: str
    mode: Literal["manual", "auto"]
    auto_session_id: str | None
    started_by: str
    started_by_name: str


class CreateAutoSessionInternalRequest(BaseModel):
    """Internal request for Agent Service to register a new Auto Mode session."""

    session_id: str
    target_rounds: int = Field(ge=1, le=10)
    allow_auto_recipe: bool
    started_by: str
    started_by_name: str


class UpdateAutoSessionInternalRequest(BaseModel):
    """Internal request to update an Auto Mode session's status and counters."""

    status: Literal["running", "completed", "stopped", "failed"]
    completed_rounds: int
    stop_reason: str | None


class PendingProposalInput(BaseModel):
    """Pending proposal payload posted when the Improver hits an HITL interrupt."""

    kind: Literal["config", "recipe"]
    tool_call_id: str
    proposed_model: str | None
    proposed_reasoning_effort: str | None
    proposed_text: str
    reason: str


class UpdateRoundStateRequest(BaseModel):
    """Internal request to update round stage, status, cost, or pending proposal."""

    status: Literal["running", "waiting_approval", "completed", "stopped", "failed"]
    stage: str
    stage_detail: str
    add_improver_cost_usd: float
    error_message: str | None
    pending_proposal: PendingProposalInput | None


class DecideProposalRequest(BaseModel):
    """Internal request recording approval or rejection right before resuming."""

    decision: Literal["approve", "reject"]
    handler_id: str
    handler_name: str
    note: str


class EvalBudgetCheckRequest(BaseModel):
    """Internal request checking whether an evaluation fits within round budget."""

    model_name: str
    claim_count: int = Field(ge=0)


class EvalBudgetCheckResponse(BaseModel):
    """Budget check result for pre-evaluation refusal and mid-evaluation cutoffs."""

    allowed: bool
    stopped: bool
    estimated_cost_usd: float
    spent_usd: float
    remaining_usd: float
    limit_usd: float
    message: str


class VerdictResponse(BaseModel):
    """Deterministic keep-or-roll-back verdict computed from held-out scores."""

    round_id: str
    candidate_version: int
    active_version: int
    kept: bool
    why: str
    held_out_before: VersionScoreSummary | None
    held_out_after: VersionScoreSummary | None
    eval_after: VersionScoreSummary | None


class EvalDiagnosticClaim(BaseModel):
    """Eval-set claim diagnostics exposed to the Improver (never held-out)."""

    source_claim_id: str
    claim_type: str
    amount_claimed: float
    summary: str
    story: str
    agent_decision: str | None
    agent_payout: float | None
    agent_policy_section: str | None
    agent_reason: str | None
    handler_decision: str | None
    handler_payout: float | None
    handler_reference: str | None
    handler_reason: str | None
    mistake_type: str | None
    mistake_cost: float | None
    judge_grade: float | None
    judge_letter: str | None
    judge_same_grounds: float | None
    judge_same_section: float | None
    model_calls_count: int
    cost_usd: float
    work_duration_seconds: float


class EvalSetDiagnostics(BaseModel):
    """Failure patterns, wrong claims, and weakest right claims on eval set."""

    run_id: str
    claim_count: int
    accuracy: float | None
    decision_accuracy: float | None
    avg_grade: float | None
    cost_of_mistakes: float | None
    failure_patterns: dict[str, int]
    decision_confusion: dict[str, int]
    wrong_claims: list[EvalDiagnosticClaim]
    weakest_right_claims: list[EvalDiagnosticClaim]


class ClaimDeltaSummary(BaseModel):
    """Per-claim eval-set outcome change between two configuration versions."""

    source_claim_id: str
    claim_type: str
    before_decision: str | None
    after_decision: str | None
    handler_decision: str | None
    before_is_right: bool | None
    after_is_right: bool | None
    before_mistake: str | None
    after_mistake: str | None
    before_grade: float | None
    after_grade: float | None


class EvalClaimDeltas(BaseModel):
    """Eval-set claim transitions between two versions (never held-out)."""

    compared_from_version: int
    compared_to_version: int
    fixed_claims: list[ClaimDeltaSummary]
    regressed_claims: list[ClaimDeltaSummary]
    grade_improved_claims: list[ClaimDeltaSummary]
    grade_worsened_claims: list[ClaimDeltaSummary]


class TestedVersionSummary(BaseModel):
    """History entry for any previously tested configuration version."""

    version: int
    parent_version: int | None
    status: str
    is_current: bool
    model: str
    reasoning_effort: str
    reason: str
    diff_added_lines: int
    diff_removed_lines: int
    diff_from_parent: str
    eval_scores: VersionScoreSummary | None
    held_out_scores: VersionScoreSummary | None
    manual_eval_runs_count: int
    eval_claim_deltas_vs_parent: EvalClaimDeltas | None


class ScoreboardEvalSummary(BaseModel):
    """Aggregate metrics for any completed Scoreboard or round evaluation run."""

    run_id: str
    config_version: int | None
    dataset: str
    is_round_eval: bool
    tiny_only: bool
    claim_count: int
    model_name: str
    reasoning_effort: str
    accuracy: float | None
    decision_accuracy: float | None
    avg_grade: float | None
    cost_of_mistakes: float | None
    straight_through_rate: float | None
    avg_cost_per_claim_usd: float
    avg_claim_duration_seconds: float
    started_at: str


class EarlierRoundSummary(BaseModel):
    """Rich summary of an earlier improvement round for Optimizer context."""

    round_id: str
    round_number: int
    mode: str
    recipe_version: int
    base_version: int
    candidate_version: int | None
    model: str | None
    reasoning_effort: str | None
    reason: str | None
    candidate_diff: str
    kept: bool | None
    verdict_reason: str | None
    eval_before: VersionScoreSummary | None
    eval_after: VersionScoreSummary | None
    held_out_before: VersionScoreSummary | None
    held_out_after: VersionScoreSummary | None
    eval_claim_deltas: EvalClaimDeltas | None
    rejected_proposals: list[dict[str, str]]


class AllowedModelWithEstimate(BaseModel):
    """Allowed model metadata paired with an estimated 3-run (75-claim) eval cost."""

    model: str
    reasoning_efforts: list[str]
    input_price_per_million: float
    output_price_per_million: float
    estimated_three_run_cost_usd: float


class OptimizerContextResponse(BaseModel):
    """Comprehensive diagnostic bundle returned to the Improver's read_results tool."""

    round_id: str
    round_number: int
    current_version: AgentRuntimeConfig
    current_recipe_version: int
    scores: dict[str, VersionScoreSummary | None]
    evaluation_set: EvalSetDiagnostics | None
    earlier_rounds: list[EarlierRoundSummary]
    tested_versions: list[TestedVersionSummary]
    recent_scoreboard_evals: list[ScoreboardEvalSummary]
    manual_rollbacks: list[ConfigRollbackDetail]
    objectives_on_held_out: dict[str, float]
    noise: dict[str, float]
    tolerance: dict[str, float]
    rule: str
    budget_limit_usd: float
    spent_usd: float
    budget_left_usd: float
    models_allowed: list[AllowedModelWithEstimate]


class StopStaleRoundsResponse(BaseModel):
    """Response listing stale running rounds and auto sessions marked stopped."""

    stopped_round_ids: list[str]
    stopped_session_ids: list[str]
