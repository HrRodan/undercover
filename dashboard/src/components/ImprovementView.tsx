import { useState } from "react";
import type {
  AutoImprovementSessionDetail,
  ConfigVersionDetail,
  HandlerDetail,
  ImprovementRoundDetail,
  PlatformSettingsDetail,
  RecipeVersionDetail,
} from "../types";
import {
  ActiveRoundProgressCard,
  PendingProposalCard,
} from "./ImprovementActiveCards";
import {
  RecipeVersionsSection,
  RoundsHistoryTable,
} from "./ImprovementSections";
import { VersionScoresChart } from "./VersionScoresChart";

export interface ImprovementViewProps {
  rounds: ImprovementRoundDetail[];
  activeAutoSession: AutoImprovementSessionDetail | null;
  configVersions: ConfigVersionDetail[];
  recipes: RecipeVersionDetail[];
  settings: PlatformSettingsDetail | null;
  currentHandler: HandlerDetail | null;
  isBusy: boolean;
  onStartManualRound: () => void;
  onStartAutoMode: (targetRounds: number, allowAutoRecipe: boolean) => void;
  onApproveProposal: (roundId: string) => void;
  onRejectProposal: (roundId: string, reason: string) => void;
  onStopRound: (roundId: string) => void;
}

function ImprovementLauncherBody({
  mode,
  canManage,
  disabled,
  roundLimit,
  autoRounds,
  allowAutoRecipe,
  onChangeAutoRounds,
  onChangeAllowRecipe,
  onStartManualRound,
  onStartAutoMode,
}: Readonly<{
  mode: "manual" | "auto";
  canManage: boolean;
  disabled: boolean;
  roundLimit: number;
  autoRounds: number;
  allowAutoRecipe: boolean;
  onChangeAutoRounds: (val: number) => void;
  onChangeAllowRecipe: (val: boolean) => void;
  onStartManualRound: () => void;
  onStartAutoMode: (targetRounds: number, allowAutoRecipe: boolean) => void;
}>) {
  if (!canManage) {
    return (
      <p className="accent-callout">
        Read-only view. Only senior handlers authorized to approve over-limit
        payouts may start, approve, or stop improvement rounds.
      </p>
    );
  }
  if (mode === "manual") {
    return (
      <div className="launcher-row">
        <p className="brand-subtitle">
          Runs one round: baselines vCurrent if needed, diagnoses evaluation-set
          failures, pauses for your diff review, then evaluates and gates on the
          held-out set (max ${roundLimit.toFixed(2)}).
        </p>
        <button
          type="button"
          className="btn-primary"
          disabled={disabled}
          onClick={onStartManualRound}
        >
          Start Improvement Round
        </button>
      </div>
    );
  }

  const estMaxAutoSpend = roundLimit * autoRounds;
  return (
    <div className="auto-launcher-grid">
      <div className="eval-control-group">
        <label htmlFor="auto-rounds-input" className="meta-label">
          Rounds (1–10)
        </label>
        <input
          id="auto-rounds-input"
          type="number"
          min={1}
          max={10}
          className="concurrency-input mono-num"
          value={autoRounds}
          disabled={disabled}
          onChange={(e) => {
            const parsed = Number(e.target.value);
            if (!Number.isNaN(parsed)) {
              onChangeAutoRounds(Math.max(1, Math.min(10, parsed)));
            }
          }}
        />
      </div>

      <label className="auto-recipe-checkbox">
        <input
          type="checkbox"
          checked={allowAutoRecipe}
          disabled={disabled}
          onChange={(e) => {
            onChangeAllowRecipe(e.target.checked);
          }}
        />
        <span>Auto-approve recipe updates</span>
      </label>

      <div className="auto-budget-note mono-num">
        Max estimated spend: ${estMaxAutoSpend.toFixed(2)} ({String(autoRounds)}{" "}
        × ${roundLimit.toFixed(2)}/round)
      </div>

      <button
        type="button"
        className="btn-primary"
        disabled={disabled}
        onClick={() => {
          onStartAutoMode(autoRounds, allowAutoRecipe);
        }}
      >
        Start Auto Mode ({String(autoRounds)} Rounds)
      </button>
    </div>
  );
}

function deriveRoundViewState(
  rounds: ImprovementRoundDetail[],
  activeAutoSession: AutoImprovementSessionDetail | null,
) {
  const openRound =
    rounds.find(
      (r) => r.status === "running" || r.status === "waiting_approval",
    ) ?? null;
  const latestRound = openRound ?? rounds.at(0) ?? null;
  const hasOpenWork =
    Boolean(openRound) || activeAutoSession?.status === "running";
  const showProgressCard = Boolean(
    latestRound && (openRound !== null || activeAutoSession !== null),
  );
  return { openRound, latestRound, hasOpenWork, showProgressCard };
}

export function ImprovementView({
  rounds,
  activeAutoSession,
  configVersions,
  recipes,
  settings,
  currentHandler,
  isBusy,
  onStartManualRound,
  onStartAutoMode,
  onApproveProposal,
  onRejectProposal,
  onStopRound,
}: Readonly<ImprovementViewProps>) {
  const [mode, setMode] = useState<"manual" | "auto">("manual");
  const [autoRounds, setAutoRounds] = useState<number>(
    settings?.default_auto_rounds ?? 3,
  );
  const [allowAutoRecipe, setAllowAutoRecipe] = useState<boolean>(false);

  const canManage = Boolean(currentHandler?.can_approve_over_limit);
  const roundLimit = settings?.round_spending_limit_usd ?? 0.5;
  const viewState = deriveRoundViewState(rounds, activeAutoSession);

  return (
    <div className="improvement-stage">
      <div className="detail-stack">
        <section className="panel" aria-label="Improvement Controls">
          <div className="panel-header">
            <div>
              <h2>Self-Improvement</h2>
              <p className="brand-subtitle">
                Run controlled improvement rounds on the Claim Agent with
                deterministic held-out gating and spending caps.
              </p>
            </div>
            <div
              className="mode-toggle"
              role="group"
              aria-label="Improvement mode"
            >
              <button
                type="button"
                className={`diff-tab-btn ${mode === "manual" ? "active" : ""}`}
                onClick={() => {
                  setMode("manual");
                }}
              >
                Interactive HITL
              </button>
              <button
                type="button"
                className={`diff-tab-btn ${mode === "auto" ? "active" : ""}`}
                onClick={() => {
                  setMode("auto");
                }}
              >
                Auto Mode
              </button>
            </div>
          </div>

          <ImprovementLauncherBody
            mode={mode}
            canManage={canManage}
            disabled={isBusy || viewState.hasOpenWork}
            roundLimit={roundLimit}
            autoRounds={autoRounds}
            allowAutoRecipe={allowAutoRecipe}
            onChangeAutoRounds={setAutoRounds}
            onChangeAllowRecipe={setAllowAutoRecipe}
            onStartManualRound={onStartManualRound}
            onStartAutoMode={onStartAutoMode}
          />
        </section>

        {viewState.showProgressCard ? (
          <ActiveRoundProgressCard
            round={viewState.latestRound}
            autoSession={activeAutoSession}
            canManage={canManage}
            isBusy={isBusy}
            onStopRound={onStopRound}
          />
        ) : null}

        {viewState.openRound?.pending_proposal ? (
          <PendingProposalCard
            round={viewState.openRound}
            proposal={viewState.openRound.pending_proposal}
            currentHandler={currentHandler}
            isBusy={isBusy}
            onApprove={onApproveProposal}
            onReject={onRejectProposal}
          />
        ) : null}

        <VersionScoresChart versions={configVersions} settings={settings} />

        <RoundsHistoryTable rounds={rounds} />

        <RecipeVersionsSection recipes={recipes} />
      </div>
    </div>
  );
}
