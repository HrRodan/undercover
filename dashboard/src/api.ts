import { getAccessToken } from "./supabase";
import type {
  AgentRunDetail,
  AgentRunSummary,
  AgentStatusResponse,
  AggregateMetricsSummary,
  AllowedModelDetail,
  AutoImprovementSessionDetail,
  BulkResetResponse,
  ClaimDetail,
  ClaimResetResponse,
  ClaimsManualResponse,
  ClaimSummary,
  ConfigDiffResponse,
  ConfigRollbackDetail,
  ConfigVersionDetail,
  CustomerDetail,
  EvalDatasetName,
  HandlerDetail,
  HandlerInboxItem,
  ImprovementRoundDetail,
  InboxAction,
  InboxRespondResponse,
  InstructionsResponse,
  PaymentDetail,
  PlatformSettingsDetail,
  PolicyDetail,
  PolicyWordingResponse,
  RecipeDiffResponse,
  RecipeVersionDetail,
  RollbackConfigResponse,
  RunAcceptedResponse,
  StartRunAcceptedResponse,
  StopAllResponse,
  UpdateSettingsRequest,
} from "./types";

const USD_FORMATTER = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});

const INT_FORMATTER = new Intl.NumberFormat("en-US");

export function formatUsd(amount: number): string {
  return USD_FORMATTER.format(amount);
}

export function formatCostUsd(amount: number): string {
  if (amount <= 0) return "$0.0000";
  return `$${amount.toFixed(4)}`;
}

export function formatDuration(seconds: number): string {
  if (seconds <= 0) return "0.0s";
  if (seconds < 60) return `${seconds.toFixed(1)}s`;
  const mins = Math.floor(seconds / 60);
  const rem = seconds - mins * 60;
  return `${String(mins)}m ${rem.toFixed(1)}s`;
}

export function formatPercent(ratio: number | null): string {
  if (ratio === null) return "—";
  return `${(ratio * 100).toFixed(1)}%`;
}

export function formatInt(value: number): string {
  return INT_FORMATTER.format(Math.round(value));
}

export function formatClaimType(claimType: string): string {
  return claimType
    .split("_")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}

export function formatTimestamp(iso: string | null): string {
  if (!iso) return "—";
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const token = getAccessToken();
  const headers = new Headers(init?.headers);
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const response = await fetch(url, { ...init, headers });
  if (!response.ok) {
    let detail = `HTTP ${String(response.status)} for ${url}`;
    try {
      const parsed = (await response.json()) as { detail?: unknown };
      if (typeof parsed.detail === "string" && parsed.detail.trim()) {
        detail = parsed.detail;
      }
    } catch {
      // Keep default HTTP status message when response body is not JSON.
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export async function fetchClaims(): Promise<ClaimSummary[]> {
  return requestJson<ClaimSummary[]>("/api/claims");
}

export async function fetchClaimDetail(claimId: string): Promise<ClaimDetail> {
  return requestJson<ClaimDetail>(`/api/claims/${claimId}`);
}

export async function fetchPolicyDetail(
  policyId: string,
): Promise<PolicyDetail> {
  return requestJson<PolicyDetail>(`/api/policies/${policyId}`);
}

export async function fetchCustomerDetail(
  customerId: string,
): Promise<CustomerDetail> {
  return requestJson<CustomerDetail>(`/api/customers/${customerId}`);
}

export async function fetchCurrentHandler(): Promise<HandlerDetail> {
  return requestJson<HandlerDetail>("/api/auth/me");
}

export async function fetchHandlers(): Promise<HandlerDetail[]> {
  return requestJson<HandlerDetail[]>("/api/handlers");
}

export async function fetchPayments(): Promise<PaymentDetail[]> {
  return requestJson<PaymentDetail[]>("/api/payments");
}

export async function fetchInboxItems(): Promise<HandlerInboxItem[]> {
  return requestJson<HandlerInboxItem[]>("/api/inbox");
}

export async function fetchAgentStatus(): Promise<AgentStatusResponse> {
  return requestJson<AgentStatusResponse>("/api/agent/status");
}

export async function fetchInstructions(): Promise<InstructionsResponse> {
  return requestJson<InstructionsResponse>("/api/instructions");
}

export async function fetchPolicyWording(): Promise<PolicyWordingResponse> {
  return requestJson<PolicyWordingResponse>("/api/policy-wording");
}

export async function fetchClaimsManual(): Promise<ClaimsManualResponse> {
  return requestJson<ClaimsManualResponse>("/api/claims-manual");
}

export async function triggerClaimAgent(
  claimId: string,
): Promise<RunAcceptedResponse> {
  return requestJson<RunAcceptedResponse>(`/api/claims/${claimId}/run`, {
    method: "POST",
  });
}

export async function triggerSelectedClaims(
  claimIds: string[],
): Promise<RunAcceptedResponse> {
  return requestJson<RunAcceptedResponse>("/api/claims/run-selected", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ claim_ids: claimIds }),
  });
}

export async function stopAllClaims(): Promise<StopAllResponse> {
  return requestJson<StopAllResponse>("/api/claims/stop-all", {
    method: "POST",
  });
}

export async function resetSingleClaim(
  claimId: string,
): Promise<ClaimResetResponse> {
  return requestJson<ClaimResetResponse>(`/api/claims/${claimId}/reset`, {
    method: "POST",
  });
}

export async function resetSelectedClaims(
  claimIds: string[],
): Promise<BulkResetResponse> {
  return requestJson<BulkResetResponse>("/api/claims/reset-selected", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ claim_ids: claimIds }),
  });
}

export async function resetAllClaims(): Promise<BulkResetResponse> {
  return requestJson<BulkResetResponse>("/api/claims/reset", {
    method: "POST",
  });
}

export async function respondToInboxItem(
  itemId: number,
  action: InboxAction,
  note: string,
): Promise<InboxRespondResponse> {
  return requestJson<InboxRespondResponse>(
    `/api/inbox/${String(itemId)}/respond`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action,
        note,
      }),
    },
  );
}

export async function fetchMetricsSummary(): Promise<AggregateMetricsSummary> {
  return requestJson<AggregateMetricsSummary>("/api/metrics/summary");
}

export async function fetchRuns(): Promise<AgentRunSummary[]> {
  return requestJson<AgentRunSummary[]>("/api/runs");
}

export async function fetchRunDetail(runId: string): Promise<AgentRunDetail> {
  return requestJson<AgentRunDetail>(`/api/runs/${runId}`);
}

export async function startDispatch(
  concurrency: number,
  maxClaims: number,
): Promise<StartRunAcceptedResponse> {
  return requestJson<StartRunAcceptedResponse>("/api/dispatches/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ concurrency, max_claims: maxClaims }),
  });
}

export async function fetchEvaluations(): Promise<AgentRunSummary[]> {
  return requestJson<AgentRunSummary[]>("/api/evaluations");
}

export async function fetchEvaluationDetail(
  runId: string,
): Promise<AgentRunDetail> {
  return requestJson<AgentRunDetail>(`/api/evaluations/${runId}`);
}

export async function startEvaluation(
  dataset: EvalDatasetName,
  tinyOnly: boolean,
  concurrency: number,
): Promise<StartRunAcceptedResponse> {
  return requestJson<StartRunAcceptedResponse>("/api/evaluations/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      dataset,
      tiny_only: tinyOnly,
      concurrency,
    }),
  });
}

export async function fetchConfigVersions(): Promise<ConfigVersionDetail[]> {
  return requestJson<ConfigVersionDetail[]>("/api/config-versions");
}

export async function fetchConfigRollbacks(): Promise<ConfigRollbackDetail[]> {
  return requestJson<ConfigRollbackDetail[]>("/api/config-versions/rollbacks");
}

export async function fetchConfigDiff(
  fromVersion: number,
  toVersion: number,
): Promise<ConfigDiffResponse> {
  return requestJson<ConfigDiffResponse>(
    `/api/config-versions/diff/${String(fromVersion)}/${String(toVersion)}`,
  );
}

export async function rollbackConfigVersion(
  version: number,
  reason: string,
): Promise<RollbackConfigResponse> {
  return requestJson<RollbackConfigResponse>(
    `/api/config-versions/${String(version)}/rollback`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason }),
    },
  );
}

export async function fetchRecipeVersions(): Promise<RecipeVersionDetail[]> {
  return requestJson<RecipeVersionDetail[]>("/api/improvement/recipes");
}

export async function fetchRecipeDiff(
  fromVersion: number,
  toVersion: number,
): Promise<RecipeDiffResponse> {
  return requestJson<RecipeDiffResponse>(
    `/api/improvement/recipes/diff/${String(fromVersion)}/${String(toVersion)}`,
  );
}

export async function fetchPlatformSettings(): Promise<PlatformSettingsDetail> {
  return requestJson<PlatformSettingsDetail>("/api/settings");
}

export async function updatePlatformSettings(
  payload: UpdateSettingsRequest,
): Promise<PlatformSettingsDetail> {
  return requestJson<PlatformSettingsDetail>("/api/settings", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function fetchAllowedModels(): Promise<AllowedModelDetail[]> {
  return requestJson<AllowedModelDetail[]>("/api/allowed-models");
}

export async function fetchImprovementRounds(): Promise<
  ImprovementRoundDetail[]
> {
  return requestJson<ImprovementRoundDetail[]>("/api/improvement/rounds");
}

export async function fetchActiveAutoSession(): Promise<AutoImprovementSessionDetail | null> {
  return requestJson<AutoImprovementSessionDetail | null>(
    "/api/improvement/auto-sessions/active",
  );
}

export async function startImprovementRound(): Promise<StartRunAcceptedResponse> {
  return requestJson<StartRunAcceptedResponse>(
    "/api/improvement/rounds/start",
    { method: "POST" },
  );
}

export async function startAutoImprovement(
  targetRounds: number,
  allowAutoRecipe: boolean,
): Promise<StartRunAcceptedResponse> {
  return requestJson<StartRunAcceptedResponse>("/api/improvement/auto/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      target_rounds: targetRounds,
      allow_auto_recipe: allowAutoRecipe,
    }),
  });
}

export async function approveImprovementProposal(
  roundId: string,
): Promise<StartRunAcceptedResponse> {
  return requestJson<StartRunAcceptedResponse>(
    `/api/improvement/rounds/${roundId}/approve`,
    { method: "POST" },
  );
}

export async function rejectImprovementProposal(
  roundId: string,
  reason: string,
): Promise<StartRunAcceptedResponse> {
  return requestJson<StartRunAcceptedResponse>(
    `/api/improvement/rounds/${roundId}/reject`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason }),
    },
  );
}

export async function stopImprovementRound(
  roundId: string,
): Promise<ImprovementRoundDetail> {
  return requestJson<ImprovementRoundDetail>(
    `/api/improvement/rounds/${roundId}/stop`,
    { method: "POST" },
  );
}
