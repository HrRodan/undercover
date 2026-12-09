import { useState } from "react";
import {
  formatCostUsd,
  formatDuration,
  formatPercent,
  formatTimestamp,
} from "../api";
import type {
  ClaimsManualResponse,
  ConfigRollbackDetail,
  ConfigVersionDetail,
  PolicyWordingResponse,
} from "../types";
import { type BadgeVariant, SemanticBadge } from "./StatusBadge";

function versionStatusVariant(v: ConfigVersionDetail): BadgeVariant {
  if (v.is_current) return "emerald";
  if (v.status === "rolled_back") return "rose";
  if (v.status === "kept") return "cyan";
  if (v.status === "superseded") return "amber";
  return "indigo";
}

function formatGrade(grade: number | null | undefined): string {
  if (grade === null || grade === undefined) return "—";
  return `${grade.toFixed(2)} / 3`;
}

export function ActiveVersionBanner({
  active,
}: Readonly<{ active: ConfigVersionDetail }>) {
  const held = active.held_out_scores;
  return (
    <section className="panel" aria-label="Active Configuration">
      <div className="panel-header">
        <div>
          <h2>Configuration</h2>
          <p className="brand-subtitle">
            Manage Claim Agent configuration versions, inspect instruction and
            model diffs, or roll back to any prior version.
          </p>
        </div>
        <SemanticBadge
          label={`Active: v${String(active.version)}`}
          variant="emerald"
        />
      </div>

      <div className="meta-grid">
        <div className="meta-item">
          <span className="meta-label">Active Model</span>
          <span className="meta-value mono-num">{active.model}</span>
        </div>
        <div className="meta-item">
          <span className="meta-label">Reasoning Effort</span>
          <span className="meta-value mono-num">{active.reasoning_effort}</span>
        </div>
        <div className="meta-item">
          <span className="meta-label">Held-Out Accuracy</span>
          <span className="meta-value mono-num">
            {formatPercent(held?.accuracy ?? null)}
          </span>
        </div>
        <div className="meta-item">
          <span className="meta-label">Held-Out Grade</span>
          <span className="meta-value mono-num">
            {formatGrade(held?.grade)}
          </span>
        </div>
        <div className="meta-item">
          <span className="meta-label">Cost / Claim</span>
          <span className="meta-value mono-num">
            {held?.cost_per_claim != null
              ? formatCostUsd(held.cost_per_claim)
              : "—"}
          </span>
        </div>
        <div className="meta-item">
          <span className="meta-label">Time / Claim</span>
          <span className="meta-value mono-num">
            {held?.seconds_per_claim != null
              ? formatDuration(held.seconds_per_claim)
              : "—"}
          </span>
        </div>
      </div>

      <p className="brand-subtitle compact-text" style={{ marginTop: "10px" }}>
        Reason: {active.reason} · Approved by{" "}
        <strong>{active.approved_by_name ?? "System"}</strong> (
        {formatTimestamp(active.approved_at ?? active.created_at)})
      </p>
    </section>
  );
}

export function VersionHistoryTable({
  versions,
  canRollback,
  isBusy,
  onSelectDiff,
  onRequestRollback,
}: Readonly<{
  versions: ConfigVersionDetail[];
  canRollback: boolean;
  isBusy: boolean;
  onSelectDiff: (fromVersion: number, toVersion: number) => void;
  onRequestRollback: (version: ConfigVersionDetail) => void;
}>) {
  return (
    <section className="panel" aria-label="Configuration Versions">
      <div className="panel-header">
        <div>
          <h3>Version History</h3>
          <p className="brand-subtitle">
            Every version records its parent, model, reasoning effort, held-out
            round scores, and approval audit.
          </p>
        </div>
        {!canRollback ? (
          <SemanticBadge
            label="Senior handler required for rollback"
            variant="amber"
          />
        ) : null}
      </div>

      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">Version</th>
              <th scope="col">Status</th>
              <th scope="col">Model / Reasoning</th>
              <th scope="col">Changes</th>
              <th scope="col" className="amount-cell">
                Held-Out Acc.
              </th>
              <th scope="col" className="amount-cell">
                Held-Out Grade
              </th>
              <th scope="col" className="amount-cell">
                Cost / Claim
              </th>
              <th scope="col" className="amount-cell">
                Time / Claim
              </th>
              <th scope="col">Reason &amp; Provenance</th>
              <th scope="col" className="amount-cell">
                Actions
              </th>
            </tr>
          </thead>
          <tbody>
            {versions.map((v) => {
              const held = v.held_out_scores;
              return (
                <tr
                  key={v.version}
                  className={v.is_current ? "queue-row selected" : ""}
                >
                  <td className="mono-num">
                    <strong>v{String(v.version)}</strong>
                    {v.parent_version !== null ? (
                      <div className="brand-subtitle">
                        from v{String(v.parent_version)}
                      </div>
                    ) : null}
                  </td>
                  <td>
                    <SemanticBadge
                      label={v.is_current ? "Active" : v.status}
                      variant={versionStatusVariant(v)}
                    />
                  </td>
                  <td>
                    <span className="mono-num">{v.model}</span>
                    <div className="brand-subtitle mono-num">
                      {v.reasoning_effort}
                    </div>
                  </td>
                  <td className="mono-num">
                    <span className="diff-stat-add">
                      +{String(v.diff_added_lines)}
                    </span>{" "}
                    <span className="diff-stat-remove">
                      -{String(v.diff_removed_lines)}
                    </span>
                  </td>
                  <td className="amount-cell">
                    {formatPercent(held?.accuracy ?? null)}
                  </td>
                  <td className="amount-cell">{formatGrade(held?.grade)}</td>
                  <td className="amount-cell">
                    {held?.cost_per_claim != null
                      ? formatCostUsd(held.cost_per_claim)
                      : "—"}
                  </td>
                  <td className="amount-cell">
                    {held?.seconds_per_claim != null
                      ? formatDuration(held.seconds_per_claim)
                      : "—"}
                  </td>
                  <td>
                    <div className="reason-clamp" title={v.reason}>
                      {v.reason}
                    </div>
                    <div className="brand-subtitle">
                      {v.proposed_by} · {v.approved_by_name ?? "Unapproved"} ·{" "}
                      {formatTimestamp(v.created_at)}
                    </div>
                  </td>
                  <td className="amount-cell">
                    <div className="action-btn-pair">
                      <button
                        type="button"
                        className="btn-secondary"
                        onClick={() => {
                          onSelectDiff(
                            v.parent_version ?? v.version,
                            v.version,
                          );
                        }}
                      >
                        Diff
                      </button>
                      {!v.is_current ? (
                        <button
                          type="button"
                          className="btn-secondary"
                          disabled={!canRollback || isBusy}
                          title={
                            canRollback
                              ? `Roll back active config to v${String(v.version)}`
                              : "Only senior handlers authorized for over-limit payouts can roll back."
                          }
                          onClick={() => {
                            onRequestRollback(v);
                          }}
                        >
                          Roll back
                        </button>
                      ) : null}
                    </div>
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

export function RollbacksAuditSection({
  rollbacks,
}: Readonly<{ rollbacks: ConfigRollbackDetail[] }>) {
  if (rollbacks.length === 0) return null;
  return (
    <section className="panel" aria-label="Rollback History">
      <div className="panel-header compact-header">
        <div>
          <h3>Manual Rollback Audit Trail</h3>
          <p className="brand-subtitle">
            Every handler-initiated configuration rollback recorded with reason
            and timestamp.
          </p>
        </div>
      </div>
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">Transition</th>
              <th scope="col">Handler</th>
              <th scope="col">Reason</th>
              <th scope="col" className="amount-cell">
                When
              </th>
            </tr>
          </thead>
          <tbody>
            {rollbacks.map((rb) => (
              <tr key={rb.id}>
                <td className="mono-num">
                  v{String(rb.from_version)} -&gt; v{String(rb.to_version)}
                </td>
                <td>
                  {rb.handler_name}{" "}
                  <span className="brand-subtitle mono-num">
                    ({rb.handler_id})
                  </span>
                </td>
                <td>{rb.reason}</td>
                <td className="amount-cell mono-num">
                  {formatTimestamp(rb.created_at)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function ReferenceDocsSection({
  active,
  policyWording,
  claimsManual,
}: Readonly<{
  active: ConfigVersionDetail;
  policyWording: PolicyWordingResponse | null;
  claimsManual: ClaimsManualResponse | null;
}>) {
  const [docTab, setDocTab] = useState<"instructions" | "wording" | "manual">(
    "instructions",
  );

  return (
    <section className="panel" aria-label="Active Agent Reference Documents">
      <div className="panel-header">
        <div>
          <h3>Active Instructions &amp; Reference Documents</h3>
          <p className="brand-subtitle">
            Read-only full text for v{String(active.version)} instructions,
            Policy Wording, and Claims Handling Manual.
          </p>
        </div>
        <div className="filter-tabs compact-text" role="group">
          <button
            type="button"
            className={`filter-pill ${docTab === "instructions" ? "active" : ""}`}
            aria-pressed={docTab === "instructions"}
            onClick={() => {
              setDocTab("instructions");
            }}
          >
            Claim Agent Instructions (v{String(active.version)})
          </button>
          <button
            type="button"
            className={`filter-pill ${docTab === "wording" ? "active" : ""}`}
            aria-pressed={docTab === "wording"}
            onClick={() => {
              setDocTab("wording");
            }}
          >
            Policy Wording ({policyWording?.version ?? "2026.1"})
          </button>
          <button
            type="button"
            className={`filter-pill ${docTab === "manual" ? "active" : ""}`}
            aria-pressed={docTab === "manual"}
            onClick={() => {
              setDocTab("manual");
            }}
          >
            Claims Handling Manual ({claimsManual?.version ?? "2026.2"})
          </button>
        </div>
      </div>

      {docTab === "instructions" ? (
        <pre className="code-well">{active.instructions}</pre>
      ) : null}
      {docTab === "wording" ? (
        <pre className="code-well">{policyWording?.content ?? ""}</pre>
      ) : null}
      {docTab === "manual" ? (
        <pre className="code-well">{claimsManual?.content ?? ""}</pre>
      ) : null}
    </section>
  );
}
