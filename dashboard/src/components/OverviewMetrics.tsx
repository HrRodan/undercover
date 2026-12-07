import { formatCostUsd, formatDuration, formatInt, formatUsd } from "../api";
import type {
  AgentStatusResponse,
  AggregateMetricsSummary,
  ClaimSummary,
  HandlerInboxItem,
  PaymentDetail,
} from "../types";
import { SemanticBadge } from "./StatusBadge";

export interface OverviewMetricsProps {
  claims: ClaimSummary[];
  inboxItems: HandlerInboxItem[];
  payments: PaymentDetail[];
  agentStatus: AgentStatusResponse;
  metricsSummary: AggregateMetricsSummary | null;
  onOpenInbox: () => void;
  onOpenPayouts: () => void;
}

function TelemetryKpiCard({
  metricsSummary,
}: Readonly<{ metricsSummary: AggregateMetricsSummary | null }>) {
  const totalTokens = metricsSummary
    ? formatInt(metricsSummary.total_tokens)
    : "0";
  const totalCost = formatCostUsd(metricsSummary?.total_cost_usd ?? 0);
  const avgCost = formatCostUsd(metricsSummary?.avg_cost_usd ?? 0);
  const maxCost = formatCostUsd(metricsSummary?.max_cost_usd ?? 0);
  const avgTime = formatDuration(metricsSummary?.avg_work_seconds ?? 0);
  const maxTime = formatDuration(metricsSummary?.max_work_seconds ?? 0);

  return (
    <div className="kpi-card" aria-label="Aggregated Agent Telemetry">
      <div className="kpi-head">
        <span className="meta-label">Model Cost &amp; Time</span>
        <span className="mono-num kpi-sub">{totalTokens} tok</span>
      </div>
      <div className="kpi-value mono-num">{totalCost}</div>
      <p className="kpi-caption mono-num">
        Avg {avgCost} · Max {maxCost} · Avg {avgTime} / Max {maxTime}
      </p>
    </div>
  );
}

export function OverviewMetrics({
  claims,
  inboxItems,
  payments,
  agentStatus,
  metricsSummary,
  onOpenInbox,
  onOpenPayouts,
}: Readonly<OverviewMetricsProps>) {
  const total = claims.length;
  const decided = claims.filter((c) => c.status === "decided").length;
  const approved = claims.filter((c) => c.decision === "approve").length;
  const declined = claims.filter((c) => c.decision === "decline").length;
  const referred = claims.filter((c) => c.decision === "refer").length;
  const inProgress = claims.filter((c) => c.status === "in_progress").length;
  const pendingInbox = inboxItems.filter((i) => i.status === "pending").length;
  const totalPaid = payments.reduce((sum, p) => sum + p.amount, 0);
  const pct = total > 0 ? Math.round((decided / total) * 100) : 0;

  const approvedPct = total > 0 ? (approved / total) * 100 : 0;
  const referredPct = total > 0 ? (referred / total) * 100 : 0;
  const declinedPct = total > 0 ? (declined / total) * 100 : 0;

  const activeSlots = Math.min(
    agentStatus.max_concurrency,
    Math.max(agentStatus.active_workers, inProgress),
  );
  const queuedCount = Math.max(
    agentStatus.queued_claims,
    Math.max(0, inProgress - activeSlots),
  );

  return (
    <section className="overview-strip" aria-label="Operations Overview">
      <div className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-head">
            <span className="meta-label">Queue Progress</span>
            <span className="mono-num kpi-sub">{String(pct)}%</span>
          </div>
          <div className="kpi-value mono-num">
            {String(decided)} / {String(total)}
          </div>
          <div
            className="progress-track"
            role="progressbar"
            aria-label="Claims processed"
            aria-valuenow={pct}
            aria-valuemin={0}
            aria-valuemax={100}
          >
            <div
              className="progress-seg seg-emerald"
              style={{ width: `${String(approvedPct)}%` }}
            />
            <div
              className="progress-seg seg-cyan"
              style={{ width: `${String(referredPct)}%` }}
            />
            <div
              className="progress-seg seg-rose"
              style={{ width: `${String(declinedPct)}%` }}
            />
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-head">
            <span className="meta-label">Parallel Workers</span>
            <SemanticBadge
              label={agentStatus.status === "ok" ? "Online" : "Standby"}
              variant={agentStatus.status === "ok" ? "emerald" : "indigo"}
            />
          </div>
          <div className="kpi-value mono-num">
            {String(activeSlots)} / {String(agentStatus.max_concurrency)}
          </div>
          <p className="kpi-caption">
            {queuedCount > 0
              ? `${String(queuedCount)} queued · Direct LangGraph agents`
              : "Direct LangGraph claim agents"}
          </p>
        </div>

        <button
          type="button"
          className={`kpi-card kpi-interactive ${pendingInbox > 0 ? "kpi-alert" : ""}`}
          onClick={onOpenInbox}
        >
          <div className="kpi-head">
            <span className="meta-label">Handler Inbox</span>
            <SemanticBadge
              label={pendingInbox > 0 ? "Action needed" : "Clear"}
              variant={pendingInbox > 0 ? "amber" : "emerald"}
            />
          </div>
          <div className="kpi-value mono-num">{String(pendingInbox)}</div>
          <p className="kpi-caption">Approvals and agent questions</p>
        </button>

        <div className="kpi-card">
          <div className="kpi-head">
            <span className="meta-label">Decisions</span>
            <span className="kpi-sub">Mix</span>
          </div>
          <div className="kpi-mix mono-num">
            <span className="mix-emerald">{String(approved)} Appr</span>
            <span className="mix-rose">{String(declined)} Decl</span>
            <span className="mix-cyan">{String(referred)} Ref</span>
          </div>
          <p className="kpi-caption">
            {String(claims.filter((c) => c.status === "waiting").length)}{" "}
            waiting in queue
          </p>
        </div>

        <button
          type="button"
          className="kpi-card kpi-interactive"
          onClick={onOpenPayouts}
        >
          <div className="kpi-head">
            <span className="meta-label">Total Paid</span>
            <SemanticBadge
              label={`${String(payments.length)} ${payments.length === 1 ? "payout" : "payouts"}`}
              variant="emerald"
            />
          </div>
          <div className="kpi-value mono-num">{formatUsd(totalPaid)}</div>
          <p className="kpi-caption">Single-payout ledger</p>
        </button>

        <TelemetryKpiCard metricsSummary={metricsSummary} />
      </div>
    </section>
  );
}
