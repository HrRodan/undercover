import { Fragment, useState } from "react";
import {
  fetchRecipeDiff,
  formatCostUsd,
  formatPercent,
  formatTimestamp,
} from "../api";
import type {
  ImprovementProposalDetail,
  ImprovementRoundDetail,
  RecipeDiffResponse,
  RecipeVersionDetail,
  VersionScoreSummary,
} from "../types";
import { DiffView } from "./DiffView";
import { type BadgeVariant, SemanticBadge } from "./StatusBadge";

function verdictBadge(rnd: ImprovementRoundDetail): {
  label: string;
  variant: BadgeVariant;
} {
  if (rnd.kept === true) return { label: "Kept", variant: "emerald" };
  if (rnd.kept === false) return { label: "Rolled back", variant: "rose" };
  if (rnd.status === "waiting_approval") {
    return { label: "Waiting review", variant: "amber" };
  }
  if (rnd.status === "running")
    return { label: "In progress", variant: "cyan" };
  if (rnd.status === "stopped") return { label: "Stopped", variant: "amber" };
  return { label: rnd.status, variant: "indigo" };
}

function proposalStatusVariant(status: string): BadgeVariant {
  if (status === "approved") return "emerald";
  if (status === "rejected") return "rose";
  return "amber";
}

function formatScorePair(
  before: VersionScoreSummary | null,
  after: VersionScoreSummary | null,
  kind: "accuracy" | "grade",
): string {
  const fmt = (s: VersionScoreSummary | null): string => {
    if (!s) return "—";
    if (kind === "accuracy") return formatPercent(s.accuracy);
    return s.grade !== null ? s.grade.toFixed(2) : "—";
  };
  if (!before && !after) return "—";
  return `${fmt(before)} -> ${fmt(after)}`;
}

function ProposalAuditList({
  proposals,
}: Readonly<{ proposals: ImprovementProposalDetail[] }>) {
  if (proposals.length === 0) {
    return (
      <p className="brand-subtitle">
        No proposals were raised during this round.
      </p>
    );
  }
  return (
    <div className="detail-stack">
      {proposals.map((prop) => {
        const titleBase =
          prop.kind === "config" ? "Configuration Proposal" : "Recipe Proposal";
        const suffix = prop.resulting_version
          ? ` -> v${String(prop.resulting_version)}`
          : "";
        return (
          <div key={prop.id} className="proposal-audit-item">
            <div className="proposal-audit-header">
              <strong>
                {titleBase}
                {suffix}
              </strong>
              <SemanticBadge
                label={prop.status}
                variant={proposalStatusVariant(prop.status)}
              />
              {prop.decision_by_name ? (
                <span className="brand-subtitle">
                  {prop.decision_by_name}
                  {prop.decision_note ? ` — "${prop.decision_note}"` : ""}
                </span>
              ) : null}
            </div>
            <p className="brand-subtitle">{prop.reason}</p>
            <DiffView diff={prop.diff} title={`${titleBase}${suffix} Diff`} />
          </div>
        );
      })}
    </div>
  );
}

export function RoundsHistoryTable({
  rounds,
}: Readonly<{ rounds: ImprovementRoundDetail[] }>) {
  const [expandedId, setExpandedId] = useState<string | null>(null);

  return (
    <section className="panel" aria-label="Improvement Rounds History">
      <div className="panel-header">
        <div>
          <h3>Improvement Rounds</h3>
          <p className="brand-subtitle">
            Newest first. Expand any round to inspect every proposal diff and
            handler decision.
          </p>
        </div>
        <span className="brand-subtitle mono-num">
          {String(rounds.length)} round{rounds.length === 1 ? "" : "s"}
        </span>
      </div>

      {rounds.length === 0 ? (
        <p className="accent-callout">
          No improvement rounds recorded yet. Start an interactive or Auto Mode
          round above.
        </p>
      ) : (
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">Round</th>
                <th scope="col">Mode</th>
                <th scope="col">Recipe</th>
                <th scope="col">Version Tried</th>
                <th scope="col" className="amount-cell">
                  Held-Out Acc
                </th>
                <th scope="col" className="amount-cell">
                  Held-Out Grade
                </th>
                <th scope="col">Verdict</th>
                <th scope="col" className="amount-cell">
                  Cost
                </th>
                <th scope="col">Diffs</th>
              </tr>
            </thead>
            <tbody>
              {rounds.map((rnd) => {
                const badge = verdictBadge(rnd);
                const isOpen = expandedId === rnd.round_id;
                return (
                  <Fragment key={rnd.round_id}>
                    <tr>
                      <td>
                        <div className="mono-num">
                          <strong>#{String(rnd.round_number)}</strong>{" "}
                          {rnd.round_id}
                        </div>
                        <div className="brand-subtitle">
                          {rnd.started_by_name} ·{" "}
                          <span className="mono-num">
                            {formatTimestamp(rnd.started_at)}
                          </span>
                        </div>
                      </td>
                      <td>
                        <SemanticBadge
                          label={rnd.mode === "auto" ? "Auto" : "Manual"}
                          variant={rnd.mode === "auto" ? "cyan" : "indigo"}
                        />
                      </td>
                      <td className="mono-num">
                        v{String(rnd.recipe_version)}
                        {rnd.new_recipe_version
                          ? ` -> v${String(rnd.new_recipe_version)}`
                          : ""}
                      </td>
                      <td className="mono-num">
                        {rnd.candidate_version !== null
                          ? `v${String(rnd.base_version)} -> v${String(rnd.candidate_version)}`
                          : `v${String(rnd.base_version)} (none)`}
                      </td>
                      <td className="amount-cell mono-num">
                        {formatScorePair(
                          rnd.held_out_before,
                          rnd.held_out_after,
                          "accuracy",
                        )}
                      </td>
                      <td className="amount-cell mono-num">
                        {formatScorePair(
                          rnd.held_out_before,
                          rnd.held_out_after,
                          "grade",
                        )}
                      </td>
                      <td>
                        <SemanticBadge
                          label={badge.label}
                          variant={badge.variant}
                        />
                        {rnd.verdict_reason ? (
                          <div className="brand-subtitle">
                            {rnd.verdict_reason}
                          </div>
                        ) : null}
                      </td>
                      <td className="amount-cell mono-num">
                        {formatCostUsd(rnd.total_cost_usd)}
                      </td>
                      <td>
                        <button
                          type="button"
                          className="btn-secondary btn-compact"
                          onClick={() => {
                            setExpandedId(isOpen ? null : rnd.round_id);
                          }}
                        >
                          {isOpen
                            ? "Hide"
                            : `Diffs (${String(rnd.proposals.length)})`}
                        </button>
                      </td>
                    </tr>
                    {isOpen ? (
                      <tr>
                        <td colSpan={9} className="round-proposals-drawer">
                          <ProposalAuditList proposals={rnd.proposals} />
                        </td>
                      </tr>
                    ) : null}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function RecipeVersionsSection({
  recipes,
}: Readonly<{ recipes: RecipeVersionDetail[] }>) {
  const [selectedDiff, setSelectedDiff] = useState<RecipeDiffResponse | null>(
    null,
  );
  const [diffError, setDiffError] = useState<string | null>(null);

  const handleCompare = (fromVer: number, toVer: number) => {
    setDiffError(null);
    void fetchRecipeDiff(fromVer, toVer)
      .then(setSelectedDiff)
      .catch(() => {
        setDiffError(
          `Unable to load recipe diff v${String(fromVer)} -> v${String(toVer)}`,
        );
      });
  };

  return (
    <section className="panel" aria-label="Improver Recipe Versions">
      <div className="panel-header">
        <div>
          <h3>Improver Recipe Versions</h3>
          <p className="brand-subtitle">
            Tracks how the Improver&apos;s own improvement strategy evolves over
            rounds.
          </p>
        </div>
      </div>

      {recipes.length === 0 ? (
        <p className="accent-callout">No recipe versions found.</p>
      ) : (
        <div className="table-scroll">
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">Version</th>
                <th scope="col">Status</th>
                <th scope="col">Reason</th>
                <th scope="col">Approved By</th>
                <th scope="col" className="amount-cell">
                  Changes
                </th>
                <th scope="col">Compare</th>
              </tr>
            </thead>
            <tbody>
              {recipes.map((rec) => (
                <tr key={rec.version}>
                  <td className="mono-num">
                    <strong>v{String(rec.version)}</strong>
                  </td>
                  <td>
                    <SemanticBadge
                      label={rec.is_current ? "Active" : "Superseded"}
                      variant={rec.is_current ? "emerald" : "indigo"}
                    />
                  </td>
                  <td>{rec.reason}</td>
                  <td>{rec.approved_by_name ?? "System seed"}</td>
                  <td className="amount-cell mono-num">
                    +{String(rec.diff_added_lines)} / -
                    {String(rec.diff_removed_lines)}
                  </td>
                  <td>
                    {rec.parent_version !== null ? (
                      <button
                        type="button"
                        className="btn-secondary btn-compact"
                        onClick={() => {
                          if (rec.parent_version !== null) {
                            handleCompare(rec.parent_version, rec.version);
                          }
                        }}
                      >
                        Diff vs v{String(rec.parent_version)}
                      </button>
                    ) : (
                      <span className="brand-subtitle">Baseline</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {diffError ? (
        <div role="alert" className="error-banner">
          {diffError}
        </div>
      ) : null}

      {selectedDiff ? (
        <div className="recipe-diff-box">
          <DiffView
            diff={selectedDiff.diff}
            title={`Recipe v${String(selectedDiff.from_version)} -> v${String(selectedDiff.to_version)}`}
          />
        </div>
      ) : null}
    </section>
  );
}
