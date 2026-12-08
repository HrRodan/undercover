import type {
  ClaimsManualResponse,
  InstructionsResponse,
  PolicyWordingResponse,
} from "../types";
import { SemanticBadge } from "./StatusBadge";

export interface InstructionsViewProps {
  instructions: InstructionsResponse;
  policyWording: PolicyWordingResponse | null;
  claimsManual: ClaimsManualResponse | null;
}

export function InstructionsView({
  instructions,
  policyWording,
  claimsManual,
}: Readonly<InstructionsViewProps>) {
  return (
    <div className="workspace">
      <div className="detail-stack">
        <section className="panel" aria-label="Agent Instructions">
          <div className="panel-header">
            <div>
              <h2>Claim Agent Instructions</h2>
              <p className="brand-subtitle">
                Active system prompt for the LangGraph Claim Agent
              </p>
            </div>
            <SemanticBadge label="Read only" variant="indigo" />
          </div>
          <pre className="code-well">
            {instructions.claim_instructions || instructions.instructions}
          </pre>
        </section>
      </div>

      <div className="detail-stack">
        <section className="panel" aria-label="Policy Wording">
          <div className="panel-header">
            <div>
              <h2>Policy Wording Reference</h2>
              <p className="brand-subtitle">
                Version {policyWording?.version ?? "2026.1"} — Contractual rules
              </p>
            </div>
            <SemanticBadge label="Active" variant="emerald" />
          </div>
          <pre className="code-well">{policyWording?.content ?? ""}</pre>
        </section>

        {claimsManual ? (
          <section className="panel" aria-label="Claims Manual">
            <div className="panel-header">
              <div>
                <h2>Claims Handling Manual</h2>
                <p className="brand-subtitle">
                  Version {claimsManual.version} — Internal handler guidelines
                </p>
              </div>
              <SemanticBadge label="Active" variant="cyan" />
            </div>
            <pre className="code-well">{claimsManual.content}</pre>
          </section>
        ) : null}
      </div>
    </div>
  );
}
