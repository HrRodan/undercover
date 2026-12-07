import { useState } from "react";
import { formatClaimType, formatTimestamp, formatUsd } from "../api";
import type {
  ClaimDetail as ClaimDetailModel,
  CustomerDetail,
  HandlerDetail,
  HandlerInboxItem,
  InboxAction,
  PolicyDetail,
} from "../types";
import { AgentSteps } from "./AgentSteps";
import { ClaimTelemetry } from "./ClaimTelemetry";
import {
  CategoryBadge,
  ClaimStatusBadge,
  ClaimTierBadge,
  DecisionBadge,
  InboxKindBadge,
  PaymentStatusBadge,
  SemanticBadge,
} from "./StatusBadge";

export interface ClaimDetailProps {
  claim: ClaimDetailModel | null;
  policy: PolicyDetail | null;
  customer: CustomerDetail | null;
  activeHandler: HandlerDetail | null;
  isDispatching: boolean;
  onRunAgent: (claimId: string) => void;
  onResetClaim: (claimId: string) => void;
  onRespondInbox: (itemId: number, action: InboxAction, note: string) => void;
  onBackToScoreboard?: () => void;
}

function InlineInboxActionBanner({
  item,
  activeHandler,
  onRespondInbox,
}: Readonly<{
  item: HandlerInboxItem;
  activeHandler: HandlerDetail | null;
  onRespondInbox: (itemId: number, action: InboxAction, note: string) => void;
}>) {
  const [note, setNote] = useState("");
  const isQuestion = item.kind === "question";

  return (
    <div
      className={`sign-off-banner ${isQuestion ? "banner-cyan" : ""}`}
      aria-label="Handler Action Required"
    >
      <div className="panel-header compact-header">
        <div className="inbox-title-group">
          <InboxKindBadge kind={item.kind} />
          <strong>{item.prompt_title}</strong>
        </div>
        {item.proposed_payout !== null ? (
          <span className="mono-num inbox-payout">
            {formatUsd(item.proposed_payout)}
          </span>
        ) : null}
      </div>
      <p className="compact-text">{item.prompt_body}</p>
      <label htmlFor={`detail-note-${String(item.id)}`} className="meta-label">
        {isQuestion ? "Handler Answer" : "Handler Note (optional)"}
      </label>
      <textarea
        id={`detail-note-${String(item.id)}`}
        className="note-textarea"
        rows={2}
        placeholder={
          isQuestion
            ? "Write your answer for the Claim Agent..."
            : "Optional note or instructions if sending back..."
        }
        value={note}
        onChange={(e) => {
          setNote(e.target.value);
        }}
      />
      <div className="sign-off-controls">
        <span className="brand-subtitle">
          Acting as:{" "}
          <strong>
            {activeHandler
              ? `${activeHandler.name} (${activeHandler.handler_id})`
              : "None"}
          </strong>
        </span>
        <div className="sign-off-btn-group">
          {isQuestion ? (
            <button
              type="button"
              className="btn-primary"
              disabled={!activeHandler || !note.trim()}
              onClick={() => {
                onRespondInbox(item.id, "answer_question", note);
                setNote("");
              }}
            >
              Send Answer to Agent
            </button>
          ) : (
            <>
              <button
                type="button"
                className="btn-rose"
                disabled={!activeHandler}
                onClick={() => {
                  onRespondInbox(item.id, "reject_decline", note);
                  setNote("");
                }}
              >
                Decline Claim
              </button>
              <button
                type="button"
                className="btn-cyan"
                disabled={!activeHandler}
                onClick={() => {
                  onRespondInbox(item.id, "send_back", note);
                  setNote("");
                }}
              >
                Send Back to Agent
              </button>
              <button
                type="button"
                className="btn-emerald"
                disabled={!activeHandler}
                onClick={() => {
                  onRespondInbox(item.id, "approve", note);
                  setNote("");
                }}
              >
                Approve &amp; Pay
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

function DecisionSection({
  claim,
}: Readonly<{
  claim: ClaimDetailModel;
}>) {
  return (
    <div className="section-block" aria-label="Agent Decision">
      <h3 className="section-title">Agent Decision &amp; Payout</h3>
      <div className="meta-grid">
        <div className="meta-item">
          <span className="meta-label">Decision</span>
          <div className="meta-value">
            <DecisionBadge decision={claim.decision} />
          </div>
        </div>
        <div className="meta-item">
          <span className="meta-label">Approved Payout</span>
          <span className="meta-value mono-num">
            {claim.payout !== null ? formatUsd(claim.payout) : "—"}
          </span>
        </div>
        <div className="meta-item">
          <span className="meta-label">Payment Status</span>
          <div className="meta-value">
            <PaymentStatusBadge paymentStatus={claim.payment_status} />
          </div>
        </div>
        <div className="meta-item">
          <span className="meta-label">Amount Paid</span>
          <span className="meta-value mono-num">
            {formatUsd(claim.amount_paid)}
          </span>
        </div>
        <div className="meta-item">
          <span className="meta-label">Policy Section</span>
          <span className="meta-value">{claim.policy_section ?? "—"}</span>
        </div>
        <div className="meta-item">
          <span className="meta-label">Signed Off By</span>
          <span className="meta-value mono-num">
            {claim.signed_off_by
              ? `${claim.signed_off_by} (${formatTimestamp(claim.signed_off_at)})`
              : "—"}
          </span>
        </div>
        <div className="meta-item">
          <span className="meta-label">Paid At</span>
          <span className="meta-value mono-num">
            {formatTimestamp(claim.payment?.paid_at ?? null)}
          </span>
        </div>
      </div>

      {claim.reason ? <p className="decision-reason">{claim.reason}</p> : null}
    </div>
  );
}

function HandlerNotesSection({ claim }: Readonly<{ claim: ClaimDetailModel }>) {
  if (claim.notes.length === 0) return null;
  return (
    <div className="section-block" aria-label="Handler Notes">
      <h3 className="section-title">Handler Notes &amp; Audit History</h3>
      <ul className="step-list">
        {claim.notes.map((entry) => (
          <li key={entry.id} className="step-item note-item">
            <div className="note-meta">
              <strong>
                {entry.handler_name} ({entry.handler_id})
              </strong>
              <SemanticBadge label={entry.action} variant="indigo" />
              <span className="brand-subtitle mono-num">
                {formatTimestamp(entry.created_at)}
              </span>
            </div>
            <p className="compact-text">{entry.note}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}

function PolicyAndCustomerSection({
  policy,
  customer,
}: Readonly<{
  policy: PolicyDetail | null;
  customer: CustomerDetail | null;
}>) {
  return (
    <div className="meta-grid">
      {policy ? (
        <div className="section-block">
          <div className="panel-header compact-header">
            <h3 className="section-title compact-text">
              Policy &amp; Plan Coverage
            </h3>
            <SemanticBadge label={policy.status} variant="emerald" />
          </div>
          <div className="meta-grid">
            <div className="meta-item">
              <span className="meta-label">Policy ID</span>
              <span className="meta-value mono-num">{policy.policy_id}</span>
            </div>
            <div className="meta-item">
              <span className="meta-label">Plan</span>
              <span className="meta-value">{policy.plan_details.name}</span>
            </div>
            <div className="meta-item">
              <span className="meta-label">Trip Destination</span>
              <span className="meta-value">{policy.trip.destination}</span>
            </div>
            <div className="meta-item">
              <span className="meta-label">Covered Trip Dates</span>
              <span className="meta-value mono-num">
                {policy.trip.departs_on} to {policy.trip.returns_on}
              </span>
            </div>
            <div className="meta-item">
              <span className="meta-label">Deductible</span>
              <span className="meta-value mono-num">
                {formatUsd(policy.plan_details.deductible)}
              </span>
            </div>
            <div className="meta-item">
              <span className="meta-label">Per-Item Limit</span>
              <span className="meta-value mono-num">
                {formatUsd(policy.plan_details.per_item_limit)}
              </span>
            </div>
          </div>
        </div>
      ) : null}

      {customer ? (
        <div className="section-block">
          <h3 className="section-title">Customer &amp; Claim History</h3>
          <div className="meta-grid">
            <div className="meta-item">
              <span className="meta-label">Customer</span>
              <span className="meta-value">
                {customer.name} ({customer.customer_id})
              </span>
            </div>
            <div className="meta-item">
              <span className="meta-label">Prior Claims</span>
              <span className="meta-value mono-num">
                {String(customer.previous_claims.length)}
              </span>
            </div>
          </div>
          {customer.previous_claims.length > 0 ? (
            <ul className="history-list">
              {customer.previous_claims.map((prev) => (
                <li key={prev.claim_id}>
                  <span className="mono-num">{prev.claim_id}</span> (
                  {prev.filed_on}): {prev.summary} —{" "}
                  <span className="mono-num">
                    {formatUsd(prev.amount_paid)}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="history-empty">No prior claims on file.</p>
          )}
        </div>
      ) : null}
    </div>
  );
}

export function ClaimDetail({
  claim,
  policy,
  customer,
  activeHandler,
  isDispatching,
  onRunAgent,
  onResetClaim,
  onRespondInbox,
  onBackToScoreboard,
}: Readonly<ClaimDetailProps>) {
  if (!claim) {
    return (
      <section className="panel" aria-label="Claim Detail">
        <p className="accent-callout">
          Select a claim from the queue to inspect its full record.
        </p>
      </section>
    );
  }

  const isEvalCopy = claim.is_eval_copy;
  const isBusy = isDispatching || claim.status === "in_progress";
  const hasRunBefore =
    claim.decision !== null ||
    claim.status === "decided" ||
    claim.status === "waiting_for_sign_off" ||
    claim.status === "waiting_for_handler";
  let runButtonLabel = "Run Agent";
  if (isBusy) {
    runButtonLabel = "Running...";
  } else if (hasRunBefore) {
    runButtonLabel = "Rerun Agent";
  }

  return (
    <section className="panel" aria-label="Claim Detail">
      <div className="panel-header">
        <div>
          <h2>
            <span className="mono-num">{claim.claim_id}</span> — {claim.summary}
          </h2>
          <p className="brand-subtitle">
            {formatClaimType(claim.claim_type)} in {claim.incident_location} on{" "}
            <span className="mono-num">{claim.incident_date}</span>
          </p>
        </div>
        <div className="topbar-controls">
          {isEvalCopy ? (
            <>
              <SemanticBadge
                label="Evaluation Copy (Read-Only)"
                variant="indigo"
              />
              {onBackToScoreboard ? (
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={onBackToScoreboard}
                >
                  Back to Scoreboard
                </button>
              ) : null}
            </>
          ) : (
            <>
              <ClaimTierBadge tier={claim.tier} />
              <ClaimStatusBadge status={claim.status} />
              <button
                type="button"
                className="btn-secondary"
                disabled={isBusy}
                onClick={() => {
                  onResetClaim(claim.claim_id);
                }}
              >
                Reset Claim
              </button>
              <button
                type="button"
                className="btn-primary"
                disabled={isBusy}
                onClick={() => {
                  onRunAgent(claim.claim_id);
                }}
              >
                {runButtonLabel}
              </button>
            </>
          )}
        </div>
      </div>

      <div className="detail-stack">
        {!isEvalCopy && claim.pending_inbox_item ? (
          <InlineInboxActionBanner
            item={claim.pending_inbox_item}
            activeHandler={activeHandler}
            onRespondInbox={onRespondInbox}
          />
        ) : null}

        <DecisionSection claim={claim} />
        <ClaimTelemetry claim={claim} />
        <HandlerNotesSection claim={claim} />
        <AgentSteps steps={claim.steps} status={claim.status} />

        <div className="section-block">
          <h3 className="section-title">Customer Story</h3>
          <p className="compact-text">{claim.story}</p>
        </div>

        <div className="section-block">
          <h3 className="section-title">
            Claimed Items (Total:{" "}
            <span className="mono-num">{formatUsd(claim.amount_claimed)}</span>)
          </h3>
          <div className="table-scroll">
            <table className="data-table items-table">
              <thead>
                <tr>
                  <th scope="col">Description</th>
                  <th scope="col">Category</th>
                  <th scope="col" className="amount-cell">
                    Amount
                  </th>
                </tr>
              </thead>
              <tbody>
                {claim.items.map((item) => (
                  <tr key={item.description}>
                    <td data-label="Description">{item.description}</td>
                    <td data-label="Category">
                      <CategoryBadge category={item.category} />
                    </td>
                    <td data-label="Amount" className="amount-cell">
                      {formatUsd(item.amount)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="section-block">
          <h3 className="section-title">Supporting Documents</h3>
          <div className="detail-stack">
            {claim.documents.map((doc) => (
              <div key={doc.name}>
                <div className="doc-header">
                  <strong>{doc.name}</strong>
                  <CategoryBadge category={doc.type} />
                </div>
                <pre className="code-well doc-pre">{doc.content}</pre>
              </div>
            ))}
          </div>
        </div>

        <PolicyAndCustomerSection policy={policy} customer={customer} />
      </div>
    </section>
  );
}
