import { useEffect, useMemo, useState } from "react";
import {
  fetchCurrentHandler,
  resetAllClaims,
  resetSelectedClaims,
  resetSingleClaim,
  respondToInboxItem,
  startDispatch,
  startEvaluation,
  stopAllClaims,
  triggerClaimAgent,
  triggerSelectedClaims,
} from "./api";
import { ClaimDetail } from "./components/ClaimDetail";
import { ClaimsQueue } from "./components/ClaimsQueue";
import { DispatchPanel } from "./components/DispatchPanel";
import { HandlerInbox } from "./components/HandlerInbox";
import { InstructionsView } from "./components/InstructionsView";
import { LoginView } from "./components/LoginView";
import { OverviewMetrics } from "./components/OverviewMetrics";
import { PayoutsView } from "./components/PayoutsView";
import { ScoreboardView } from "./components/ScoreboardView";
import { type ActiveTab, Topbar } from "./components/Topbar";
import {
  type AuthSession,
  getCurrentSession,
  onAuthStateChange,
  signInWithPassword,
  signOut,
} from "./supabase";
import type {
  AgentStatusResponse,
  EvalDatasetName,
  HandlerDetail,
  InboxAction,
} from "./types";
import { useDashboardData } from "./useDashboardData";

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

function useHandlerAuth() {
  const [session, setSession] = useState<AuthSession | null>(null);
  const [currentHandler, setCurrentHandler] = useState<HandlerDetail | null>(
    null,
  );
  const [authReady, setAuthReady] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);
  const [isSigningIn, setIsSigningIn] = useState(false);

  useEffect(() => {
    let active = true;
    void getCurrentSession()
      .then((initial) => {
        if (active) {
          setSession(initial);
          setAuthReady(true);
        }
      })
      .catch(() => {
        if (active) setAuthReady(true);
      });

    const unsubscribe = onAuthStateChange((nextSession) => {
      if (!active) return;
      setSession(nextSession);
      if (!nextSession) {
        setCurrentHandler(null);
      }
    });
    return () => {
      active = false;
      unsubscribe();
    };
  }, []);

  useEffect(() => {
    if (!session) return;
    let cancelled = false;
    void fetchCurrentHandler()
      .then((profile) => {
        if (!cancelled) {
          setCurrentHandler(profile);
          setAuthError(null);
        }
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        setAuthError(
          resolveErrorMessage(
            err,
            "Your account could not be verified as a claims handler.",
          ),
        );
        void signOut().then(() => {
          if (!cancelled) {
            setSession(null);
            setCurrentHandler(null);
          }
        });
      });
    return () => {
      cancelled = true;
    };
  }, [session]);

  const handleSignIn = (email: string, password: string) => {
    setIsSigningIn(true);
    setAuthError(null);
    void signInWithPassword(email, password)
      .then((nextSession) => {
        setSession(nextSession);
      })
      .catch((err: unknown) => {
        setAuthError(
          resolveErrorMessage(err, "Sign-in failed. Check your credentials."),
        );
      })
      .finally(() => {
        setIsSigningIn(false);
      });
  };

  const handleSignOut = () => {
    void signOut().finally(() => {
      setSession(null);
      setCurrentHandler(null);
      setAuthError(null);
    });
  };

  const activeHandler = session ? currentHandler : null;

  return {
    session,
    currentHandler: activeHandler,
    authReady,
    authError,
    isSigningIn,
    handleSignIn,
    handleSignOut,
  };
}

export function App() {
  const [activeTab, setActiveTab] = useState<ActiveTab>("workspace");
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [checkedIds, setCheckedIds] = useState<string[]>([]);
  const auth = useHandlerAuth();
  const isSignedIn = Boolean(auth.session && auth.currentHandler);
  const data = useDashboardData(isSignedIn);

  const claimsById = useMemo(
    () => Object.fromEntries(data.claims.map((c) => [c.claim_id, c])),
    [data.claims],
  );

  const pendingInboxCount = useMemo(
    () => data.inboxItems.filter((i) => i.status === "pending").length,
    [data.inboxItems],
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
    if (!auth.currentHandler) return;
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
      await startEvaluation(dataset, tinyOnly, concurrency);
    }, "Failed to start evaluation");
  };

  return (
    <div className="app-shell">
      <Topbar
        activeTab={activeTab}
        theme={theme}
        pendingInboxCount={pendingInboxCount}
        currentHandler={auth.currentHandler}
        onSelectTab={setActiveTab}
        onSignOut={auth.handleSignOut}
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

      <main>
        {activeTab === "workspace" ? (
          <WorkspaceView
            data={data}
            checkedIds={checkedIds}
            activeHandler={auth.currentHandler}
            onSetCheckedIds={setCheckedIds}
            onRunDispatch={runDispatch}
            onRespondInbox={handleRespondInbox}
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
