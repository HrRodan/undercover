import { useMemo, useState } from "react";
import {
  approveImprovementProposal,
  rejectImprovementProposal,
  resetAllClaims,
  resetSelectedClaims,
  resetSingleClaim,
  respondToInboxItem,
  rollbackConfigVersion,
  startAutoImprovement,
  startDispatch,
  startEvaluation,
  startImprovementRound,
  stopAllClaims,
  stopImprovementRound,
  triggerClaimAgent,
  triggerSelectedClaims,
  updatePlatformSettings,
} from "./api";
import { ClaimDetail } from "./components/ClaimDetail";
import { ClaimsQueue } from "./components/ClaimsQueue";
import { ConfigurationView } from "./components/ConfigurationView";
import { DispatchPanel } from "./components/DispatchPanel";
import { HandlerInbox } from "./components/HandlerInbox";
import { ImprovementView } from "./components/ImprovementView";
import { LoginView } from "./components/LoginView";
import { OverviewMetrics } from "./components/OverviewMetrics";
import { PayoutsView } from "./components/PayoutsView";
import { ScoreboardView } from "./components/ScoreboardView";
import { SettingsView } from "./components/SettingsView";
import { type ActiveTab, Topbar } from "./components/Topbar";
import type {
  AgentStatusResponse,
  EvalDatasetName,
  HandlerDetail,
  InboxAction,
  UpdateSettingsRequest,
} from "./types";
import { useHandlerAuth, useThemePreference } from "./useAuth";
import { useDashboardData } from "./useDashboardData";

type DashboardData = ReturnType<typeof useDashboardData>;

function countActiveWork(status: AgentStatusResponse): number {
  return Math.max(
    status.active_workers + status.queued_claims,
    status.active_claims.length,
  );
}

function resolveErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof Error && err.message.trim()) return err.message;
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
  onOpenPayouts,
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
  onOpenPayouts: () => void;
  onBackToScoreboard: () => void;
}>) {
  return (
    <div className="workspace-page">
      <OverviewMetrics
        claims={data.claims}
        payments={data.payments}
        agentStatus={data.agentStatus}
        metricsSummary={data.metricsSummary}
        onOpenPayouts={onOpenPayouts}
      />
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
          onStartDispatch={(concurrency, maxClaims) => {
            onRunDispatch(
              () => startDispatch(concurrency, maxClaims),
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

function useDashboardActions(
  data: DashboardData,
  currentHandler: HandlerDetail | null,
) {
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
    if (!currentHandler) return;
    data.setErrorMessage(null);
    data.boostPolling();
    void respondToInboxItem(itemId, action, note)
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

  const handleStartEvaluation = (
    dataset: EvalDatasetName,
    tinyOnly: boolean,
    concurrency: number,
  ) => {
    runDispatch(async () => {
      await startEvaluation(dataset, tinyOnly, concurrency);
    }, "Failed to start evaluation");
  };

  const handleRollbackConfig = async (
    version: number,
    reason: string,
  ): Promise<void> => {
    data.setIsDispatching(true);
    data.setErrorMessage(null);
    try {
      await rollbackConfigVersion(version, reason);
      await data.refreshLiveData(undefined, true);
    } catch (err: unknown) {
      data.setErrorMessage(
        resolveErrorMessage(err, `Failed to roll back to v${String(version)}`),
      );
    } finally {
      data.setIsDispatching(false);
    }
  };

  const handleSaveSettings = async (
    payload: UpdateSettingsRequest,
  ): Promise<void> => {
    data.setIsDispatching(true);
    data.setErrorMessage(null);
    try {
      const updated = await updatePlatformSettings(payload);
      data.setPlatformSettings(updated);
      await data.refreshLiveData(undefined, true);
    } catch (err: unknown) {
      data.setErrorMessage(
        resolveErrorMessage(err, "Failed to update platform settings"),
      );
    } finally {
      data.setIsDispatching(false);
    }
  };

  const handleStartManualRound = () => {
    runDispatch(
      () => startImprovementRound(),
      "Failed to start improvement round",
    );
  };

  const handleStartAutoMode = (
    targetRounds: number,
    allowAutoRecipe: boolean,
  ) => {
    runDispatch(
      () => startAutoImprovement(targetRounds, allowAutoRecipe),
      "Failed to start Auto Mode improvement session",
    );
  };

  const handleApproveProposal = (roundId: string) => {
    runDispatch(
      () => approveImprovementProposal(roundId),
      "Failed to approve improver proposal",
    );
  };

  const handleRejectProposal = (roundId: string, reason: string) => {
    runDispatch(
      () => rejectImprovementProposal(roundId, reason),
      "Failed to reject improver proposal",
    );
  };

  const handleStopRound = (roundId: string) => {
    runDispatch(
      () => stopImprovementRound(roundId),
      "Failed to stop improvement round",
    );
  };

  return {
    runDispatch,
    handleRespondInbox,
    handleStartEvaluation,
    handleRollbackConfig,
    handleSaveSettings,
    handleStartManualRound,
    handleStartAutoMode,
    handleApproveProposal,
    handleRejectProposal,
    handleStopRound,
  };
}

export function App() {
  const [activeTab, setActiveTab] = useState<ActiveTab>("workspace");
  const [checkedIds, setCheckedIds] = useState<string[]>([]);
  const { themePref, setThemePref, effectiveTheme } = useThemePreference();
  const auth = useHandlerAuth();
  const isSignedIn = Boolean(auth.session && auth.currentHandler);
  const data = useDashboardData(isSignedIn);
  const actions = useDashboardActions(data, auth.currentHandler);

  const activeConfig = useMemo(() => {
    const found = data.configVersions.find((v) => v.is_current);
    return found ?? data.configVersions.at(0) ?? null;
  }, [data.configVersions]);

  const claimsById = useMemo(
    () => Object.fromEntries(data.claims.map((c) => [c.claim_id, c])),
    [data.claims],
  );
  const pendingInboxCount = useMemo(
    () => data.inboxItems.filter((i) => i.status === "pending").length,
    [data.inboxItems],
  );
  const pendingProposalCount = useMemo(
    () =>
      data.improvementRounds.filter(
        (r) => r.status === "waiting_approval" && r.pending_proposal !== null,
      ).length,
    [data.improvementRounds],
  );

  if (!auth.authReady || (auth.session && !auth.currentHandler)) {
    return (
      <div className="login-shell">
        <section className="panel login-card" aria-label="Loading session">
          <h1 className="brand-title">UnderCover</h1>
          <p className="brand-subtitle">Verifying handler sign-in...</p>
        </section>
      </div>
    );
  }

  if (!isSignedIn) {
    return (
      <LoginView
        errorMessage={auth.authError}
        isSubmitting={auth.isSigningIn}
        onSignIn={auth.handleSignIn}
      />
    );
  }

  const inspectClaim = (claimId: string) => {
    data.selectClaim(claimId);
    setActiveTab("workspace");
  };

  return (
    <div className="app-shell">
      <Topbar
        activeTab={activeTab}
        effectiveTheme={effectiveTheme}
        pendingInboxCount={pendingInboxCount}
        pendingProposalCount={pendingProposalCount}
        currentHandler={auth.currentHandler}
        activeConfig={activeConfig}
        onSelectTab={setActiveTab}
        onSignOut={auth.handleSignOut}
        onToggleTheme={() => {
          setThemePref(effectiveTheme === "light" ? "dark" : "light");
        }}
      />

      {data.errorMessage ? (
        <div role="alert" className="error-banner">
          {data.errorMessage}
        </div>
      ) : null}

      <main>
        {activeTab === "workspace" ? (
          <WorkspaceView
            data={data}
            checkedIds={checkedIds}
            activeHandler={auth.currentHandler}
            onSetCheckedIds={setCheckedIds}
            onRunDispatch={actions.runDispatch}
            onRespondInbox={actions.handleRespondInbox}
            onInspectClaim={inspectClaim}
            onOpenPayouts={() => {
              setActiveTab("payouts");
            }}
            onBackToScoreboard={() => {
              setActiveTab("scoreboard");
            }}
          />
        ) : null}

        {activeTab === "inbox" ? (
          <HandlerInbox
            items={data.inboxItems}
            claimsById={claimsById}
            activeHandler={auth.currentHandler}
            onRespond={actions.handleRespondInbox}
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
            onStartEvaluation={actions.handleStartEvaluation}
            onInspectEvalClaim={inspectClaim}
          />
        ) : null}

        {activeTab === "improvement" ? (
          <ImprovementView
            rounds={data.improvementRounds}
            activeAutoSession={data.activeAutoSession}
            configVersions={data.configVersions}
            recipes={data.recipeVersions}
            settings={data.platformSettings}
            currentHandler={auth.currentHandler}
            isBusy={data.isDispatching}
            onStartManualRound={actions.handleStartManualRound}
            onStartAutoMode={actions.handleStartAutoMode}
            onApproveProposal={actions.handleApproveProposal}
            onRejectProposal={actions.handleRejectProposal}
            onStopRound={actions.handleStopRound}
          />
        ) : null}

        {activeTab === "configuration" ? (
          <ConfigurationView
            versions={data.configVersions}
            rollbacks={data.configRollbacks}
            currentHandler={auth.currentHandler}
            policyWording={data.wording}
            claimsManual={data.manual}
            isBusy={data.isDispatching}
            onRollback={actions.handleRollbackConfig}
          />
        ) : null}

        {activeTab === "settings" ? (
          <SettingsView
            settings={data.platformSettings}
            allowedModels={data.allowedModels}
            currentHandler={auth.currentHandler}
            themePreference={themePref}
            isBusy={data.isDispatching}
            onSaveSettings={actions.handleSaveSettings}
            onChangeTheme={setThemePref}
          />
        ) : null}
      </main>
    </div>
  );
}
