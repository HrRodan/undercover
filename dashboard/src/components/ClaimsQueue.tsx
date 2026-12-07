import { useState } from "react";
import { formatUsd } from "../api";
import type { ClaimStatus, ClaimSummary, ClaimTier } from "../types";
import {
  type BadgeVariant,
  ClaimStatusBadge,
  ClaimTierBadge,
  ClaimTypeBadge,
  DecisionBadge,
} from "./StatusBadge";

type StatusFilter = "all" | ClaimStatus;
type TierFilter = "all" | ClaimTier;

const STATUS_FILTERS: {
  value: StatusFilter;
  label: string;
  variant: BadgeVariant;
}[] = [
  { value: "all", label: "All", variant: "indigo" },
  { value: "waiting", label: "Waiting", variant: "indigo" },
  { value: "in_progress", label: "In progress", variant: "cyan" },
  { value: "waiting_for_sign_off", label: "Sign-off", variant: "amber" },
  { value: "waiting_for_handler", label: "Question", variant: "amber" },
  { value: "decided", label: "Decided", variant: "emerald" },
  { value: "left_for_handler", label: "Escalated", variant: "rose" },
];

const TIER_FILTERS: { value: TierFilter; label: string }[] = [
  { value: "all", label: "All tiers" },
  { value: "standard", label: "Standard (25)" },
  { value: "hard", label: "Hard (25)" },
  { value: "even_harder", label: "Complex (25)" },
];

export interface ClaimsQueueProps {
  claims: ClaimSummary[];
  selectedClaimId: string | null;
  checkedIds: string[];
  activeWorkers: number;
  isDispatching: boolean;
  onSelectClaim: (claimId: string) => void;
  onToggleChecked: (claimId: string) => void;
  onSetCheckedIds: (claimIds: string[]) => void;
  onStartDispatch: (concurrency: number) => void;
  onRunSelected: (claimIds: string[]) => void;
  onRunBatch: (limit: number) => void;
  onStopAll: () => void;
  onResetSelected: (claimIds: string[]) => void;
  onResetAll: () => void;
}

function QueueTable({
  claims,
  selectedClaimId,
  checkedSet,
  allVisibleChecked,
  onToggleAllVisible,
  onToggleChecked,
  onSelectClaim,
}: Readonly<{
  claims: ClaimSummary[];
  selectedClaimId: string | null;
  checkedSet: Set<string>;
  allVisibleChecked: boolean;
  onToggleAllVisible: () => void;
  onToggleChecked: (claimId: string) => void;
  onSelectClaim: (claimId: string) => void;
}>) {
  return (
    <div className="table-scroll queue-table-wrap">
      <table className="data-table queue-table">
        <thead>
          <tr>
            <th scope="col" className="check-col">
              <input
                type="checkbox"
                aria-label="Select all visible claims"
                checked={allVisibleChecked}
                onChange={onToggleAllVisible}
              />
            </th>
            <th scope="col">Claim</th>
            <th scope="col">Tier</th>
            <th scope="col">Type</th>
            <th scope="col">Status</th>
            <th scope="col">Decision</th>
            <th scope="col" className="amount-cell">
              Claimed
            </th>
            <th scope="col" className="amount-cell">
              Payout
            </th>
          </tr>
        </thead>
        <tbody>
          {claims.map((claim) => {
            const isSelected = claim.claim_id === selectedClaimId;
            const isChecked = checkedSet.has(claim.claim_id);
            return (
              <tr
                key={claim.claim_id}
                className={`queue-row ${isSelected ? "selected" : ""}`}
              >
                <td data-label="Select" className="check-col">
                  <input
                    type="checkbox"
                    aria-label={`Select ${claim.claim_id}`}
                    checked={isChecked}
                    onChange={() => {
                      onToggleChecked(claim.claim_id);
                    }}
                  />
                </td>
                <td data-label="Claim">
                  <button
                    type="button"
                    className="claim-select-btn"
                    onClick={() => {
                      onSelectClaim(claim.claim_id);
                    }}
                  >
                    {claim.claim_id}
                  </button>
                </td>
                <td data-label="Tier">
                  <ClaimTierBadge tier={claim.tier} />
                </td>
                <td data-label="Type">
                  <ClaimTypeBadge claimType={claim.claim_type} />
                </td>
                <td data-label="Status">
                  <ClaimStatusBadge status={claim.status} />
                </td>
                <td data-label="Decision">
                  <DecisionBadge decision={claim.decision} />
                </td>
                <td data-label="Claimed" className="amount-cell">
                  {formatUsd(claim.amount_claimed)}
                </td>
                <td data-label="Payout" className="amount-cell">
                  {claim.payout !== null ? formatUsd(claim.payout) : "—"}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function QueueBatchControls({
  concurrency,
  batchLimit,
  waitingCount,
  runningCount,
  isDispatching,
  onChangeConcurrency,
  onStartDispatch,
  onChangeBatchLimit,
  onRunBatch,
  onStopAll,
  onResetAll,
}: Readonly<{
  concurrency: number;
  batchLimit: number;
  waitingCount: number;
  runningCount: number;
  isDispatching: boolean;
  onChangeConcurrency: (n: number) => void;
  onStartDispatch: (n: number) => void;
  onChangeBatchLimit: (limit: number) => void;
  onRunBatch: (limit: number) => void;
  onStopAll: () => void;
  onResetAll: () => void;
}>) {
  return (
    <div className="topbar-controls">
      <label htmlFor="dispatch-concurrency-input" className="brand-subtitle">
        N:
      </label>
      <input
        id="dispatch-concurrency-input"
        type="number"
        min={1}
        max={25}
        className="concurrency-input mono-num"
        aria-label="Dispatch concurrency"
        value={concurrency}
        disabled={isDispatching}
        onChange={(e) => {
          const parsed = Number(e.target.value);
          if (!Number.isNaN(parsed)) {
            onChangeConcurrency(Math.max(1, Math.min(25, parsed)));
          }
        }}
      />
      <button
        type="button"
        className="btn-primary"
        disabled={isDispatching}
        onClick={() => {
          onStartDispatch(concurrency);
        }}
      >
        Start Dispatch (N={String(concurrency)})
      </button>
      <select
        id="batch-limit-select"
        className="handler-select"
        aria-label="Batch run size"
        value={String(batchLimit)}
        disabled={isDispatching}
        onChange={(e) => {
          onChangeBatchLimit(Number(e.target.value));
        }}
      >
        <option value="5">5 claims</option>
        <option value="10">10 claims</option>
        <option value="25">25 parallel</option>
        <option value="75">All waiting (75)</option>
      </select>
      <button
        type="button"
        className="btn-secondary"
        disabled={isDispatching || waitingCount === 0}
        onClick={() => {
          onRunBatch(batchLimit);
        }}
      >
        Run Batch ({String(Math.min(batchLimit, waitingCount))})
      </button>
      <button
        type="button"
        className="btn-rose"
        disabled={runningCount === 0}
        onClick={onStopAll}
      >
        {runningCount > 0 ? `Stop All (${String(runningCount)})` : "Stop All"}
      </button>
      <button
        type="button"
        className="btn-secondary"
        disabled={isDispatching}
        onClick={onResetAll}
      >
        Reset All
      </button>
    </div>
  );
}

export function ClaimsQueue({
  claims,
  selectedClaimId,
  checkedIds,
  activeWorkers,
  isDispatching,
  onSelectClaim,
  onToggleChecked,
  onSetCheckedIds,
  onStartDispatch,
  onRunSelected,
  onRunBatch,
  onStopAll,
  onResetSelected,
  onResetAll,
}: Readonly<ClaimsQueueProps>) {
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [tierFilter, setTierFilter] = useState<TierFilter>("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [batchLimit, setBatchLimit] = useState<number>(25);
  const [concurrency, setConcurrency] = useState<number>(3);

  const query = searchQuery.trim().toLowerCase();
  const filteredClaims = claims.filter((c) => {
    if (statusFilter !== "all" && c.status !== statusFilter) return false;
    if (tierFilter !== "all" && c.tier !== tierFilter) return false;
    if (!query) return true;
    return (
      c.claim_id.toLowerCase().includes(query) ||
      c.policy_id.toLowerCase().includes(query) ||
      c.summary.toLowerCase().includes(query)
    );
  });

  const waitingCount = claims.filter((c) => c.status === "waiting").length;
  const runningCount = Math.max(
    activeWorkers,
    claims.filter((c) => c.status === "in_progress").length,
  );
  const checkedSet = new Set(checkedIds);
  const allVisibleChecked =
    filteredClaims.length > 0 &&
    filteredClaims.every((c) => checkedSet.has(c.claim_id));

  const handleToggleAllVisible = () => {
    if (allVisibleChecked) {
      const visibleSet = new Set(filteredClaims.map((c) => c.claim_id));
      onSetCheckedIds(checkedIds.filter((id) => !visibleSet.has(id)));
    } else {
      const merged = new Set([
        ...checkedIds,
        ...filteredClaims.map((c) => c.claim_id),
      ]);
      onSetCheckedIds(Array.from(merged));
    }
  };

  return (
    <section className="panel" aria-label="Claims Queue">
      <div className="panel-header">
        <div>
          <h2>Claims Queue</h2>
          <p className="brand-subtitle">
            Showing {String(filteredClaims.length)} of {String(claims.length)}{" "}
            total claims
          </p>
        </div>
        <QueueBatchControls
          concurrency={concurrency}
          batchLimit={batchLimit}
          waitingCount={waitingCount}
          runningCount={runningCount}
          isDispatching={isDispatching}
          onChangeConcurrency={setConcurrency}
          onStartDispatch={onStartDispatch}
          onChangeBatchLimit={setBatchLimit}
          onRunBatch={onRunBatch}
          onStopAll={onStopAll}
          onResetAll={onResetAll}
        />
      </div>

      <div className="queue-toolbar">
        <input
          type="search"
          className="search-input"
          aria-label="Search claims"
          placeholder="Search claim ID, policy, or summary..."
          value={searchQuery}
          onChange={(e) => {
            setSearchQuery(e.target.value);
          }}
        />
        <select
          className="handler-select"
          aria-label="Filter by tier"
          value={tierFilter}
          onChange={(e) => {
            setTierFilter(e.target.value as TierFilter);
          }}
        >
          {TIER_FILTERS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
      </div>

      <div className="filter-tabs" role="group" aria-label="Filter queue">
        {STATUS_FILTERS.map((option) => (
          <button
            key={option.value}
            type="button"
            className={`filter-pill pill-${option.variant} ${statusFilter === option.value ? "active" : ""}`}
            aria-pressed={statusFilter === option.value}
            onClick={() => {
              setStatusFilter(option.value);
            }}
          >
            {option.value !== "all" ? (
              <span className="badge-dot" aria-hidden="true" />
            ) : null}
            <span>{option.label}</span>
          </button>
        ))}
      </div>

      {checkedIds.length > 0 ? (
        <div
          className="selection-bar"
          role="region"
          aria-label="Selected claims"
        >
          <span className="mono-num selection-count">
            {String(checkedIds.length)} selected
          </span>
          <div className="topbar-controls">
            <button
              type="button"
              className="btn-primary"
              disabled={isDispatching}
              onClick={() => {
                onRunSelected(checkedIds);
              }}
            >
              Run Selected ({String(checkedIds.length)})
            </button>
            <button
              type="button"
              className="btn-secondary"
              disabled={isDispatching}
              onClick={() => {
                onResetSelected(checkedIds);
              }}
            >
              Reset Selected ({String(checkedIds.length)})
            </button>
            <button
              type="button"
              className="btn-ghost"
              onClick={() => {
                onSetCheckedIds([]);
              }}
            >
              Clear
            </button>
          </div>
        </div>
      ) : null}

      <QueueTable
        claims={filteredClaims}
        selectedClaimId={selectedClaimId}
        checkedSet={checkedSet}
        allVisibleChecked={allVisibleChecked}
        onToggleAllVisible={handleToggleAllVisible}
        onToggleChecked={onToggleChecked}
        onSelectClaim={onSelectClaim}
      />
    </section>
  );
}
