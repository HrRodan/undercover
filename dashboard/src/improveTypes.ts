export type ThemePreference = "light" | "dark" | "system";

export interface AllowedModelDetail {
  model: string;
  reasoning_efforts: string[];
  input_price_per_million: number;
  output_price_per_million: number;
}

export interface PlatformSettingsDetail {
  payout_approval_limit: number;
  objective_accuracy: number;
  objective_grade: number;
  noise_accuracy: number;
  noise_grade: number;
  noise_cost_per_claim: number;
  noise_seconds_per_claim: number;
  tolerance_accuracy: number;
  tolerance_grade: number;
  tolerance_cost_per_claim: number;
  tolerance_seconds_per_claim: number;
  round_spending_limit_usd: number;
  improver_eval_concurrency: number;
  default_auto_rounds: number;
  updated_by: string | null;
  updated_by_name: string | null;
  updated_at: string | null;
}

export interface UpdateSettingsRequest {
  payout_approval_limit: number;
  objective_accuracy: number;
  objective_grade: number;
  noise_accuracy: number;
  noise_grade: number;
  noise_cost_per_claim: number;
  noise_seconds_per_claim: number;
  tolerance_accuracy: number;
  tolerance_grade: number;
  tolerance_cost_per_claim: number;
  tolerance_seconds_per_claim: number;
  round_spending_limit_usd: number;
  improver_eval_concurrency: number;
  default_auto_rounds: number;
}

export interface DiffLine {
  line_type: "context" | "add" | "remove";
  old_line: number | null;
  new_line: number | null;
  text: string;
}

export interface TextDiffDetail {
  added_lines: number;
  removed_lines: number;
  lines: DiffLine[];
  unified_diff: string;
}

export interface VersionScoreSummary {
  runs_counted: number;
  decision_accuracy: number | null;
  accuracy: number | null;
  grade: number | null;
  cost_of_mistakes: number | null;
  straight_through_rate: number | null;
  cost_per_claim: number | null;
  seconds_per_claim: number | null;
}

export interface ConfigVersionDetail {
  version: number;
  parent_version: number | null;
  instructions: string;
  model: string;
  reasoning_effort: string;
  reason: string;
  source: string;
  status: string;
  is_current: boolean;
  proposed_by: string;
  approved_by: string | null;
  approved_by_name: string | null;
  round_id: string | null;
  diff_added_lines: number;
  diff_removed_lines: number;
  created_at: string;
  approved_at: string | null;
  held_out_scores: VersionScoreSummary | null;
  eval_scores: VersionScoreSummary | null;
}

export interface ConfigDiffResponse {
  from_version: number;
  to_version: number;
  from_model: string;
  to_model: string;
  from_reasoning_effort: string;
  to_reasoning_effort: string;
  model_changed: boolean;
  reasoning_effort_changed: boolean;
  diff: TextDiffDetail;
}

export interface ConfigRollbackDetail {
  id: number;
  from_version: number;
  to_version: number;
  reason: string;
  handler_id: string;
  handler_name: string;
  created_at: string;
}

export interface RollbackConfigResponse {
  active_version: ConfigVersionDetail;
  rollback: ConfigRollbackDetail;
}

export interface RecipeVersionDetail {
  version: number;
  parent_version: number | null;
  content: string;
  reason: string;
  is_current: boolean;
  proposed_by: string;
  approved_by: string | null;
  approved_by_name: string | null;
  round_id: string | null;
  diff_added_lines: number;
  diff_removed_lines: number;
  created_at: string;
  approved_at: string | null;
}

export interface RecipeDiffResponse {
  from_version: number;
  to_version: number;
  diff: TextDiffDetail;
}

export interface AutoImprovementSessionDetail {
  session_id: string;
  status: string;
  target_rounds: number;
  completed_rounds: number;
  allow_auto_recipe: boolean;
  started_by: string;
  started_by_name: string;
  stop_reason: string | null;
  total_cost_usd: number;
  started_at: string;
  finished_at: string | null;
}

export interface ImprovementProposalDetail {
  id: number;
  round_id: string;
  kind: "config" | "recipe";
  status: string;
  tool_call_id: string;
  proposed_model: string | null;
  proposed_reasoning_effort: string | null;
  proposed_text: string;
  base_model: string | null;
  base_reasoning_effort: string | null;
  reason: string;
  decision_by: string | null;
  decision_by_name: string | null;
  decision_note: string | null;
  resulting_version: number | null;
  diff: TextDiffDetail;
  created_at: string;
  decided_at: string | null;
}

export interface ImprovementRoundDetail {
  round_id: string;
  round_number: number;
  thread_id: string;
  mode: string;
  auto_session_id: string | null;
  status: string;
  stage: string;
  stage_detail: string;
  base_version: number;
  candidate_version: number | null;
  recipe_version: number;
  new_recipe_version: number | null;
  started_by: string;
  started_by_name: string;
  kept: boolean | null;
  verdict_reason: string | null;
  held_out_before: VersionScoreSummary | null;
  held_out_after: VersionScoreSummary | null;
  settings_snapshot: PlatformSettingsDetail;
  improver_cost_usd: number;
  eval_cost_usd: number;
  judge_cost_usd: number;
  total_cost_usd: number;
  error_message: string | null;
  pending_proposal: ImprovementProposalDetail | null;
  proposals: ImprovementProposalDetail[];
  started_at: string;
  finished_at: string | null;
}
