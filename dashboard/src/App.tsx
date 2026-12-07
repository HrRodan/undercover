import { useMemo, useState } from "react";
import {
  resetAllClaims,
  resetSelectedClaims,
  resetSingleClaim,
  respondToInboxItem,
  startDispatch,
  startEvaluation,
  stopAllClaims,
  triggerAllClaims,
  triggerClaimAgent,
  triggerSelectedClaims,
} from "./api";
import { ClaimDetail } from "./components/ClaimDetail";
import { ClaimsQueue } from "./components/ClaimsQueue";
import { DispatchPanel } from "./components/DispatchPanel";
import { HandlerInbox } from "./components/HandlerInbox";
import { InstructionsView } from "./components/InstructionsView";
import { OverviewMetrics } from "./components/OverviewMetrics";
import { PayoutsView } from "./components/PayoutsView";
import { ScoreboardView } from "./components/ScoreboardView";
import { type ActiveTab, Topbar } from "./components/Topbar";
import type {
  AgentStatusResponse,
  EvalDatasetName,
  HandlerDetail,
  InboxAction,
} from "./types";
import { storeHandlerId, useDashboardData } from "./useDashboardData";

type DashboardData = ReturnType<typeof useDashboardData>;

function countActiveWork(status: AgentStatusResponse): number {
  return Math.max(
    status.active_workers + status.queued_claims,
    status.active_claims.length,
  );
}

function resolveErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof Error && err.message.trim()) {
    return err.message;
  }
  return fallback;
}

function WorkspaceView({
  data,
  checkedIds,
  activeHandler,
  onSetCheckedIds,
  onRunDispatch,
  onRespondInbox,
  onInspectClaim,
  onBackToScoreboard,
}: Readonly<{
  data: DashboardData;
  checkedIds: string[];
  activeHandler: HandlerDetail | null;
  onSetCheckedIds: (updater: string[] | ((prev: string[]) => string[])) => void;
  onRunDispatch: (
    task: () => Promise<unknown>,
    errorLabel: string,
    focusId?: string,
  ) => void;
  onRespondInbox: (itemId: number, action: InboxAction, note: string) => void;
  onInspectClaim: (claimId: string) => void;
  onBackToScoreboard: () => void;
}>) {
  return (
    <div className="detail-stack">
      <DispatchPanel
        dispatchRun={data.latestDispatch}
        onInspectClaim={onInspectClaim}
      />
      <div className="workspace">
        <ClaimsQueue
          claims={data.claims}
          selectedClaimId={data.selectedClaimId}
          checkedIds={checkedIds}
          activeWorkers={countActiveWork(data.agentStatus)}
          isDispatching={data.isDispatching}
          onSelectClaim={data.selectClaim}
          onToggleChecked={(claimId) => {
            onSetCheckedIds((prev) =>
              prev.includes(claimId)
                ? prev.filter((id) => id !== claimId)
                : [...prev, claimId],
            );
          }}
          onSetCheckedIds={onSetCheckedIds}
          onStartDispatch={(concurrency) => {
            onRunDispatch(
              () => startDispatch(concurrency),
              "Failed to start swarm dispatch",
            );
          }}
          onRunSelected={(ids) => {
            onSetCheckedIds([]);
            onRunDispatch(
              () => triggerSelectedClaims(ids),
              "Failed to dispatch selected claims",
            );
          }}
          onRunBatch={(limit) => {
            onRunDispatch(
              () => triggerAllClaims(limit),
              "Failed to dispatch waiting claims batch",
            );
          }}
          onStopAll={() => {
            onRunDispatch(
              () => stopAllClaims(),
              "Failed to stop running claim agents",
            );
          }}
          onResetSelected={(ids) => {
            onSetCheckedIds([]);
            onRunDispatch(
              () => resetSelectedClaims(ids),
              "Failed to reset selected claims",
            );
          }}
          onResetAll={() => {
            onSetCheckedIds([]);
            onRunDispatch(() => resetAllClaims(), "Failed to reset all claims");
          }}
        />
        <ClaimDetail
          claim={data.claimDetail}
          policy={data.policyDetail}
          customer={data.customer}
          activeHandler={activeHandler}
          isDispatching={data.isDispatching}
          onRunAgent={(claimId) => {
            onRunDispatch(
              () => triggerClaimAgent(claimId),
              `Failed to start agent on ${claimId}`,
              claimId,
            );
          }}
          onResetClaim={(claimId) => {
            onRunDispatch(
              () => resetSingleClaim(claimId),
              `Failed to reset ${claimId}`,
              claimId,
            );
          }}
          onRespondInbox={onRespondInbox}
          onBackToScoreboard={onBackToScoreboard}
        />
      </div>
    </div>
  );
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
      .catch((err: unknown) => {
        data.setErrorMessage(resolveErrorMessage(err, errorLabel));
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
      .catch((err: unknown) => {
        data.setErrorMessage(
          resolveErrorMessage(err, "Failed to submit handler inbox response"),
        );
      });
  };

  const inspectClaim = (claimId: string) => {
    data.selectClaim(claimId);
    setActiveTab("workspace");
  };

  const handleStartEvaluation = (
    dataset: EvalDatasetName,
    tinyOnly: boolean,
    concurrency: number,
  ) => {
    runDispatch(async () => {
      const accepted = await startEvaluation(dataset, tinyOnly, concurrency);
      if (accepted.run_id) {
        await data.selectEvaluation(accepted.run_id);
      }
    }, "Failed to start evaluation");
  };

  return (
    <div className="app-shell">
      <Topbar
        activeTab={activeTab}
        theme={theme}
        pendingInboxCount={pendingInboxCount}
        paymentsCount={data.payments.length}
        evaluationsCount={data.evaluations.length}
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
        metricsSummary={data.metricsSummary}
        onOpenInbox={() => {
          setActiveTab("inbox");
        }}
        onOpenPayouts={() => {
          setActiveTab("payouts");
        }}
      />

      <main>
        {activeTab === "workspace" ? (
          <WorkspaceView
            data={data}
            checkedIds={checkedIds}
            activeHandler={activeHandler}
            onSetCheckedIds={setCheckedIds}
            onRunDispatch={runDispatch}
            onRespondInbox={handleRespondInbox}
            onInspectClaim={inspectClaim}
            onBackToScoreboard={() => {
              setActiveTab("scoreboard");
            }}
          />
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

        {activeTab === "scoreboard" ? (
          <ScoreboardView
            evaluations={data.evaluations}
            selectedEvaluation={data.selectedEvaluation}
            isDispatching={data.isDispatching}
            onSelectEvaluation={(runId) => {
              void data.selectEvaluation(runId);
            }}
            onStartEvaluation={handleStartEvaluation}
            onInspectEvalClaim={inspectClaim}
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
