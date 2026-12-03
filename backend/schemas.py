"""Pydantic schemas for UnderCover API requests and responses."""

from typing import Literal

from pydantic import BaseModel, Field

TodoStatus = Literal["to_do", "in_progress", "done", "left_for_handler"]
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
    """Single step logged while the agent works on a claim."""

    step_number: int
    message: str
    created_at: str


class ClaimSummary(BaseModel):
    """Summary representation of a claim in the queue."""

    claim_id: str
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
    attempts: int
    sections_read: list[str]


class ClaimDetail(ClaimSummary):
    """Full claim record with customer story, items, documents, and agent steps."""

    story: str
    items: list[ClaimItem]
    documents: list[ClaimDocument]
    steps: list[ClaimStep]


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
    """Read-only system prompts for the UnderCover queue and claim agents."""

    instructions: str
    queue_instructions: str
    claim_instructions: str


class ConfigResponse(BaseModel):
    """Active file and model configuration for the platform."""

    policy_wording_file: str
    claims_manual_file: str
    claims_file: str
    policies_file: str
    customers_file: str
    plans_file: str
    handlers_file: str
    company_file: str
    default_model: str
    queue_model_name: str
    claim_model_name: str
    queue_reasoning_effort: str | None
    claim_reasoning_effort: str | None


class StepRequest(BaseModel):
    """Request body for recording an agent progress step."""

    message: str


class DecisionRequest(BaseModel):
    """Request body for recording a claim decision."""

    decision: Literal["approve", "decline", "refer"]
    payout: float
    policy_section: str
    reason: str


class PayRequest(BaseModel):
    """Request body for paying an approved claim."""

    amount: float


class SignOffRequest(BaseModel):
    """Request body for handler sign-off on payouts over $1,000."""

    handler_id: str


class FailClaimRequest(BaseModel):
    """Request body for recording a failed attempt on a claim."""

    error: str


class TodoItemSchema(BaseModel):
    """Single item in the queue agent's to-do list."""

    claim_id: str
    description: str
    status: TodoStatus
    result_summary: str


class SingleTodoUpdateRequest(BaseModel):
    """Request body for updating a single claim's to-do item."""

    description: str
    status: TodoStatus
    result_summary: str


class TodoListUpdateRequest(BaseModel):
    """Request body for replacing or updating the queue agent's to-do list."""

    todos: list[TodoItemSchema]


class QueueRunRequest(BaseModel):
    """Request body for starting a queue run with a claim cap."""

    cap: int


class QueueRunStateUpdateRequest(BaseModel):
    """Request body for updating the persisted queue run status and summary."""

    status: str
    cap: int
    summary: str
    target_claims: list[str]


class QueueRunStatusResponse(BaseModel):
    """Current status, cap, to-do list, and summary of the queue run."""

    status: str
    cap: int
    summary: str
    target_claims: list[str]
    todos: list[TodoItemSchema]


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
