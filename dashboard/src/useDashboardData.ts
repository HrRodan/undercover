import { useCallback, useEffect, useRef, useState } from "react";
import {
  fetchAgentStatus,
  fetchClaimDetail,
  fetchClaims,
  fetchClaimsManual,
  fetchCustomerDetail,
  fetchEvaluationDetail,
  fetchEvaluations,
  fetchHandlers,
  fetchInboxItems,
  fetchInstructions,
  fetchMetricsSummary,
  fetchPayments,
  fetchPolicyDetail,
  fetchPolicyWording,
  fetchRunDetail,
  fetchRuns,
} from "./api";
import type {
  AgentRunDetail,
  AgentRunSummary,
  AgentStatusResponse,
  AggregateMetricsSummary,
  ClaimDetail as ClaimDetailModel,
  ClaimsManualResponse,
  ClaimSummary,
  CustomerDetail,
  HandlerDetail,
  HandlerInboxItem,
  InstructionsResponse,
  PaymentDetail,
  PolicyDetail,
  PolicyWordingResponse,
} from "./types";

const HANDLER_STORAGE_KEY = "undercover.activeHandlerId";

const DEFAULT_AGENT_STATUS: AgentStatusResponse = {
  status: "offline",
  active_workers: 0,
  queued_claims: 0,
  max_concurrency: 25,
  active_claims: [],
  active_run_id: null,
  active_run_kind: null,
};

export function readStoredHandlerId(): string {
  try {
    return window.localStorage.getItem(HANDLER_STORAGE_KEY) ?? "";
  } catch {
    return "";
  }
}

export function storeHandlerId(handlerId: string): void {
  try {
    window.localStorage.setItem(HANDLER_STORAGE_KEY, handlerId);
  } catch {
    // Ignore storage quota or private-mode restrictions.
  }
}

async function fetchInitialDashboardBundle() {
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
  };
}

function pickLatestDispatchId(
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

function pickTargetEvalId(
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

async function fetchLiveSnapshot(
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
    detail,
  ] = await Promise.all([
    fetchClaims().catch(() => null),
    fetchInboxItems().catch(() => null),
    fetchPayments().catch(() => null),
    fetchAgentStatus().catch(() => null),
    fetchMetricsSummary().catch(() => null),
    fetchRuns().catch(() => null),
    fetchEvaluations().catch(() => null),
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
    detail,
    dispatchDetail,
    evalId,
    evalDetail,
  };
}

type LiveSnapshot = Awaited<ReturnType<typeof fetchLiveSnapshot>>;

function resolveInitialHandler(
  handlersData: HandlerDetail[],
  storedId: string,
): string | null {
  if (handlersData.length === 0) return null;
  const validStored = handlersData.some((h) => h.handler_id === storedId);
  return validStored ? null : handlersData[0].handler_id;
}

function usePollBoost() {
  const [isPollBoosted, setIsPollBoosted] = useState(false);
  const boostTimerRef = useRef<number | null>(null);

  const boostPolling = useCallback(() => {
    setIsPollBoosted(true);
    if (boostTimerRef.current !== null) {
      window.clearTimeout(boostTimerRef.current);
    }
    boostTimerRef.current = window.setTimeout(() => {
      setIsPollBoosted(false);
      boostTimerRef.current = null;
    }, 5000);
  }, []);

  useEffect(
    () => () => {
      if (boostTimerRef.current !== null) {
        window.clearTimeout(boostTimerRef.current);
      }
    },
    [],
  );

  return { isPollBoosted, boostPolling };
}

function hasActiveLiveWork(args: {
  isDispatching: boolean;
  isPollBoosted: boolean;
  agentStatus: AgentStatusResponse;
  latestDispatch: AgentRunDetail | null;
  evaluations: AgentRunSummary[];
  claims: ClaimSummary[];
}): boolean {
  return (
    args.isDispatching ||
    args.isPollBoosted ||
    args.agentStatus.active_workers > 0 ||
    args.agentStatus.queued_claims > 0 ||
    Boolean(args.agentStatus.active_run_id) ||
    args.latestDispatch?.status === "running" ||
    args.evaluations.some((ev) => ev.status === "running") ||
    args.claims.some((c) => c.status === "in_progress")
  );
}

function useSelectedClaimState(setErrorMessage: (msg: string | null) => void) {
  const [selectedClaimId, setSelectedClaimId] = useState<string | null>(null);
  const [claimDetail, setClaimDetail] = useState<ClaimDetailModel | null>(null);
  const [policyDetail, setPolicyDetail] = useState<PolicyDetail | null>(null);
  const [customer, setCustomer] = useState<CustomerDetail | null>(null);
  const selectedClaimIdRef = useRef<string | null>(null);

  const loadSelectedClaimBundle = useCallback(
    async (claimId: string) => {
      selectedClaimIdRef.current = claimId;
      try {
        const detail = await fetchClaimDetail(claimId);
        if (selectedClaimIdRef.current !== claimId) return;
        setClaimDetail(detail);
        const [policy, cust] = await Promise.all([
          fetchPolicyDetail(detail.policy_id),
          fetchCustomerDetail(detail.customer_id),
        ]);
        if (selectedClaimIdRef.current !== claimId) return;
        setPolicyDetail(policy);
        setCustomer(cust);
      } catch {
        if (selectedClaimIdRef.current === claimId) {
          setErrorMessage(`Unable to load claim ${claimId}`);
        }
      }
    },
    [setErrorMessage],
  );

  const selectClaim = useCallback(
    (claimId: string) => {
      selectedClaimIdRef.current = claimId;
      setSelectedClaimId(claimId);
      void loadSelectedClaimBundle(claimId);
    },
    [loadSelectedClaimBundle],
  );

  return {
    selectedClaimId,
    setSelectedClaimId,
    selectedClaimIdRef,
    claimDetail,
    setClaimDetail,
    policyDetail,
    customer,
    loadSelectedClaimBundle,
    selectClaim,
  };
}

function useLivePolling(
  enabled: boolean,
  hasLiveWork: boolean,
  refreshLiveData: () => Promise<void>,
): void {
  useEffect(() => {
    if (!enabled) return;
    const intervalMs = hasLiveWork ? 1000 : 3500;
    const timer = window.setInterval(() => {
      if (!hasLiveWork && document.hidden) return;
      void refreshLiveData().catch(() => null);
    }, intervalMs);
    return () => {
      window.clearInterval(timer);
    };
  }, [enabled, hasLiveWork, refreshLiveData]);
}

export function useDashboardData(enabled = true) {
  const [claims, setClaims] = useState<ClaimSummary[]>([]);
  const [inboxItems, setInboxItems] = useState<HandlerInboxItem[]>([]);
  const [payments, setPayments] = useState<PaymentDetail[]>([]);
  const [agentStatus, setAgentStatus] =
    useState<AgentStatusResponse>(DEFAULT_AGENT_STATUS);
  const [metricsSummary, setMetricsSummary] =
    useState<AggregateMetricsSummary | null>(null);
  const [latestDispatch, setLatestDispatch] = useState<AgentRunDetail | null>(
    null,
  );
  const [evaluations, setEvaluations] = useState<AgentRunSummary[]>([]);
  const [selectedEvaluation, setSelectedEvaluation] =
    useState<AgentRunDetail | null>(null);
  const [handlers, setHandlers] = useState<HandlerDetail[]>([]);
  const [activeHandlerId, setActiveHandlerId] =
    useState<string>(readStoredHandlerId);
  const [instructions, setInstructions] = useState<InstructionsResponse>({
    instructions: "",
    claim_instructions: "",
  });
  const [wording, setWording] = useState<PolicyWordingResponse | null>(null);
  const [manual, setManual] = useState<ClaimsManualResponse | null>(null);
  const [isDispatching, setIsDispatching] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const { isPollBoosted, boostPolling } = usePollBoost();
  const sel = useSelectedClaimState(setErrorMessage);

  const selectedEvalIdRef = useRef<string | null>(null);
  const refreshInFlightRef = useRef(false);

  const selectEvaluation = useCallback(async (runId: string) => {
    selectedEvalIdRef.current = runId;
    try {
      const detail = await fetchEvaluationDetail(runId);
      if (selectedEvalIdRef.current === runId) {
        setSelectedEvaluation(detail);
      }
    } catch {
      if (selectedEvalIdRef.current === runId) {
        setErrorMessage(`Unable to load evaluation ${runId}`);
      }
    }
  }, []);

  const applyLiveSnapshot = useCallback(
    (snap: LiveSnapshot) => {
      if (snap.claimsData) setClaims(snap.claimsData);
      if (snap.inboxData) setInboxItems(snap.inboxData);
      if (snap.paymentsData) setPayments(snap.paymentsData);
      if (snap.statusData) setAgentStatus(snap.statusData);
      if (snap.metricsData) setMetricsSummary(snap.metricsData);
      if (snap.evalsData) setEvaluations(snap.evalsData);
      if (
        snap.detail !== null &&
        snap.detail.claim_id === sel.selectedClaimIdRef.current
      ) {
        sel.setClaimDetail(snap.detail);
      }
      if (snap.dispatchDetail) setLatestDispatch(snap.dispatchDetail);
      else if (snap.runsData) setLatestDispatch(null);
      if (snap.evalDetail && snap.evalId) {
        selectedEvalIdRef.current = snap.evalId;
        setSelectedEvaluation(snap.evalDetail);
      }
    },
    [sel.selectedClaimIdRef, sel.setClaimDetail],
  );

  const refreshLiveData = useCallback(
    async (focusClaimId?: string | null, force = false) => {
      if (refreshInFlightRef.current && !force) return;
      refreshInFlightRef.current = true;
      const targetId = focusClaimId ?? sel.selectedClaimIdRef.current;
      try {
        const snap = await fetchLiveSnapshot(
          targetId,
          selectedEvalIdRef.current,
        );
        applyLiveSnapshot(snap);
      } finally {
        refreshInFlightRef.current = false;
      }
    },
    [applyLiveSnapshot, sel.selectedClaimIdRef],
  );

  useEffect(() => {
    if (!enabled) return;
    const initialStoredHandler = readStoredHandlerId();
    let cancelled = false;
    let retryTimer: number | null = null;

    const boot = (): void => {
      void fetchInitialDashboardBundle()
        .then(async (bundle) => {
          if (cancelled) return;
          setErrorMessage(null);
          setClaims(bundle.claimsData);
          setHandlers(bundle.handlersData);
          setInstructions(bundle.instructionsData);
          setWording(bundle.wordingDoc);
          setInboxItems(bundle.inboxData);
          setPayments(bundle.paymentsData);
          setAgentStatus(bundle.statusData);
          setMetricsSummary(bundle.metricsData);
          setEvaluations(bundle.evalsData);
          void fetchClaimsManual()
            .then(setManual)
            .catch(() => null);

          const fallback = resolveInitialHandler(
            bundle.handlersData,
            initialStoredHandler,
          );
          if (fallback) {
            setActiveHandlerId(fallback);
            storeHandlerId(fallback);
          }
          const latestDispatchId = pickLatestDispatchId(
            bundle.runsData,
            bundle.statusData,
          );
          if (latestDispatchId) {
            void fetchRunDetail(latestDispatchId)
              .then((d) => {
                if (!cancelled) setLatestDispatch(d);
              })
              .catch(() => null);
          }
          if (bundle.evalsData.length > 0) {
            const firstEvalId = bundle.evalsData[0].run_id;
            selectedEvalIdRef.current = firstEvalId;
            void fetchEvaluationDetail(firstEvalId)
              .then((d) => {
                if (!cancelled) setSelectedEvaluation(d);
              })
              .catch(() => null);
          }
          if (bundle.claimsData.length > 0) {
            const firstId = bundle.claimsData[0].claim_id;
            sel.selectedClaimIdRef.current = firstId;
            sel.setSelectedClaimId(firstId);
            await sel.loadSelectedClaimBundle(firstId);
          }
        })
        .catch(() => {
          if (cancelled) return;
          setErrorMessage("Connecting to backend...");
          retryTimer = window.setTimeout(boot, 1500);
        });
    };

    boot();
    return () => {
      cancelled = true;
      if (retryTimer !== null) window.clearTimeout(retryTimer);
    };
  }, [
    enabled,
    sel.loadSelectedClaimBundle,
    sel.selectedClaimIdRef,
    sel.setSelectedClaimId,
  ]);

  const hasLiveWork = hasActiveLiveWork({
    isDispatching,
    isPollBoosted,
    agentStatus,
    latestDispatch,
    evaluations,
    claims,
  });
  useLivePolling(enabled, hasLiveWork, refreshLiveData);

  return {
    claims,
    inboxItems,
    payments,
    agentStatus,
    metricsSummary,
    latestDispatch,
    evaluations,
    selectedEvaluation,
    selectEvaluation,
    selectedClaimId: sel.selectedClaimId,
    selectClaim: sel.selectClaim,
    claimDetail: sel.claimDetail,
    setClaimDetail: sel.setClaimDetail,
    policyDetail: sel.policyDetail,
    customer: sel.customer,
    handlers,
    activeHandlerId,
    setActiveHandlerId,
    instructions,
    wording,
    manual,
    isDispatching,
    setIsDispatching,
    errorMessage,
    setErrorMessage,
    boostPolling,
    refreshLiveData,
  };
}
