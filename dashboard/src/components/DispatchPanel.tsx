import { formatCostUsd, formatDuration, formatInt, formatUsd } from "../api";
import type { AgentRunDetail, ClaimStatus } from "../types";
import {
  type BadgeVariant,
  ClaimStatusBadge,
  DecisionBadge,
  SemanticBadge,
} from "./StatusBadge";

export interface DispatchPanelProps {
  dispatchRun: AgentRunDetail | null;
  onInspectClaim: (claimId: string) => void;
}

function runStatusVariant(status: string): BadgeVariant {
  if (status === "completed") return "emerald";
  if (status === "running") return "cyan";
  if (status === "stopped") return "amber";
  return "rose";
}

function toClaimStatus(status: string): ClaimStatus {
  const valid: ClaimStatus[] = [
    "waiting",
    "in_progress",
    "waiting_for_sign_off",
    "waiting_for_handler",
    "decided",
    "left_for_handler",
  ];
  return valid.includes(status as ClaimStatus)
    ? (status as ClaimStatus)
    : "waiting";
}

function DispatchSummaryBox({
  run,
  onInspectClaim,
}: Readonly<{
  run: AgentRunDetail;
  onInspectClaim: (claimId: string) => void;
}>) {
  const { summary } = run;
  return (
    <div className="dispatch-summary-grid">
      <div className="meta-item">
        <span className="meta-label">Decisions</span>
        <div className="kpi-mix mono-num">
          <span className="mix-emerald">
            {String(summary.approved_count)} Appr
          </span>
          <span className="mix-rose">
            {String(summary.declined_count)} Decl
          </span>
          <span className="mix-cyan">{String(summary.referred_count)} Ref</span>
        </div>
      </div>

      <div className="meta-item">
        <span className="meta-label">Model Cost (Total / Avg / Max)</span>
        <span className="meta-value mono-num">
          {formatCostUsd(run.total_cost_usd)} /{" "}
          {formatCostUsd(run.avg_cost_per_claim_usd)} /{" "}
          {formatCostUsd(run.max_cost_per_claim_usd)}
        </span>
      </div>

      <div className="meta-item">
        <span className="meta-label">Run Time (Wall / Sum / Avg / Max)</span>
        <span className="meta-value mono-num">
          {formatDuration(run.wall_duration_seconds)} /{" "}
          {formatDuration(run.sum_claim_duration_seconds)} /{" "}
          {formatDuration(run.avg_claim_duration_seconds)} /{" "}
          {formatDuration(run.max_claim_duration_seconds)}
        </span>
      </div>

      <div className="meta-item">
        <span className="meta-label">Tokens &amp; Calls</span>
        <span className="meta-value mono-num">
          {formatInt(run.total_tokens)} tok · {String(run.total_model_calls)}{" "}
          calls
        </span>
      </div>

      {summary.pending_sign_offs.length > 0 ? (
        <div className="meta-item dispatch-span-full">
          <span className="meta-label">
            Payouts Waiting for Sign-Off (
            {String(summary.pending_sign_offs.length)})
          </span>
          <div className="chip-row">
            {summary.pending_sign_offs.map((item) => (
              <button
                key={item.claim_id}
                type="button"
                className="chip-btn"
                onClick={() => {
                  onInspectClaim(item.claim_id);
                }}
              >
                <span className="mono-num">{item.claim_id}</span>{" "}
                <span className="mono-num">{formatUsd(item.payout)}</span>
              </button>
            ))}
          </div>
        </div>
      ) : null}

      {summary.left_for_handler_claims.length > 0 ? (
        <div className="meta-item dispatch-span-full">
          <span className="meta-label">
            Left for Handler ({String(summary.left_for_handler_claims.length)})
          </span>
          <div className="chip-row">
            {summary.left_for_handler_claims.map((cid) => (
              <button
                key={cid}
                type="button"
                className="chip-btn chip-rose"
                onClick={() => {
                  onInspectClaim(cid);
                }}
              >
                <span className="mono-num">{cid}</span>
              </button>
            ))}
          </div>
        </div>
      ) : null}

      {summary.in_progress_claims.length > 0 ? (
        <div className="meta-item dispatch-span-full">
          <span className="meta-label">
            Still In Progress ({String(summary.in_progress_claims.length)})
          </span>
          <div className="chip-row">
            {summary.in_progress_claims.map((cid) => (
              <button
                key={cid}
                type="button"
                className="chip-btn"
                onClick={() => {
                  onInspectClaim(cid);
                }}
              >
                <span className="mono-num">{cid}</span>
              </button>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}

export function DispatchPanel({
  dispatchRun,
  onInspectClaim,
}: Readonly<DispatchPanelProps>) {
  if (!dispatchRun) return null;

  return (
    <section className="panel dispatch-panel" aria-label="Dispatch Run Status">
      <div className="panel-header compact-header">
        <div>
          <h3>
            Dispatch <span className="mono-num">{dispatchRun.run_id}</span>
          </h3>
          <p className="brand-subtitle">
            N={String(dispatchRun.concurrency)} · {dispatchRun.model_name} (
            {dispatchRun.reasoning_effort}) ·{" "}
            {String(dispatchRun.completed_count)} /{" "}
            {String(dispatchRun.claim_count)} settled
          </p>
        </div>
        <SemanticBadge
          label={dispatchRun.status}
          variant={runStatusVariant(dispatchRun.status)}
        />
      </div>

      <DispatchSummaryBox run={dispatchRun} onInspectClaim={onInspectClaim} />

      {dispatchRun.claims.length > 0 ? (
        <div className="table-scroll dispatch-claims-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th scope="col">Claim</th>
                <th scope="col">Status</th>
                <th scope="col">Decision</th>
                <th scope="col" className="amount-cell">
                  Payout
                </th>
                <th scope="col" className="amount-cell">
                  Cost
                </th>
                <th scope="col" className="amount-cell">
                  Time
                </th>
              </tr>
            </thead>
            <tbody>
              {dispatchRun.claims.map((rc) => (
                <tr key={rc.claim_id}>
                  <td>
                    <button
                      type="button"
                      className="claim-select-btn"
                      onClick={() => {
                        onInspectClaim(rc.claim_id);
                      }}
                    >
                      {rc.claim_id}
                    </button>
                  </td>
                  <td>
                    <ClaimStatusBadge status={toClaimStatus(rc.status)} />
                  </td>
                  <td>
                    <DecisionBadge decision={rc.decision} />
                  </td>
                  <td className="amount-cell">
                    {rc.payout !== null ? formatUsd(rc.payout) : "—"}
                  </td>
                  <td className="amount-cell">{formatCostUsd(rc.cost_usd)}</td>
                  <td className="amount-cell">
                    {formatDuration(rc.work_duration_seconds)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </section>
  );
}
