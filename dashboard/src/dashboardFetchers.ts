import {
  fetchActiveAutoSession,
  fetchAgentStatus,
  fetchAllowedModels,
  fetchClaimDetail,
  fetchClaims,
  fetchConfigRollbacks,
  fetchConfigVersions,
  fetchEvaluationDetail,
  fetchEvaluations,
  fetchHandlers,
  fetchImprovementRounds,
  fetchInboxItems,
  fetchInstructions,
  fetchMetricsSummary,
  fetchPayments,
  fetchPlatformSettings,
  fetchPolicyWording,
  fetchRecipeVersions,
  fetchRunDetail,
  fetchRuns,
} from "./api";
import type {
  AgentRunDetail,
  AgentRunSummary,
  AgentStatusResponse,
  AllowedModelDetail,
  AutoImprovementSessionDetail,
  ClaimSummary,
  ConfigRollbackDetail,
  ConfigVersionDetail,
  HandlerInboxItem,
  ImprovementRoundDetail,
  PaymentDetail,
  RecipeVersionDetail,
} from "./types";

export const DEFAULT_AGENT_STATUS: AgentStatusResponse = {
  status: "offline",
  active_workers: 0,
  queued_claims: 0,
  max_concurrency: 25,
  active_claims: [],
  active_run_id: null,
  active_run_kind: null,
};

export async function fetchInitialDashboardBundle() {
  const [
    claimsData,
    handlersData,
    instructionsData,
    wordingDoc,
    inboxData,
    paymentsData,
    statusData,
    metricsData,
    runsData,
    evalsData,
    configVersionsData,
    rollbacksData,
    settingsData,
    allowedModelsData,
    improvementRoundsData,
    activeAutoSessionData,
    recipeVersionsData,
  ] = await Promise.all([
    fetchClaims(),
    fetchHandlers(),
    fetchInstructions(),
    fetchPolicyWording(),
    fetchInboxItems().catch(() => [] as HandlerInboxItem[]),
    fetchPayments().catch(() => [] as PaymentDetail[]),
    fetchAgentStatus().catch(() => DEFAULT_AGENT_STATUS),
    fetchMetricsSummary().catch(() => null),
    fetchRuns().catch(() => [] as AgentRunSummary[]),
    fetchEvaluations().catch(() => [] as AgentRunSummary[]),
    fetchConfigVersions().catch(() => [] as ConfigVersionDetail[]),
    fetchConfigRollbacks().catch(() => [] as ConfigRollbackDetail[]),
    fetchPlatformSettings().catch(() => null),
    fetchAllowedModels().catch(() => [] as AllowedModelDetail[]),
    fetchImprovementRounds()
      .then((v) => (Array.isArray(v) ? v : []))
      .catch(() => [] as ImprovementRoundDetail[]),
    fetchActiveAutoSession()
      .then((v) => (v && "session_id" in v ? v : null))
      .catch(() => null as AutoImprovementSessionDetail | null),
    fetchRecipeVersions()
      .then((v) => (Array.isArray(v) ? v : []))
      .catch(() => [] as RecipeVersionDetail[]),
  ]);
  return {
    claimsData,
    handlersData,
    instructionsData,
    wordingDoc,
    inboxData,
    paymentsData,
    statusData,
    metricsData,
    runsData,
    evalsData,
    configVersionsData,
    rollbacksData,
    settingsData,
    allowedModelsData,
    improvementRoundsData,
    activeAutoSessionData,
    recipeVersionsData,
  };
}

export function pickLatestDispatchId(
  runsData: AgentRunSummary[],
  statusData: AgentStatusResponse | null,
): string | null {
  if (
    statusData?.active_run_kind === "dispatch" &&
    statusData.active_run_id &&
    runsData.some((r) => r.run_id === statusData.active_run_id)
  ) {
    return statusData.active_run_id;
  }
  const latest = runsData.find((r) => r.kind === "dispatch");
  return latest ? latest.run_id : null;
}

export function pickTargetEvalId(
  evalsData: AgentRunSummary[] | null,
  currentEvalId: string | null,
): string | null {
  if (!evalsData || evalsData.length === 0) return null;
  if (
    currentEvalId !== null &&
    evalsData.some((e) => e.run_id === currentEvalId)
  ) {
    return currentEvalId;
  }
  return evalsData[0].run_id;
}

export async function fetchLiveSnapshot(
  targetClaimId: string | null,
  currentEvalId: string | null,
) {
  const [
    claimsData,
    inboxData,
    paymentsData,
    statusData,
    metricsData,
    runsData,
    evalsData,
    configVersionsData,
    rollbacksData,
    settingsData,
    improvementRoundsData,
    activeAutoSessionData,
    recipeVersionsData,
    detail,
  ] = await Promise.all([
    fetchClaims().catch(() => null),
    fetchInboxItems().catch(() => null),
    fetchPayments().catch(() => null),
    fetchAgentStatus().catch(() => null),
    fetchMetricsSummary().catch(() => null),
    fetchRuns().catch(() => null),
    fetchEvaluations().catch(() => null),
    fetchConfigVersions().catch(() => null),
    fetchConfigRollbacks().catch(() => null),
    fetchPlatformSettings().catch(() => null),
    fetchImprovementRounds()
      .then((v) => (Array.isArray(v) ? v : null))
      .catch(() => null),
    fetchActiveAutoSession()
      .then((v) => (v && "session_id" in v ? v : null))
      .catch(() => undefined),
    fetchRecipeVersions()
      .then((v) => (Array.isArray(v) ? v : null))
      .catch(() => null),
    targetClaimId
      ? fetchClaimDetail(targetClaimId).catch(() => null)
      : Promise.resolve(null),
  ]);
  const dispatchId = runsData
    ? pickLatestDispatchId(runsData, statusData)
    : null;
  const evalId = pickTargetEvalId(evalsData, currentEvalId);
  const [dispatchDetail, evalDetail] = await Promise.all([
    dispatchId ? fetchRunDetail(dispatchId).catch(() => null) : null,
    evalId ? fetchEvaluationDetail(evalId).catch(() => null) : null,
  ]);
  return {
    claimsData,
    inboxData,
    paymentsData,
    statusData,
    metricsData,
    runsData,
    evalsData,
    configVersionsData,
    rollbacksData,
    settingsData,
    improvementRoundsData,
    activeAutoSessionData,
    recipeVersionsData,
    detail,
    dispatchDetail,
    evalId,
    evalDetail,
  };
}

export type LiveSnapshot = Awaited<ReturnType<typeof fetchLiveSnapshot>>;

export function hasActiveLiveWork(args: {
  isDispatching: boolean;
  isPollBoosted: boolean;
  agentStatus: AgentStatusResponse;
  latestDispatch: AgentRunDetail | null;
  evaluations: AgentRunSummary[];
  claims: ClaimSummary[];
  improvementRounds: ImprovementRoundDetail[];
  activeAutoSession: AutoImprovementSessionDetail | null;
}): boolean {
  return (
    args.isDispatching ||
    args.isPollBoosted ||
    args.agentStatus.active_workers > 0 ||
    args.agentStatus.queued_claims > 0 ||
    Boolean(args.agentStatus.active_run_id) ||
    args.latestDispatch?.status === "running" ||
    args.evaluations.some((ev) => ev.status === "running") ||
    args.claims.some((c) => c.status === "in_progress") ||
    args.improvementRounds.some((r) => r.status === "running") ||
    args.activeAutoSession?.status === "running"
  );
}
