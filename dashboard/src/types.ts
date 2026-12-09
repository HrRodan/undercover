export type ClaimStatus =
  | "waiting"
  | "in_progress"
  | "waiting_for_sign_off"
  | "waiting_for_handler"
  | "decided"
  | "left_for_handler";

export type ClaimTier = "standard" | "hard" | "even_harder";

export type ClaimDecision = "approve" | "decline" | "refer";

export type PaymentStatus = "unpaid" | "pending_sign_off" | "paid";

export type InboxKind = "approval" | "question";

export type InboxStatus = "pending" | "resolved";

export type InboxAction =
  "approve" | "send_back" | "reject_decline" | "answer_question";

export interface ClaimItem {
  description: string;
  category: string;
  amount: number;
}

export interface ClaimDocument {
  name: string;
  type: string;
  content: string;
}

export interface ClaimStep {
  step_number: number;
  message: string;
  created_at: string;
}

export interface PaymentDetail {
  claim_id: string;
  amount: number;
  approved_by: string | null;
  approved_by_name: string | null;
  handler_note: string | null;
  paid_at: string;
}

export interface ClaimNote {
  id: number;
  claim_id: string;
  handler_id: string;
  handler_name: string;
  action: string;
  note: string;
  created_at: string;
}

export interface HandlerInboxItem {
  id: number;
  claim_id: string;
  kind: InboxKind;
  status: InboxStatus;
  prompt_title: string;
  prompt_body: string;
  proposed_payout: number | null;
  policy_section: string | null;
  resolution_action: string | null;
  handler_id: string | null;
  handler_name: string | null;
  handler_note: string | null;
  created_at: string;
  resolved_at: string | null;
}

export type EvalDatasetName = "eval" | "held_out" | "harder" | "even_harder";

export interface ClaimTrackingSummary {
  last_run_id: string | null;
  model_name: string | null;
  reasoning_effort: string | null;
  model_calls_count: number;
  tool_calls_count: number;
  input_tokens: number;
  output_tokens: number;
  reasoning_tokens: number;
  cached_tokens: number;
  total_tokens: number;
  total_cost_usd: number;
  avg_call_cost_usd: number;
  max_call_cost_usd: number;
  work_duration_seconds: number;
  avg_call_duration_seconds: number;
  max_call_duration_seconds: number;
  started_at: string | null;
  finished_at: string | null;
}

export interface ClaimModelCallDetail {
  id: number;
  claim_id: string;
  run_id: string | null;
  attempt_number: number;
  node_name: string;
  phase: string;
  model_name: string;
  reasoning_effort: string;
  input_tokens: number;
  output_tokens: number;
  reasoning_tokens: number;
  cached_tokens: number;
  total_tokens: number;
  cost_usd: number;
  duration_seconds: number;
  created_at: string;
}

export interface TierMetricsBreakdown {
  tier: string;
  claim_count: number;
  tracked_claims: number;
  total_cost_usd: number;
  avg_cost_usd: number;
  max_cost_usd: number;
  total_tokens: number;
  avg_tokens: number;
  total_work_seconds: number;
  avg_work_seconds: number;
  max_work_seconds: number;
}

export interface AggregateMetricsSummary {
  total_claims: number;
  tracked_claims: number;
  total_model_calls: number;
  avg_model_calls: number;
  max_model_calls: number;
  total_tool_calls: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_reasoning_tokens: number;
  total_cached_tokens: number;
  total_tokens: number;
  avg_tokens_per_claim: number;
  max_tokens_per_claim: number;
  total_cost_usd: number;
  avg_cost_usd: number;
  min_cost_usd: number;
  max_cost_usd: number;
  total_work_seconds: number;
  avg_work_seconds: number;
  min_work_seconds: number;
  max_work_seconds: number;
  by_tier: TierMetricsBreakdown[];
}

export interface ClaimSummary {
  claim_id: string;
  tier: ClaimTier;
  thread_id: string;
  policy_id: string;
  customer_id: string;
  claim_type: string;
  submitted_on: string;
  incident_date: string;
  incident_location: string;
  summary: string;
  amount_claimed: number;
  status: ClaimStatus;
  decision: ClaimDecision | null;
  payout: number | null;
  policy_section: string | null;
  reason: string | null;
  payment_status: PaymentStatus;
  amount_paid: number;
  signed_off_by: string | null;
  signed_off_at: string | null;
  handler_note: string | null;
  attempts: number;
  sections_read: string[];
  updated_at: string | null;
  is_eval_copy: boolean;
  eval_run_id: string | null;
  tracking: ClaimTrackingSummary;
}

export interface ClaimDetail extends ClaimSummary {
  story: string;
  items: ClaimItem[];
  documents: ClaimDocument[];
  steps: ClaimStep[];
  notes: ClaimNote[];
  pending_inbox_item: HandlerInboxItem | null;
  payment: PaymentDetail | null;
  model_calls: ClaimModelCallDetail[];
}

export interface PlanDetails {
  plan: string;
  name: string;
  trip_cancellation_max: number;
  trip_delay_waiting_hours: number;
  trip_delay_max: number;
  baggage_delay_waiting_hours: number;
  baggage_delay_max: number;
  baggage_max: number;
  per_item_limit: number;
  passport_max: number;
  emergency_medical_max: number;
  deductible: number;
  deductible_applies_to: string[];
}

export interface AddOnDetails {
  add_on: string;
  name: string;
  effect: string;
  electronics_per_item_limit: number | null;
}

export interface TripDetails {
  destination: string;
  departs_on: string;
  returns_on: string;
  trip_cost: number;
}

export interface PolicyDetail {
  policy_id: string;
  customer_id: string;
  plan: string;
  add_ons: string[];
  purchased_on: string;
  sold_through: string;
  trip: TripDetails;
  travelers: string[];
  status: string;
  plan_details: PlanDetails;
  add_on_details: AddOnDetails[];
}

export interface AddressDetails {
  street: string;
  city: string;
  state: string;
  zip: string;
}

export interface PreviousClaim {
  claim_id: string;
  filed_on: string;
  incident_date: string;
  claim_type: string;
  summary: string;
  outcome: string;
  amount_paid: number;
}

export interface CustomerDetail {
  customer_id: string;
  name: string;
  email: string;
  phone: string;
  date_of_birth: string;
  address: AddressDetails;
  customer_since: string;
  previous_claims: PreviousClaim[];
}

export interface HandlerDetail {
  handler_id: string;
  name: string;
  role: string;
  email: string;
  can_approve_over_limit: boolean;
}

export interface PolicyWordingResponse {
  version: string;
  content: string;
}

export interface ClaimsManualResponse {
  version: string;
  content: string;
}

export interface InstructionsResponse {
  instructions: string;
  claim_instructions: string;
}

export interface AgentStatusResponse {
  status: string;
  active_workers: number;
  queued_claims: number;
  max_concurrency: number;
  active_claims: string[];
  active_run_id?: string | null;
  active_run_kind?: string | null;
}

export interface StartRunAcceptedResponse {
  status: string;
  run_id: string;
  kind: string;
  concurrency: number;
  message: string;
}

export interface PendingSignOffItem {
  claim_id: string;
  payout: number;
  summary: string;
}

export interface DispatchSummary {
  approved_count: number;
  declined_count: number;
  referred_count: number;
  pending_sign_offs: PendingSignOffItem[];
  left_for_handler_claims: string[];
  in_progress_claims: string[];
}

export interface RunClaimDetail {
  claim_id: string;
  source_claim_id: string | null;
  status: string;
  decision: ClaimDecision | null;
  payout: number | null;
  policy_section?: string | null;
  reason: string | null;
  attempts: number;
  model_calls_count: number;
  input_tokens: number;
  output_tokens: number;
  reasoning_tokens: number;
  cached_tokens: number;
  total_tokens: number;
  cost_usd: number;
  work_duration_seconds: number;
  started_at: string | null;
  finished_at: string | null;
  handler_decision: ClaimDecision | null;
  handler_payout: number | null;
  handler_reason: string | null;
  handler_reference?: string | null;
  decision_match: boolean | null;
  is_right: boolean | null;
  mistake_cost: number | null;
  mistake_type: string | null;
  judge_grade?: number | null;
  judge_letter?: string | null;
  judge_same_grounds?: number | null;
  judge_same_section?: number | null;
  judge_cost_usd?: number;
}

export interface AgentRunSummary {
  run_id: string;
  kind: string;
  status: string;
  dataset: string | null;
  tiny_only: boolean;
  concurrency: number;
  config_version: number;
  improvement_round_id?: string | null;
  is_round_eval?: boolean;
  model_name: string;
  reasoning_effort: string;
  claim_count: number;
  completed_count: number;
  approved_count: number;
  declined_count: number;
  referred_count: number;
  waiting_sign_off_count: number;
  left_for_handler_count: number;
  in_progress_count: number;
  total_model_calls: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_reasoning_tokens: number;
  total_cached_tokens: number;
  total_tokens: number;
  total_cost_usd: number;
  avg_cost_per_claim_usd: number;
  min_cost_per_claim_usd: number;
  max_cost_per_claim_usd: number;
  wall_duration_seconds: number;
  sum_claim_duration_seconds: number;
  avg_claim_duration_seconds: number;
  min_claim_duration_seconds: number;
  max_claim_duration_seconds: number;
  decision_accuracy: number | null;
  accuracy: number | null;
  cost_of_mistakes: number | null;
  straight_through_rate: number | null;
  cohens_kappa: number | null;
  precision_approve: number | null;
  recall_approve: number | null;
  avg_grade?: number | null;
  graded_count?: number;
  judge_cost_usd?: number;
  started_at: string;
  finished_at: string | null;
}

export interface AgentRunDetail extends AgentRunSummary {
  claims: RunClaimDetail[];
  summary: DispatchSummary;
}

export interface RunAcceptedResponse {
  status: string;
  claim_ids: string[];
  agent_notified: boolean;
}

export interface StopAllResponse {
  status: string;
  stopped_claim_ids: string[];
  agent_notified: boolean;
}

export interface InboxRespondResponse {
  claim: ClaimDetail;
  inbox_item: HandlerInboxItem;
  agent_notified: boolean;
}

export interface ClaimResetResponse {
  claim: ClaimDetail;
  agent_notified: boolean;
}

export interface BulkResetResponse {
  claims: ClaimSummary[];
  agent_notified: boolean;
}

export type {
  AllowedModelDetail,
  AutoImprovementSessionDetail,
  ConfigDiffResponse,
  ConfigRollbackDetail,
  ConfigVersionDetail,
  DiffLine,
  ImprovementProposalDetail,
  ImprovementRoundDetail,
  PlatformSettingsDetail,
  RecipeDiffResponse,
  RecipeVersionDetail,
  RollbackConfigResponse,
  TextDiffDetail,
  ThemePreference,
  UpdateSettingsRequest,
  VersionScoreSummary,
} from "./improveTypes";
