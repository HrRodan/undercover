import { formatTimestamp, formatUsd } from "../api";
import type { PaymentDetail } from "../types";
import { SemanticBadge } from "./StatusBadge";

export interface PayoutsViewProps {
  payments: PaymentDetail[];
  onInspectClaim: (claimId: string) => void;
}

export function PayoutsView({
  payments,
  onInspectClaim,
}: Readonly<PayoutsViewProps>) {
  const totalPaid = payments.reduce((sum, p) => sum + p.amount, 0);
  const handlerApprovedCount = payments.filter((p) => p.approved_by).length;
  const straightThroughCount = payments.length - handlerApprovedCount;

  return (
    <div className="centered-stage">
      <section className="panel" aria-label="Payouts Ledger">
        <div className="panel-header">
          <div>
            <h2>Payouts Ledger</h2>
            <p className="brand-subtitle">
              Database-enforced single-payout log persisted in Supabase
              (claim_id primary key).
            </p>
          </div>
          <div className="topbar-controls">
            <SemanticBadge
              label={`Auto-paid: ${String(straightThroughCount)}`}
              variant="emerald"
            />
            <SemanticBadge
              label={`Handler-approved: ${String(handlerApprovedCount)}`}
              variant="amber"
            />
            <span className="inbox-payout mono-num">
              {formatUsd(totalPaid)}
            </span>
          </div>
        </div>

        {payments.length === 0 ? (
          <p className="accent-callout">No payouts have been issued yet.</p>
        ) : (
          <div className="table-scroll">
            <table className="data-table payouts-table">
              <thead>
                <tr>
                  <th scope="col">Claim</th>
                  <th scope="col" className="amount-cell">
                    Amount Paid
                  </th>
                  <th scope="col">Authorization</th>
                  <th scope="col">Handler Note</th>
                  <th scope="col">Paid At</th>
                </tr>
              </thead>
              <tbody>
                {payments.map((payment) => (
                  <tr key={payment.claim_id} className="queue-row">
                    <td data-label="Claim">
                      <button
                        type="button"
                        className="claim-select-btn"
                        onClick={() => {
                          onInspectClaim(payment.claim_id);
                        }}
                      >
                        {payment.claim_id}
                      </button>
                    </td>
                    <td data-label="Amount Paid" className="amount-cell">
                      {formatUsd(payment.amount)}
                    </td>
                    <td data-label="Authorization">
                      {payment.approved_by ? (
                        <SemanticBadge
                          label={`${payment.approved_by_name ?? payment.approved_by} (${payment.approved_by})`}
                          variant="amber"
                        />
                      ) : (
                        <SemanticBadge
                          label="Straight-through"
                          variant="emerald"
                        />
                      )}
                    </td>
                    <td data-label="Handler Note">
                      {payment.handler_note ?? "—"}
                    </td>
                    <td data-label="Paid At" className="mono-num">
                      {formatTimestamp(payment.paid_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
