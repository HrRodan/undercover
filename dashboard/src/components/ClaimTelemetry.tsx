import { useState } from "react";
import { formatCostUsd, formatDuration, formatInt } from "../api";
import type { ClaimDetail } from "../types";

export function ClaimTelemetry({ claim }: Readonly<{ claim: ClaimDetail }>) {
  const [expandedClaimId, setExpandedClaimId] = useState<string | null>(null);
  const t = claim.tracking;
  const hasTelemetry = t.model_calls_count > 0 || t.model_name !== null;
  const showCalls = expandedClaimId === claim.claim_id;

  return (
    <div className="section-block" aria-label="Execution & Cost Telemetry">
      <div className="panel-header compact-header">
        <h3 className="section-title compact-text">
          Execution &amp; Cost Telemetry
        </h3>
        {hasTelemetry && t.model_name ? (
          <span className="brand-subtitle mono-num">
            {t.model_name} (reasoning: {t.reasoning_effort ?? "none"})
          </span>
        ) : null}
      </div>

      {!hasTelemetry ? (
        <p className="accent-callout compact-text">
          Not run yet. Cost, tokens, and active work time appear after an agent
          runs.
        </p>
      ) : (
        <>
          <div className="meta-grid">
            <div className="meta-item">
              <span className="meta-label">Model Cost</span>
              <span className="meta-value mono-num">
                {formatCostUsd(t.total_cost_usd)}
              </span>
            </div>
            <div className="meta-item">
              <span className="meta-label">Active Work Time</span>
              <span className="meta-value mono-num">
                {formatDuration(t.work_duration_seconds)}
              </span>
            </div>
            <div className="meta-item">
              <span className="meta-label">Tokens</span>
              <span className="meta-value mono-num">
                {formatInt(t.total_tokens)}
              </span>
              <span className="kpi-caption mono-num">
                {formatInt(t.input_tokens)} in · {formatInt(t.output_tokens)}{" "}
                out · {formatInt(t.cached_tokens)} cached ·{" "}
                {formatInt(t.reasoning_tokens)} reasoning
              </span>
            </div>
            <div className="meta-item">
              <span className="meta-label">Calls &amp; Run</span>
              <span className="meta-value mono-num">
                {String(t.model_calls_count)} model ·{" "}
                {String(t.tool_calls_count)} tools
              </span>
              <span className="kpi-caption mono-num">
                {t.last_run_id ?? "Single claim run"}
              </span>
            </div>
          </div>

          {claim.model_calls.length > 0 ? (
            <div className="telemetry-toggle-row">
              <button
                type="button"
                className="btn-ghost"
                aria-expanded={showCalls}
                onClick={() => {
                  setExpandedClaimId(showCalls ? null : claim.claim_id);
                }}
              >
                {showCalls
                  ? "Hide per-call breakdown"
                  : `Show per-call breakdown (${String(claim.model_calls.length)})`}
              </button>
            </div>
          ) : null}

          {showCalls && claim.model_calls.length > 0 ? (
            <div className="table-scroll telemetry-calls-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col">Node</th>
                    <th scope="col">Phase</th>
                    <th scope="col" className="amount-cell">
                      Input
                    </th>
                    <th scope="col" className="amount-cell">
                      Output
                    </th>
                    <th scope="col" className="amount-cell">
                      Cached
                    </th>
                    <th scope="col" className="amount-cell">
                      Cost
                    </th>
                    <th scope="col" className="amount-cell">
                      Duration
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {claim.model_calls.map((mc) => (
                    <tr key={mc.id}>
                      <td className="mono-num">{mc.node_name}</td>
                      <td>{mc.phase}</td>
                      <td className="amount-cell">
                        {formatInt(mc.input_tokens)}
                      </td>
                      <td className="amount-cell">
                        {formatInt(mc.output_tokens)}
                      </td>
                      <td className="amount-cell">
                        {formatInt(mc.cached_tokens)}
                      </td>
                      <td className="amount-cell">
                        {formatCostUsd(mc.cost_usd)}
                      </td>
                      <td className="amount-cell">
                        {formatDuration(mc.duration_seconds)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </>
      )}
    </div>
  );
}
