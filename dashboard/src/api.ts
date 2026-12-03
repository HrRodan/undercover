import type {
  AgentStatusResponse,
  BulkResetResponse,
  ClaimDetail,
  ClaimResetResponse,
  ClaimsManualResponse,
  ClaimSummary,
  CustomerDetail,
  HandlerDetail,
  HandlerInboxItem,
  InboxAction,
  InboxRespondResponse,
  InstructionsResponse,
  PaymentDetail,
  PolicyDetail,
  PolicyWordingResponse,
  RunAcceptedResponse,
  StopAllResponse,
} from "./types";

const USD_FORMATTER = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});

export function formatUsd(amount: number): string {
  return USD_FORMATTER.format(amount);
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
  const response = await fetch(url, init);
  if (!response.ok) {
    throw new Error(`HTTP ${String(response.status)} for ${url}`);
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

export async function triggerAllClaims(
  limit: number,
): Promise<RunAcceptedResponse> {
  return requestJson<RunAcceptedResponse>("/api/claims/run-all", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ limit }),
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
  handlerId: string,
  note: string,
): Promise<InboxRespondResponse> {
  return requestJson<InboxRespondResponse>(
    `/api/inbox/${String(itemId)}/respond`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action,
        handler_id: handlerId,
        note,
      }),
    },
  );
}
