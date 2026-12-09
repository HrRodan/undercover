import { useCallback, useEffect, useRef, useState } from "react";
import {
  fetchClaimDetail,
  fetchClaimsManual,
  fetchCustomerDetail,
  fetchEvaluationDetail,
  fetchPolicyDetail,
  fetchRunDetail,
} from "./api";
import {
  DEFAULT_AGENT_STATUS,
  fetchInitialDashboardBundle,
  fetchLiveSnapshot,
  hasActiveLiveWork,
  type LiveSnapshot,
  pickLatestDispatchId,
} from "./dashboardFetchers";
import type {
  AgentRunDetail,
  AgentRunSummary,
  AgentStatusResponse,
  AggregateMetricsSummary,
  AllowedModelDetail,
  AutoImprovementSessionDetail,
  ClaimDetail as ClaimDetailModel,
  ClaimsManualResponse,
  ClaimSummary,
  ConfigRollbackDetail,
  ConfigVersionDetail,
  CustomerDetail,
  HandlerDetail,
  HandlerInboxItem,
  ImprovementRoundDetail,
  InstructionsResponse,
  PaymentDetail,
  PlatformSettingsDetail,
  PolicyDetail,
  PolicyWordingResponse,
  RecipeVersionDetail,
} from "./types";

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

function useConfigAndSettingsState() {
  const [configVersions, setConfigVersions] = useState<ConfigVersionDetail[]>(
    [],
  );
  const [configRollbacks, setConfigRollbacks] = useState<
    ConfigRollbackDetail[]
  >([]);
  const [platformSettings, setPlatformSettings] =
    useState<PlatformSettingsDetail | null>(null);
  const [allowedModels, setAllowedModels] = useState<AllowedModelDetail[]>([]);
  const [improvementRounds, setImprovementRounds] = useState<
    ImprovementRoundDetail[]
  >([]);
  const [activeAutoSession, setActiveAutoSession] =
    useState<AutoImprovementSessionDetail | null>(null);
  const [recipeVersions, setRecipeVersions] = useState<RecipeVersionDetail[]>(
    [],
  );

  const applyConfigSnapshot = useCallback((snap: LiveSnapshot) => {
    if (snap.configVersionsData) setConfigVersions(snap.configVersionsData);
    if (snap.rollbacksData) setConfigRollbacks(snap.rollbacksData);
    if (snap.settingsData) setPlatformSettings(snap.settingsData);
    if (snap.improvementRoundsData) {
      setImprovementRounds(snap.improvementRoundsData);
    }
    if (snap.activeAutoSessionData !== undefined) {
      setActiveAutoSession(snap.activeAutoSessionData);
    }
    if (snap.recipeVersionsData) setRecipeVersions(snap.recipeVersionsData);
  }, []);

  const applyConfigBundle = useCallback(
    (bundle: Awaited<ReturnType<typeof fetchInitialDashboardBundle>>) => {
      setConfigVersions(bundle.configVersionsData);
      setConfigRollbacks(bundle.rollbacksData);
      setPlatformSettings(bundle.settingsData);
      setAllowedModels(bundle.allowedModelsData);
      setImprovementRounds(bundle.improvementRoundsData);
      setActiveAutoSession(bundle.activeAutoSessionData);
      setRecipeVersions(bundle.recipeVersionsData);
    },
    [],
  );

  return {
    configVersions,
    configRollbacks,
    platformSettings,
    setPlatformSettings,
    allowedModels,
    improvementRounds,
    activeAutoSession,
    recipeVersions,
    applyConfigSnapshot,
    applyConfigBundle,
  };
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
  const cfg = useConfigAndSettingsState();

  const selectedEvalIdRef = useRef<string | null>(null);
  const refreshInFlightRef = useRef(false);

  const selectEvaluation = useCallback(async (runId: string) => {
    selectedEvalIdRef.current = runId;
    try {
      const detail = await fetchEvaluationDetail(runId);
      if (selectedEvalIdRef.current === runId) setSelectedEvaluation(detail);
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
      cfg.applyConfigSnapshot(snap);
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
    [cfg.applyConfigSnapshot, sel.selectedClaimIdRef, sel.setClaimDetail],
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
          cfg.applyConfigBundle(bundle);
          void fetchClaimsManual()
            .then(setManual)
            .catch(() => null);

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
    cfg.applyConfigBundle,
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
    improvementRounds: cfg.improvementRounds,
    activeAutoSession: cfg.activeAutoSession,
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
    instructions,
    configVersions: cfg.configVersions,
    configRollbacks: cfg.configRollbacks,
    platformSettings: cfg.platformSettings,
    setPlatformSettings: cfg.setPlatformSettings,
    allowedModels: cfg.allowedModels,
    improvementRounds: cfg.improvementRounds,
    activeAutoSession: cfg.activeAutoSession,
    recipeVersions: cfg.recipeVersions,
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
