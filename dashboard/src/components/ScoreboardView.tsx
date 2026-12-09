import { useState } from "react";
import {
  formatCostUsd,
  formatDuration,
  formatInt,
  formatPercent,
  formatTimestamp,
  formatUsd,
} from "../api";
import type {
  AgentRunDetail,
  AgentRunSummary,
  EvalDatasetName,
  RunClaimDetail,
} from "../types";
import { type BadgeVariant, DecisionBadge, SemanticBadge } from "./StatusBadge";

export interface ScoreboardViewProps {
  evaluations: AgentRunSummary[];
  selectedEvaluation: AgentRunDetail | null;
  isDispatching: boolean;
  onSelectEvaluation: (runId: string) => void;
  onStartEvaluation: (
    dataset: EvalDatasetName,
    tinyOnly: boolean,
    concurrency: number,
  ) => void;
  onInspectEvalClaim: (claimId: string) => void;
}

const DATASET_LABELS: Record<string, string> = {
  eval: "Evaluation Set",
  held_out: "Held-Out Set",
  harder: "Hard Set",
  even_harder: "Complex Set",
};

function formatStatusLabel(status: string): string {
  if (!status) return "Unknown";
  return status.charAt(0).toUpperCase() + status.slice(1).replace("_", " ");
}

function evalStatusVariant(status: string): BadgeVariant {
  if (status === "completed") return "emerald";
  if (status === "running") return "cyan";
  if (status === "stopped") return "amber";
  return "rose";
}

function gradeBadgeVariant(letter: string | null | undefined): BadgeVariant {
  if (letter === "A" || letter === "B") return "emerald";
  if (letter === "C") return "amber";
  if (letter === "F") return "rose";
  return "indigo";
}

function formatGradeCell(
  grade: number | null | undefined,
  letter: string | null | undefined,
): { label: string; variant: BadgeVariant } {
  if (grade === null || grade === undefined) {
    return { label: "Not graded", variant: "indigo" };
  }
  const prefix = letter ? `${letter} · ` : "";
  return {
    label: `${prefix}${grade.toFixed(2)}`,
    variant: gradeBadgeVariant(letter),
  };
}

function formatJudgeCheck(prob: number | null | undefined): string {
  if (prob === null || prob === undefined) return "—";
  return prob >= 0.5 ? "Yes" : "No";
}

function mistakeBadge(claim: RunClaimDetail): {
  label: string;
  variant: BadgeVariant;
} {
  if (claim.is_right === true) {
    return { label: "Match", variant: "emerald" };
  }
  switch (claim.mistake_type) {
    case "wrongful_decline":
      return { label: "Wrongful decline", variant: "rose" };
    case "wrongful_payment":
      return { label: "Wrongful approval", variant: "rose" };
    case "wrong_payout":
      return { label: "Wrong payout", variant: "amber" };
    case "needless_referral":
      return { label: "Needless referral", variant: "amber" };
    default:
      return { label: claim.status, variant: "indigo" };
  }
}

function EvaluationLauncher({
  isDispatching,
  onStartEvaluation,
}: Readonly<{
  isDispatching: boolean;
  onStartEvaluation: (
    dataset: EvalDatasetName,
    tinyOnly: boolean,
    concurrency: number,
  ) => void;
}>) {
  const [dataset, setDataset] = useState<EvalDatasetName>("eval");
  const [subset, setSubset] = useState<"full" | "tiny">("tiny");
  const [concurrency, setConcurrency] = useState<number>(5);

  return (
    <div className="eval-launcher" role="region" aria-label="Start Evaluation">
      <div className="eval-control-group">
        <label htmlFor="eval-dataset-select" className="meta-label">
          Dataset
        </label>
        <select
          id="eval-dataset-select"
          className="handler-select"
          aria-label="Evaluation dataset"
          value={dataset}
          disabled={isDispatching}
          onChange={(e) => {
            setDataset(e.target.value as EvalDatasetName);
          }}
        >
          <option value="eval">Evaluation Set</option>
          <option value="held_out">Held-Out Set</option>
          <option value="harder">Hard Set</option>
          <option value="even_harder">Complex Set</option>
        </select>
      </div>

      <div className="eval-control-group">
        <label htmlFor="eval-subset-select" className="meta-label">
          Claims to evaluate
        </label>
        <select
          id="eval-subset-select"
          className="handler-select"
          aria-label="Claims to evaluate"
          value={subset}
          disabled={isDispatching}
          onChange={(e) => {
            setSubset(e.target.value as "full" | "tiny");
          }}
        >
          <option value="full">All 25 claims</option>
          <option value="tiny">Tiny sample (5 claims)</option>
        </select>
      </div>

      <div className="eval-control-group">
        <label htmlFor="eval-concurrency-input" className="meta-label">
          Parallel agents (1–25)
        </label>
        <input
          id="eval-concurrency-input"
          type="number"
          min={1}
          max={25}
          className="concurrency-input mono-num"
          aria-label="Parallel agents for evaluation"
          title="Maximum number of evaluation claims processed simultaneously"
          value={concurrency}
          disabled={isDispatching}
          onChange={(e) => {
            const parsed = Number(e.target.value);
            if (!Number.isNaN(parsed)) {
              setConcurrency(Math.max(1, Math.min(25, parsed)));
            }
          }}
        />
      </div>

      <button
        type="button"
        className="btn-primary eval-start-btn"
        disabled={isDispatching}
        onClick={() => {
          onStartEvaluation(dataset, subset === "tiny", concurrency);
        }}
      >
        Start Evaluation
      </button>
    </div>
  );
}

function EvaluationClaimsDetail({
  evaluation,
  onInspectEvalClaim,
}: Readonly<{
  evaluation: AgentRunDetail;
  onInspectEvalClaim: (claimId: string) => void;
}>) {
  const missCount = evaluation.claims.filter(
    (c) => c.is_right === false,
  ).length;
  let missLabel = "All exact";
  if (missCount === 1) {
    missLabel = "1 miss";
  } else if (missCount > 1) {
    missLabel = `${String(missCount)} misses`;
  }

  return (
    <section
      className="panel"
      aria-label={`Evaluation ${evaluation.run_id} Claims`}
    >
      <div className="panel-header">
        <div>
          <h3>
            Claim Breakdown —{" "}
            <span className="mono-num">{evaluation.run_id}</span>
          </h3>
          <p className="brand-subtitle mono-num">
            {String(evaluation.claim_count - missCount)}/
            {String(evaluation.claim_count)} exact ·{" "}
            {formatInt(evaluation.total_tokens)} tokens · Agent cost{" "}
            {formatCostUsd(evaluation.total_cost_usd)} · Judge cost{" "}
            {formatCostUsd(evaluation.judge_cost_usd ?? 0)} · Max claim time{" "}
            {formatDuration(evaluation.max_claim_duration_seconds)}
          </p>
        </div>
        <SemanticBadge
          label={missLabel}
          variant={missCount === 0 ? "emerald" : "rose"}
        />
      </div>

      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">Claim Copy</th>
              <th scope="col">Source</th>
              <th scope="col">Handler</th>
              <th scope="col" className="amount-cell">
                Handler Payout
              </th>
              <th scope="col">Agent</th>
              <th scope="col" className="amount-cell">
                Agent Payout
              </th>
              <th scope="col">Result</th>
              <th scope="col">Grade</th>
              <th scope="col">Same Grounds</th>
              <th scope="col">Same Section</th>
              <th scope="col" className="amount-cell">
                Mistake Cost
              </th>
              <th scope="col" className="amount-cell">
                Model Cost
              </th>
              <th scope="col" className="amount-cell">
                Time
              </th>
            </tr>
          </thead>
          <tbody>
            {evaluation.claims.map((row) => {
              const badge = mistakeBadge(row);
              const gradeBadge = formatGradeCell(
                row.judge_grade,
                row.judge_letter,
              );
              const isMiss = row.is_right === false;
              return (
                <tr
                  key={row.claim_id}
                  className={isMiss ? "eval-miss-row" : ""}
                >
                  <td>
                    <button
                      type="button"
                      className="claim-select-btn"
                      onClick={() => {
                        onInspectEvalClaim(row.claim_id);
                      }}
                    >
                      {row.claim_id}
                    </button>
                  </td>
                  <td className="mono-num">{row.source_claim_id ?? "—"}</td>
                  <td>
                    <DecisionBadge decision={row.handler_decision} />
                  </td>
                  <td className="amount-cell">
                    {row.handler_payout !== null
                      ? formatUsd(row.handler_payout)
                      : "—"}
                  </td>
                  <td>
                    <DecisionBadge decision={row.decision} />
                  </td>
                  <td className="amount-cell">
                    {row.payout !== null ? formatUsd(row.payout) : "—"}
                  </td>
                  <td>
                    <SemanticBadge
                      label={badge.label}
                      variant={badge.variant}
                    />
                  </td>
                  <td>
                    <SemanticBadge
                      label={gradeBadge.label}
                      variant={gradeBadge.variant}
                    />
                  </td>
                  <td>{formatJudgeCheck(row.judge_same_grounds)}</td>
                  <td>{formatJudgeCheck(row.judge_same_section)}</td>
                  <td className="amount-cell">
                    {row.mistake_cost !== null
                      ? formatUsd(row.mistake_cost)
                      : "—"}
                  </td>
                  <td className="amount-cell">{formatCostUsd(row.cost_usd)}</td>
                  <td className="amount-cell">
                    {formatDuration(row.work_duration_seconds)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function ScoreboardView({
  evaluations,
  selectedEvaluation,
  isDispatching,
  onSelectEvaluation,
  onStartEvaluation,
  onInspectEvalClaim,
}: Readonly<ScoreboardViewProps>) {
  return (
    <div className="scoreboard-stage">
      <div className="detail-stack">
        <section className="panel" aria-label="Evaluation Scoreboard">
          <div className="panel-header">
            <div>
              <h2>Scoreboard</h2>
              <p className="brand-subtitle">
                Run isolated evaluations on labeled claim copies without
                changing the operational queue.
              </p>
            </div>
            <EvaluationLauncher
              isDispatching={isDispatching}
              onStartEvaluation={onStartEvaluation}
            />
          </div>

          {evaluations.length === 0 ? (
            <p className="accent-callout">
              No evaluations recorded yet. Choose a dataset and start an
              evaluation above.
            </p>
          ) : (
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">Evaluation</th>
                    <th scope="col">Version</th>
                    <th scope="col">Dataset</th>
                    <th scope="col">Status</th>
                    <th scope="col" className="amount-cell">
                      Parallel
                    </th>
                    <th scope="col">Model / Effort</th>
                    <th scope="col" className="amount-cell">
                      Dec. Acc.
                    </th>
                    <th scope="col" className="amount-cell">
                      Accuracy
                    </th>
                    <th scope="col" className="amount-cell">
                      Avg Grade
                    </th>
                    <th scope="col" className="amount-cell">
                      Mistake $
                    </th>
                    <th scope="col" className="amount-cell">
                      Straight-Through
                    </th>
                    <th scope="col" className="amount-cell">
                      Cost / Claim
                    </th>
                    <th scope="col" className="amount-cell">
                      Judge $
                    </th>
                    <th scope="col" className="amount-cell">
                      Time / Claim
                    </th>
                    <th scope="col" className="amount-cell">
                      Run Time
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {evaluations.map((ev) => {
                    const isSelected = selectedEvaluation?.run_id === ev.run_id;
                    return (
                      <tr
                        key={ev.run_id}
                        className={`queue-row ${isSelected ? "selected" : ""}`}
                      >
                        <td>
                          <button
                            type="button"
                            className="claim-select-btn"
                            onClick={() => {
                              onSelectEvaluation(ev.run_id);
                            }}
                          >
                            {ev.run_id}
                          </button>
                          <div className="brand-subtitle mono-num">
                            {formatTimestamp(ev.started_at)}
                          </div>
                        </td>
                        <td className="mono-num">
                          v{String(ev.config_version)}
                        </td>
                        <td>
                          {DATASET_LABELS[ev.dataset ?? "eval"] ?? ev.dataset}{" "}
                          <span className="brand-subtitle">
                            ({ev.tiny_only ? "tiny 5" : "25"})
                          </span>
                        </td>
                        <td className="nowrap-cell">
                          <SemanticBadge
                            label={formatStatusLabel(ev.status)}
                            variant={evalStatusVariant(ev.status)}
                          />
                        </td>
                        <td className="amount-cell">
                          {String(ev.concurrency)}
                        </td>
                        <td className="nowrap-cell">
                          <span className="mono-num">{ev.model_name}</span>{" "}
                          <span className="brand-subtitle">
                            ({ev.reasoning_effort})
                          </span>
                        </td>
                        <td className="amount-cell">
                          {formatPercent(ev.decision_accuracy)}
                        </td>
                        <td className="amount-cell">
                          {formatPercent(ev.accuracy)}
                        </td>
                        <td className="amount-cell">
                          {ev.avg_grade !== null && ev.avg_grade !== undefined
                            ? `${ev.avg_grade.toFixed(2)} / 3`
                            : "Not graded"}
                        </td>
                        <td className="amount-cell">
                          {ev.cost_of_mistakes !== null
                            ? formatUsd(ev.cost_of_mistakes)
                            : "—"}
                        </td>
                        <td className="amount-cell">
                          {formatPercent(ev.straight_through_rate)}
                        </td>
                        <td className="amount-cell">
                          {formatCostUsd(ev.avg_cost_per_claim_usd)}
                        </td>
                        <td className="amount-cell">
                          {formatCostUsd(ev.judge_cost_usd ?? 0)}
                        </td>
                        <td className="amount-cell">
                          {formatDuration(ev.avg_claim_duration_seconds)}
                        </td>
                        <td className="amount-cell">
                          {formatDuration(ev.wall_duration_seconds)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {selectedEvaluation ? (
          <EvaluationClaimsDetail
            evaluation={selectedEvaluation}
            onInspectEvalClaim={onInspectEvalClaim}
          />
        ) : null}
      </div>
    </div>
  );
}
