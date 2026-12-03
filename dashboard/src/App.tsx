import { useCallback, useEffect, useMemo, useState } from "react";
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
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const loadSelectedClaimBundle = useCallback(async (claimId: string) => {
    try {
      const detail = await fetchClaimDetail(claimId);
      setClaimDetail(detail);
      const [policy, cust] = await Promise.all([
        fetchPolicyDetail(detail.policy_id),
        fetchCustomerDetail(detail.customer_id),
      ]);
      setPolicyDetail(policy);
      setCustomer(cust);
    } catch {
      setErrorMessage(`Unable to load claim ${claimId}`);
    }
  }, []);

  const refreshLiveData = useCallback(
    async (focusClaimId?: string | null) => {
      const [claimsData, inboxData, paymentsData, statusData] =
        await Promise.all([
          fetchClaims(),
          fetchInboxItems().catch(() => [] as HandlerInboxItem[]),
          fetchPayments().catch(() => [] as PaymentDetail[]),
          fetchAgentStatus().catch(() => DEFAULT_AGENT_STATUS),
        ]);
      setClaims(claimsData);
      setInboxItems(inboxData);
      setPayments(paymentsData);
      setAgentStatus(statusData);
      const targetId = focusClaimId ?? selectedClaimId;
      if (targetId) {
        const detail = await fetchClaimDetail(targetId).catch(() => null);
        if (detail) setClaimDetail(detail);
      }
    },
    [selectedClaimId],
  );

  useEffect(() => {
    void Promise.all([
      fetchClaims(),
      fetchHandlers(),
      fetchInstructions(),
      fetchPolicyWording(),
      fetchInboxItems().catch(() => [] as HandlerInboxItem[]),
      fetchPayments().catch(() => [] as PaymentDetail[]),
      fetchAgentStatus().catch(() => DEFAULT_AGENT_STATUS),
    ])
      .then(
        async ([
          claimsData,
          handlersData,
          instructionsData,
          wordingDoc,
          inboxData,
          paymentsData,
          statusData,
        ]) => {
          setClaims(claimsData);
          setHandlers(handlersData);
          setInstructions(instructionsData);
          setWording(wordingDoc);
          setInboxItems(inboxData);
          setPayments(paymentsData);
          setAgentStatus(statusData);
          void fetchClaimsManual()
            .then(setManual)
            .catch(() => null);

          if (handlersData.length > 0) {
            const validStored = handlersData.some(
              (h) => h.handler_id === activeHandlerId,
            );
            if (!validStored) {
              const fallback = handlersData[0].handler_id;
              setActiveHandlerId(fallback);
              storeHandlerId(fallback);
            }
          }
          if (claimsData.length > 0) {
            setSelectedClaimId(claimsData[0].claim_id);
            await loadSelectedClaimBundle(claimsData[0].claim_id);
          }
        },
      )
      .catch(() => {
        setErrorMessage("Backend unavailable");
      });
  }, [activeHandlerId, loadSelectedClaimBundle]);

  const hasLiveWork =
    isDispatching ||
    agentStatus.active_workers > 0 ||
    claims.some((c) => c.status === "in_progress");

  useEffect(() => {
    if (!hasLiveWork) return;
    const timer = window.setInterval(() => {
      void refreshLiveData().catch(() => null);
    }, 1200);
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
    setSelectedClaimId,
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
    loadSelectedClaimBundle,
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
    void task()
      .then(async () => {
        await data.refreshLiveData(focusId);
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
    void respondToInboxItem(itemId, action, activeHandler.handler_id, note)
      .then(async (res) => {
        if (data.selectedClaimId === res.claim.claim_id) {
          data.setClaimDetail(res.claim);
        }
        await data.refreshLiveData(res.claim.claim_id);
      })
      .catch(() => {
        data.setErrorMessage("Failed to submit handler inbox response");
      });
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
              isDispatching={data.isDispatching}
              onSelectClaim={(claimId) => {
                data.setSelectedClaimId(claimId);
                void data.loadSelectedClaimBundle(claimId);
              }}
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
            onInspectClaim={(claimId) => {
              data.setSelectedClaimId(claimId);
              setActiveTab("workspace");
              void data.loadSelectedClaimBundle(claimId);
            }}
          />
        ) : null}

        {activeTab === "payouts" ? (
          <PayoutsView
            payments={data.payments}
            onInspectClaim={(claimId) => {
              data.setSelectedClaimId(claimId);
              setActiveTab("workspace");
              void data.loadSelectedClaimBundle(claimId);
            }}
          />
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
