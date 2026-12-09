import { useState } from "react";
import { formatTimestamp, formatUsd } from "../api";
import type {
  ClaimSummary,
  HandlerDetail,
  HandlerInboxItem,
  InboxAction,
} from "../types";
import { InboxKindBadge, SemanticBadge } from "./StatusBadge";

export interface HandlerInboxProps {
  items: HandlerInboxItem[];
  claimsById: Record<string, ClaimSummary>;
  activeHandler: HandlerDetail | null;
  onRespond: (itemId: number, action: InboxAction, note: string) => void;
  onInspectClaim: (claimId: string) => void;
}

const RESOLUTION_LABELS: Record<string, string | undefined> = {
  approve: "Approved & Sent to Pay",
  send_back: "Sent Back to Agent",
  reject_decline: "Declined Claim",
  answer_question: "Answered Agent",
};

function PendingResponseForm({
  item,
  activeHandler,
  onRespond,
}: Readonly<{
  item: HandlerInboxItem;
  activeHandler: HandlerDetail | null;
  onRespond: (itemId: number, action: InboxAction, note: string) => void;
}>) {
  const [note, setNote] = useState("");
  const isQuestion = item.kind === "question";
  const canApprove = Boolean(activeHandler?.can_approve_over_limit);

  return (
    <div className="inbox-response-box">
      {!isQuestion && activeHandler && !canApprove ? (
        <p className="permission-notice" role="status">
          {activeHandler.name} ({activeHandler.role}) cannot sign off payouts
          over the approval limit. Only a handler authorized for over-limit
          payouts can approve and release payment.
        </p>
      ) : null}
      <label htmlFor={`inbox-note-${String(item.id)}`} className="meta-label">
        {isQuestion ? "Handler Answer" : "Handler Note (optional)"}
      </label>
      <textarea
        id={`inbox-note-${String(item.id)}`}
        className="note-textarea"
        rows={2}
        placeholder={
          isQuestion
            ? "Provide your answer so the Claim Agent can continue..."
            : "Optional note for the audit log or instructions if sending back..."
        }
        value={note}
        onChange={(e) => {
          setNote(e.target.value);
        }}
      />
      <div className="sign-off-btn-group">
        {isQuestion ? (
          <button
            type="button"
            className="btn-primary"
            disabled={!activeHandler || !note.trim()}
            onClick={() => {
              onRespond(item.id, "answer_question", note);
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
                onRespond(item.id, "reject_decline", note);
              }}
            >
              Decline Claim
            </button>
            <button
              type="button"
              className="btn-cyan"
              disabled={!activeHandler}
              onClick={() => {
                onRespond(item.id, "send_back", note);
              }}
            >
              Send Back to Agent
            </button>
            <button
              type="button"
              className="btn-emerald"
              disabled={!activeHandler || !canApprove}
              onClick={() => {
                onRespond(item.id, "approve", note);
              }}
            >
              Approve &amp; Pay
            </button>
          </>
        )}
      </div>
    </div>
  );
}

function ResolvedStatusBar({ item }: Readonly<{ item: HandlerInboxItem }>) {
  const actionKey = item.resolution_action ?? "";
  const label = RESOLUTION_LABELS[actionKey] ?? (actionKey || "Resolved");
  const variant =
    item.resolution_action === "reject_decline" ? "rose" : "emerald";
  return (
    <div className="inbox-resolved-bar">
      <SemanticBadge label={label} variant={variant} />
      <span className="brand-subtitle">
        {item.handler_name ?? item.handler_id ?? "Handler"} —{" "}
        {formatTimestamp(item.resolved_at)}
      </span>
      {item.handler_note ? (
        <span className="resolved-note">Note: {item.handler_note}</span>
      ) : null}
    </div>
  );
}

function InboxItemCard({
  item,
  claimSummary,
  activeHandler,
  onRespond,
  onInspectClaim,
}: Readonly<{
  item: HandlerInboxItem;
  claimSummary: ClaimSummary | undefined;
  activeHandler: HandlerDetail | null;
  onRespond: (itemId: number, action: InboxAction, note: string) => void;
  onInspectClaim: (claimId: string) => void;
}>) {
  return (
    <article className="inbox-card">
      <div className="inbox-card-head">
        <div className="inbox-title-group">
          <InboxKindBadge kind={item.kind} />
          <h3 className="inbox-card-title">
            <span className="mono-num">{item.claim_id}</span> —{" "}
            {item.prompt_title}
          </h3>
        </div>
        <div className="topbar-controls">
          {item.proposed_payout !== null ? (
            <span className="inbox-payout mono-num">
              {formatUsd(item.proposed_payout)}
            </span>
          ) : null}
          <button
            type="button"
            className="btn-secondary"
            onClick={() => {
              onInspectClaim(item.claim_id);
            }}
          >
            Inspect Claim
          </button>
        </div>
      </div>

      {claimSummary ? (
        <p className="brand-subtitle compact-text">
          Policy <span className="mono-num">{claimSummary.policy_id}</span> —{" "}
          {claimSummary.summary} (Claimed:{" "}
          <span className="mono-num">
            {formatUsd(claimSummary.amount_claimed)}
          </span>
          )
        </p>
      ) : null}

      <div className="inbox-body">
        <p className="compact-text">{item.prompt_body}</p>
        {item.policy_section ? (
          <p className="brand-subtitle compact-text">
            Policy reference: <strong>{item.policy_section}</strong>
          </p>
        ) : null}
      </div>

      {item.status === "pending" ? (
        <PendingResponseForm
          item={item}
          activeHandler={activeHandler}
          onRespond={onRespond}
        />
      ) : (
        <ResolvedStatusBar item={item} />
      )}
    </article>
  );
}

export function HandlerInbox({
  items,
  claimsById,
  activeHandler,
  onRespond,
  onInspectClaim,
}: Readonly<HandlerInboxProps>) {
  const [view, setView] = useState<"pending" | "resolved">("pending");
  const pendingItems = items.filter((i) => i.status === "pending");
  const resolvedItems = items.filter((i) => i.status === "resolved");
  const visible = view === "pending" ? pendingItems : resolvedItems;

  return (
    <div className="centered-stage">
      <section className="panel" aria-label="Handler Inbox">
        <div className="panel-header">
          <div>
            <h2>Handler Inbox</h2>
            <p className="brand-subtitle">
              Approve over-limit payouts, send claims back with notes, or answer
              agent clarification questions.
            </p>
          </div>
          <div className="filter-tabs compact-text" role="group">
            <button
              type="button"
              className={`filter-pill pill-amber ${view === "pending" ? "active" : ""}`}
              aria-pressed={view === "pending"}
              onClick={() => {
                setView("pending");
              }}
            >
              Pending ({String(pendingItems.length)})
            </button>
            <button
              type="button"
              className={`filter-pill pill-emerald ${view === "resolved" ? "active" : ""}`}
              aria-pressed={view === "resolved"}
              onClick={() => {
                setView("resolved");
              }}
            >
              Resolved ({String(resolvedItems.length)})
            </button>
          </div>
        </div>

        {visible.length === 0 ? (
          <p className="accent-callout">
            {view === "pending"
              ? "No claims are waiting for handler review right now."
              : "No resolved inbox items yet."}
          </p>
        ) : (
          <div className="detail-stack">
            {visible.map((item) => (
              <InboxItemCard
                key={item.id}
                item={item}
                claimSummary={claimsById[item.claim_id]}
                activeHandler={activeHandler}
                onRespond={onRespond}
                onInspectClaim={onInspectClaim}
              />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
