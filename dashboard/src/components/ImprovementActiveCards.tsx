import { useState } from "react";
import { formatCostUsd } from "../api";
import type {
  AutoImprovementSessionDetail,
  HandlerDetail,
  ImprovementProposalDetail,
  ImprovementRoundDetail,
} from "../types";
import { ConfirmDialog } from "./ConfirmDialog";
import { DiffView } from "./DiffView";
import { type BadgeVariant, SemanticBadge } from "./StatusBadge";

const STAGE_STEPS = [
  { id: "baseline", label: "Baseline" },
  { id: "analyzing", label: "Analyzing" },
  { id: "waiting_config_approval", label: "Config Review" },
  { id: "evaluating", label: "Evaluating" },
  { id: "verdict", label: "Verdict" },
  { id: "waiting_recipe_approval", label: "Recipe Review" },
  { id: "completed", label: "Done" },
] as const;

function formatRoundStatus(status: string): string {
  if (status === "waiting_approval") return "Awaiting approval";
  return status.charAt(0).toUpperCase() + status.slice(1).replace("_", " ");
}

function roundStatusVariant(status: string): BadgeVariant {
  if (status === "completed") return "emerald";
  if (status === "running") return "cyan";
  if (status === "waiting_approval" || status === "stopped") return "amber";
  return "rose";
}

function stageIndex(stage: string): number {
  const idx = STAGE_STEPS.findIndex((s) => s.id === stage);
  return idx >= 0 ? idx : 0;
}

function computeProgressTitle(
  round: ImprovementRoundDetail | null,
  autoSession: AutoImprovementSessionDetail | null,
): string {
  if (autoSession?.status === "running") {
    const activeNum = Math.min(
      autoSession.completed_rounds + 1,
      autoSession.target_rounds,
    );
    return `Auto Mode — Round ${String(activeNum)} of ${String(autoSession.target_rounds)}`;
  }
  const num = round ? String(round.round_number) : "1";
  const id = round ? round.round_id : "";
  return `Round ${num} — ${id}`;
}

function RoundStagesAndSpend({
  round,
}: Readonly<{ round: ImprovementRoundDetail }>) {
  const limit = round.settings_snapshot.round_spending_limit_usd;
  const spent = round.total_cost_usd;
  const spendPct = Math.min(100, limit > 0 ? (spent / limit) * 100 : 0);
  const currentIdx = stageIndex(round.stage);

  return (
    <div className="detail-stack">
      <ol className="stage-stepper" aria-label="Round stages">
        {STAGE_STEPS.map((step, idx) => {
          let stateClass = "stage-pending";
          if (round.stage === step.id && round.status !== "completed") {
            stateClass = "stage-current";
          } else if (idx < currentIdx || round.status === "completed") {
            stateClass = "stage-done";
          }
          return (
            <li key={step.id} className={`stage-step ${stateClass}`}>
              <span className="stage-step-dot" />
              <span>{step.label}</span>
            </li>
          );
        })}
      </ol>

      <div className="spend-bar-row">
        <div className="spend-bar-labels">
          <span className="meta-label">Round Spend vs. Limit</span>
          <span className="mono-num">
            {formatCostUsd(spent)} / ${limit.toFixed(2)} (Improver{" "}
            {formatCostUsd(round.improver_cost_usd)} · Evals{" "}
            {formatCostUsd(round.eval_cost_usd)} · Judge{" "}
            {formatCostUsd(round.judge_cost_usd)})
          </span>
        </div>
        <div
          className="spend-bar-track"
          role="progressbar"
          aria-valuenow={Math.round(spendPct)}
          aria-valuemin={0}
          aria-valuemax={100}
        >
          <div
            className="spend-bar-fill"
            style={{ width: `${spendPct.toFixed(1)}%` }}
          />
        </div>
      </div>
    </div>
  );
}

function resolveStageDetail(round: ImprovementRoundDetail | null): string {
  const detail = round?.stage_detail.trim();
  return detail && detail.length > 0
    ? detail
    : "Initializing improvement round...";
}

function isRoundOpen(
  round: ImprovementRoundDetail | null,
  isAutoRunning: boolean,
): boolean {
  if (isAutoRunning) return true;
  return round?.status === "running" || round?.status === "waiting_approval";
}

export function ActiveRoundProgressCard({
  round,
  autoSession,
  canManage,
  isBusy,
  onStopRound,
}: Readonly<{
  round: ImprovementRoundDetail | null;
  autoSession: AutoImprovementSessionDetail | null;
  canManage: boolean;
  isBusy: boolean;
  onStopRound: (roundId: string) => void;
}>) {
  const [confirmStop, setConfirmStop] = useState(false);
  if (!round && !autoSession) return null;

  const isAutoRunning = autoSession?.status === "running";
  const showStop =
    isRoundOpen(round, isAutoRunning) && Boolean(round) && canManage;

  return (
    <section className="panel" aria-label="Active Improvement Status">
      <div className="panel-header">
        <div>
          <h3>{computeProgressTitle(round, autoSession)}</h3>
          <p className="brand-subtitle">{resolveStageDetail(round)}</p>
        </div>
        <div className="inline-actions">
          {round ? (
            <SemanticBadge
              label={formatRoundStatus(round.status)}
              variant={roundStatusVariant(round.status)}
            />
          ) : null}
          {showStop ? (
            <button
              type="button"
              className="btn-rose"
              disabled={isBusy}
              onClick={() => {
                setConfirmStop(true);
              }}
            >
              {isAutoRunning ? "Stop Auto Run" : "Stop Round"}
            </button>
          ) : null}
        </div>
      </div>

      {round ? <RoundStagesAndSpend round={round} /> : null}

      <ConfirmDialog
        open={confirmStop && round !== null}
        title={
          isAutoRunning ? "Stop Auto Mode Session" : "Stop Improvement Round"
        }
        description="Stopping cancels any in-flight evaluation and rolls back any unverified candidate version. Completed verdicts remain untouched."
        confirmLabel="Confirm Stop"
        confirmVariant="rose"
        onCancel={() => {
          setConfirmStop(false);
        }}
        onConfirm={() => {
          if (round) onStopRound(round.round_id);
          setConfirmStop(false);
        }}
      />
    </section>
  );
}

function ConfigMetaStrip({
  proposal,
}: Readonly<{ proposal: ImprovementProposalDetail }>) {
  const modelChanged = proposal.base_model !== proposal.proposed_model;
  const effortChanged =
    proposal.base_reasoning_effort !== proposal.proposed_reasoning_effort;
  const modelText = modelChanged
    ? `${proposal.base_model ?? "—"} -> ${proposal.proposed_model ?? "—"}`
    : (proposal.base_model ?? "—");
  const effortText = effortChanged
    ? `${proposal.base_reasoning_effort ?? "—"} -> ${proposal.proposed_reasoning_effort ?? "—"}`
    : (proposal.base_reasoning_effort ?? "—");

  return (
    <div className="diff-meta-strip">
      <span className="diff-meta-pill">
        Model: <strong className="mono-num">{modelText}</strong>
      </span>
      <span className="diff-meta-pill">
        Reasoning: <strong className="mono-num">{effortText}</strong>
      </span>
    </div>
  );
}

export function PendingProposalCard({
  round,
  proposal,
  currentHandler,
  isBusy,
  onApprove,
  onReject,
}: Readonly<{
  round: ImprovementRoundDetail;
  proposal: ImprovementProposalDetail;
  currentHandler: HandlerDetail | null;
  isBusy: boolean;
  onApprove: (roundId: string) => void;
  onReject: (roundId: string, reason: string) => void;
}>) {
  const [rejectReason, setRejectReason] = useState("");
  const [confirmApprove, setConfirmApprove] = useState(false);
  const canManage = Boolean(currentHandler?.can_approve_over_limit);
  const isConfig = proposal.kind === "config";

  return (
    <section
      className="panel pending-proposal-panel"
      aria-label="Pending Improver Proposal"
    >
      <div className="panel-header">
        <div>
          <h3>
            Review Proposed{" "}
            {isConfig ? "Claim Agent Configuration" : "Improver Recipe"}
          </h3>
          <p className="brand-subtitle">
            Round {String(round.round_number)} · Nothing is saved or evaluated
            until a senior handler approves.
          </p>
        </div>
        <SemanticBadge label="Awaiting Approval" variant="amber" />
      </div>

      <div className="detail-stack">
        <div className="proposal-reason-box">
          <span className="meta-label">Improver Rationale</span>
          <p>{proposal.reason}</p>
        </div>

        {isConfig ? <ConfigMetaStrip proposal={proposal} /> : null}

        <DiffView
          diff={proposal.diff}
          title={
            isConfig
              ? `Active v${String(round.base_version)} → Proposed Candidate`
              : `Recipe v${String(round.recipe_version)} → Proposed Recipe`
          }
        />

        {canManage ? (
          <div className="proposal-actions-grid">
            <div className="proposal-approve-box">
              <button
                type="button"
                className="btn-primary"
                disabled={isBusy}
                onClick={() => {
                  setConfirmApprove(true);
                }}
              >
                Approve Proposal
              </button>
            </div>
            <div className="proposal-reject-box">
              <label htmlFor="proposal-reject-reason" className="meta-label">
                Reject with feedback (sent directly to the Improver)
              </label>
              <div className="inline-actions">
                <input
                  id="proposal-reject-reason"
                  type="text"
                  className="text-input"
                  placeholder="Explain why this change should be revised..."
                  value={rejectReason}
                  disabled={isBusy}
                  onChange={(e) => {
                    setRejectReason(e.target.value);
                  }}
                />
                <button
                  type="button"
                  className="btn-rose"
                  disabled={isBusy || rejectReason.trim().length === 0}
                  onClick={() => {
                    onReject(round.round_id, rejectReason.trim());
                    setRejectReason("");
                  }}
                >
                  Reject
                </button>
              </div>
            </div>
          </div>
        ) : (
          <p className="accent-callout">
            Read-only view. Only senior handlers authorized to approve
            over-limit payouts may approve or reject improver proposals.
          </p>
        )}
      </div>

      <ConfirmDialog
        open={confirmApprove}
        title={
          isConfig ? "Approve Candidate Configuration" : "Approve Recipe Update"
        }
        description={
          isConfig
            ? "Approving saves this configuration as a new candidate version and triggers 3 whole-set evaluations (1 eval + 2 held-out)."
            : "Approving saves this updated recipe for future improvement rounds."
        }
        confirmLabel="Approve & Resume"
        confirmVariant="emerald"
        onCancel={() => {
          setConfirmApprove(false);
        }}
        onConfirm={() => {
          onApprove(round.round_id);
          setConfirmApprove(false);
        }}
      />
    </section>
  );
}
