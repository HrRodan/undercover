import { formatCostUsd, formatDuration, formatInt } from "../api";
import type { ClaimDetail } from "../types";

export function ClaimTelemetry({ claim }: Readonly<{ claim: ClaimDetail }>) {
  const t = claim.tracking;
  return (
    <div className="section-block" aria-label="Execution & Cost Telemetry">
      <div className="panel-header compact-header">
        <h3 className="section-title compact-text">
          Execution &amp; Cost Telemetry
        </h3>
        <span className="brand-subtitle mono-num">
          {t.model_name
            ? `${t.model_name} (${t.reasoning_effort ?? "none"})`
            : "Not run yet"}
        </span>
      </div>
      <div className="meta-grid">
        <div className="meta-item">
          <span className="meta-label">Total Cost (Avg / Max Call)</span>
          <span className="meta-value mono-num">
            {formatCostUsd(t.total_cost_usd)} (
            {formatCostUsd(t.avg_call_cost_usd)} /{" "}
            {formatCostUsd(t.max_call_cost_usd)})
          </span>
        </div>
        <div className="meta-item">
          <span className="meta-label">Active Work Time (Avg / Max Call)</span>
          <span className="meta-value mono-num">
            {formatDuration(t.work_duration_seconds)} (
            {formatDuration(t.avg_call_duration_seconds)} /{" "}
            {formatDuration(t.max_call_duration_seconds)})
          </span>
        </div>
        <div className="meta-item">
          <span className="meta-label">Tokens (In / Out / Total)</span>
          <span className="meta-value mono-num">
            {formatInt(t.input_tokens)} / {formatInt(t.output_tokens)} /{" "}
            {formatInt(t.total_tokens)}
          </span>
        </div>
        <div className="meta-item">
          <span className="meta-label">Cached / Reasoning Tokens</span>
          <span className="meta-value mono-num">
            {formatInt(t.cached_tokens)} / {formatInt(t.reasoning_tokens)}
          </span>
        </div>
        <div className="meta-item">
          <span className="meta-label">Model &amp; Tool Calls</span>
          <span className="meta-value mono-num">
            {String(t.model_calls_count)} model · {String(t.tool_calls_count)}{" "}
            tools
          </span>
        </div>
        <div className="meta-item">
          <span className="meta-label">Last Run</span>
          <span className="meta-value mono-num">
            {t.last_run_id ?? "Ad-hoc"}
          </span>
        </div>
      </div>

      {claim.model_calls.length > 0 ? (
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
                  <td className="amount-cell">{formatInt(mc.input_tokens)}</td>
                  <td className="amount-cell">{formatInt(mc.output_tokens)}</td>
                  <td className="amount-cell">{formatInt(mc.cached_tokens)}</td>
                  <td className="amount-cell">{formatCostUsd(mc.cost_usd)}</td>
                  <td className="amount-cell">
                    {formatDuration(mc.duration_seconds)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  );
}
