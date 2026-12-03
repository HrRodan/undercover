import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  fetchAgentStatus,
  fetchClaimDetail,
  fetchClaims,
  fetchClaimsManual,
  fetchCustomerDetail,
  fetchHandlers,
  fetchInboxItems,
  fetchInstructions,
  fetchPayments,
  fetchPolicyDetail,
  fetchPolicyWording,
  resetAllClaims,
  resetSelectedClaims,
  resetSingleClaim,
  respondToInboxItem,
  stopAllClaims,
  triggerAllClaims,
  triggerClaimAgent,
  triggerSelectedClaims,
} from "./api";
import { ClaimDetail } from "./components/ClaimDetail";
import { ClaimsQueue } from "./components/ClaimsQueue";
import { HandlerInbox } from "./components/HandlerInbox";
import { InstructionsView } from "./components/InstructionsView";
import { OverviewMetrics } from "./components/OverviewMetrics";
import { PayoutsView } from "./components/PayoutsView";
import { type ActiveTab, Topbar } from "./components/Topbar";
import type {
  AgentStatusResponse,
  ClaimDetail as ClaimDetailModel,
  ClaimsManualResponse,
  ClaimSummary,
  CustomerDetail,
  HandlerDetail,
  HandlerInboxItem,
  InboxAction,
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
};

function readStoredHandlerId(): string {
  try {
    return window.localStorage.getItem(HANDLER_STORAGE_KEY) ?? "";
  } catch {
    return "";
  }
}

function storeHandlerId(handlerId: string): void {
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
  ] = await Promise.all([
    fetchClaims(),
    fetchHandlers(),
    fetchInstructions(),
    fetchPolicyWording(),
    fetchInboxItems().catch(() => [] as HandlerInboxItem[]),
    fetchPayments().catch(() => [] as PaymentDetail[]),
    fetchAgentStatus().catch(() => DEFAULT_AGENT_STATUS),
  ]);
  return {
    claimsData,
    handlersData,
    instructionsData,
    wordingDoc,
    inboxData,
    paymentsData,
    statusData,
  };
}

function countActiveWork(status: AgentStatusResponse): number {
  return Math.max(
    status.active_workers + status.queued_claims,
    status.active_claims.length,
  );
}

function useDashboardData() {
  const [claims, setClaims] = useState<ClaimSummary[]>([]);
  const [inboxItems, setInboxItems] = useState<HandlerInboxItem[]>([]);
  const [payments, setPayments] = useState<PaymentDetail[]>([]);
  const [agentStatus, setAgentStatus] =
    useState<AgentStatusResponse>(DEFAULT_AGENT_STATUS);
  const [selectedClaimId, setSelectedClaimId] = useState<string | null>(null);
  const [claimDetail, setClaimDetail] = useState<ClaimDetailModel | null>(null);
  const [policyDetail, setPolicyDetail] = useState<PolicyDetail | null>(null);
  const [customer, setCustomer] = useState<CustomerDetail | null>(null);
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
  const [isPollBoosted, setIsPollBoosted] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const selectedClaimIdRef = useRef<string | null>(null);
  const refreshInFlightRef = useRef(false);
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

  const loadSelectedClaimBundle = useCallback(async (claimId: string) => {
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
  }, []);

  const selectClaim = useCallback(
    (claimId: string) => {
      selectedClaimIdRef.current = claimId;
      setSelectedClaimId(claimId);
      void loadSelectedClaimBundle(claimId);
    },
    [loadSelectedClaimBundle],
  );

  const refreshLiveData = useCallback(
    async (focusClaimId?: string | null, force = false) => {
      if (refreshInFlightRef.current && !force) return;
      refreshInFlightRef.current = true;
      const targetId = focusClaimId ?? selectedClaimIdRef.current;
      try {
        const [claimsData, inboxData, paymentsData, statusData, detail] =
          await Promise.all([
            fetchClaims().catch(() => null),
            fetchInboxItems().catch(() => null),
            fetchPayments().catch(() => null),
            fetchAgentStatus().catch(() => null),
            targetId
              ? fetchClaimDetail(targetId).catch(() => null)
              : Promise.resolve(null),
          ]);
        if (claimsData) setClaims(claimsData);
        if (inboxData) setInboxItems(inboxData);
        if (paymentsData) setPayments(paymentsData);
        if (statusData) setAgentStatus(statusData);
        if (detail !== null && detail.claim_id === selectedClaimIdRef.current) {
          setClaimDetail(detail);
        }
      } finally {
        refreshInFlightRef.current = false;
      }
    },
    [],
  );

  useEffect(() => {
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
          void fetchClaimsManual()
            .then(setManual)
            .catch(() => null);

          if (bundle.handlersData.length > 0) {
            const validStored = bundle.handlersData.some(
              (h) => h.handler_id === initialStoredHandler,
            );
            if (!validStored) {
              const fallback = bundle.handlersData[0].handler_id;
              setActiveHandlerId(fallback);
              storeHandlerId(fallback);
            }
          }
          if (bundle.claimsData.length > 0) {
            const firstId = bundle.claimsData[0].claim_id;
            selectedClaimIdRef.current = firstId;
            setSelectedClaimId(firstId);
            await loadSelectedClaimBundle(firstId);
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
      if (retryTimer !== null) {
        window.clearTimeout(retryTimer);
      }
    };
  }, [loadSelectedClaimBundle]);

  const hasLiveWork =
    isDispatching ||
    isPollBoosted ||
    agentStatus.active_workers > 0 ||
    agentStatus.queued_claims > 0 ||
    claims.some((c) => c.status === "in_progress");

  useEffect(() => {
    const intervalMs = hasLiveWork ? 1000 : 3500;
    const timer = window.setInterval(() => {
      if (!hasLiveWork && document.hidden) return;
      void refreshLiveData().catch(() => null);
    }, intervalMs);

    return () => {
      window.clearInterval(timer);
    };
  }, [hasLiveWork, refreshLiveData]);

  return {
    claims,
    inboxItems,
    payments,
    agentStatus,
    selectedClaimId,
    selectClaim,
    claimDetail,
    setClaimDetail,
    policyDetail,
    customer,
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

export function App() {
  const [activeTab, setActiveTab] = useState<ActiveTab>("workspace");
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [checkedIds, setCheckedIds] = useState<string[]>([]);
  const data = useDashboardData();

  const claimsById = useMemo(
    () => Object.fromEntries(data.claims.map((c) => [c.claim_id, c])),
    [data.claims],
  );

  const activeHandler: HandlerDetail | null = useMemo(() => {
    const matched = data.handlers.find(
      (h) => h.handler_id === data.activeHandlerId,
    );
    if (matched) return matched;
    return data.handlers.length > 0 ? data.handlers[0] : null;
  }, [data.handlers, data.activeHandlerId]);

  const pendingInboxCount = useMemo(
    () => data.inboxItems.filter((i) => i.status === "pending").length,
    [data.inboxItems],
  );

  const runDispatch = (
    task: () => Promise<unknown>,
    errorLabel: string,
    focusId?: string,
  ) => {
    data.setIsDispatching(true);
    data.setErrorMessage(null);
    data.boostPolling();
    void task()
      .then(async () => {
        await data.refreshLiveData(focusId, true);
      })
      .catch(() => {
        data.setErrorMessage(errorLabel);
      })
      .finally(() => {
        data.setIsDispatching(false);
      });
  };

  const handleRespondInbox = (
    itemId: number,
    action: InboxAction,
    note: string,
  ) => {
    if (!activeHandler) return;
    data.setErrorMessage(null);
    data.boostPolling();
    void respondToInboxItem(itemId, action, activeHandler.handler_id, note)
      .then(async (res) => {
        if (data.selectedClaimId === res.claim.claim_id) {
          data.setClaimDetail(res.claim);
        }
        await data.refreshLiveData(res.claim.claim_id, true);
      })
      .catch(() => {
        data.setErrorMessage("Failed to submit handler inbox response");
      });
  };

  const inspectClaim = (claimId: string) => {
    data.selectClaim(claimId);
    setActiveTab("workspace");
  };

  return (
    <div className="app-shell">
      <Topbar
        activeTab={activeTab}
        theme={theme}
        pendingInboxCount={pendingInboxCount}
        paymentsCount={data.payments.length}
        handlers={data.handlers}
        activeHandlerId={activeHandler ? activeHandler.handler_id : ""}
        onSelectTab={setActiveTab}
        onSelectHandler={(handlerId) => {
          data.setActiveHandlerId(handlerId);
          storeHandlerId(handlerId);
        }}
        onToggleTheme={() => {
          const nextTheme = theme === "light" ? "dark" : "light";
          setTheme(nextTheme);
          document.documentElement.dataset.theme = nextTheme;
        }}
      />

      {data.errorMessage ? (
        <div role="alert" className="error-banner">
          {data.errorMessage}
        </div>
      ) : null}

      <OverviewMetrics
        claims={data.claims}
        inboxItems={data.inboxItems}
        payments={data.payments}
        agentStatus={data.agentStatus}
        onOpenInbox={() => {
          setActiveTab("inbox");
        }}
        onOpenPayouts={() => {
          setActiveTab("payouts");
        }}
      />

      <main>
        {activeTab === "workspace" ? (
          <div className="workspace">
            <ClaimsQueue
              claims={data.claims}
              selectedClaimId={data.selectedClaimId}
              checkedIds={checkedIds}
              activeWorkers={countActiveWork(data.agentStatus)}
              isDispatching={data.isDispatching}
              onSelectClaim={data.selectClaim}
              onToggleChecked={(claimId) => {
                setCheckedIds((prev) =>
                  prev.includes(claimId)
                    ? prev.filter((id) => id !== claimId)
                    : [...prev, claimId],
                );
              }}
              onSetCheckedIds={setCheckedIds}
              onRunSelected={(ids) => {
                setCheckedIds([]);
                runDispatch(
                  () => triggerSelectedClaims(ids),
                  "Failed to dispatch selected claims",
                );
              }}
              onRunBatch={(limit) => {
                runDispatch(
                  () => triggerAllClaims(limit),
                  "Failed to dispatch waiting claims batch",
                );
              }}
              onStopAll={() => {
                runDispatch(
                  () => stopAllClaims(),
                  "Failed to stop running claim agents",
                );
              }}
              onResetSelected={(ids) => {
                setCheckedIds([]);
                runDispatch(
                  () => resetSelectedClaims(ids),
                  "Failed to reset selected claims",
                );
              }}
              onResetAll={() => {
                setCheckedIds([]);
                runDispatch(
                  () => resetAllClaims(),
                  "Failed to reset all claims",
                );
              }}
            />
            <ClaimDetail
              claim={data.claimDetail}
              policy={data.policyDetail}
              customer={data.customer}
              activeHandler={activeHandler}
              isDispatching={data.isDispatching}
              onRunAgent={(claimId) => {
                runDispatch(
                  () => triggerClaimAgent(claimId),
                  `Failed to start agent on ${claimId}`,
                  claimId,
                );
              }}
              onResetClaim={(claimId) => {
                runDispatch(
                  () => resetSingleClaim(claimId),
                  `Failed to reset ${claimId}`,
                  claimId,
                );
              }}
              onRespondInbox={handleRespondInbox}
            />
          </div>
        ) : null}

        {activeTab === "inbox" ? (
          <HandlerInbox
            items={data.inboxItems}
            claimsById={claimsById}
            activeHandler={activeHandler}
            onRespond={handleRespondInbox}
            onInspectClaim={inspectClaim}
          />
        ) : null}

        {activeTab === "payouts" ? (
          <PayoutsView payments={data.payments} onInspectClaim={inspectClaim} />
        ) : null}

        {activeTab === "instructions" ? (
          <InstructionsView
            instructions={data.instructions}
            policyWording={data.wording}
            claimsManual={data.manual}
          />
        ) : null}
      </main>
    </div>
  );
}
