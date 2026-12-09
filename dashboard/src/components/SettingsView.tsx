import { useState } from "react";
import { formatTimestamp, formatUsd } from "../api";
import type {
  AllowedModelDetail,
  HandlerDetail,
  PlatformSettingsDetail,
  ThemePreference,
  UpdateSettingsRequest,
} from "../types";
import { ConfirmDialog } from "./ConfirmDialog";
import { SemanticBadge } from "./StatusBadge";

export interface SettingsViewProps {
  settings: PlatformSettingsDetail | null;
  allowedModels: AllowedModelDetail[];
  currentHandler: HandlerDetail | null;
  themePreference: ThemePreference;
  isBusy: boolean;
  onSaveSettings: (payload: UpdateSettingsRequest) => Promise<void>;
  onChangeTheme: (pref: ThemePreference) => void;
}

function toDraft(s: PlatformSettingsDetail): UpdateSettingsRequest {
  return {
    payout_approval_limit: s.payout_approval_limit,
    objective_accuracy: s.objective_accuracy,
    objective_grade: s.objective_grade,
    noise_accuracy: s.noise_accuracy,
    noise_grade: s.noise_grade,
    noise_cost_per_claim: s.noise_cost_per_claim,
    noise_seconds_per_claim: s.noise_seconds_per_claim,
    tolerance_accuracy: s.tolerance_accuracy,
    tolerance_grade: s.tolerance_grade,
    tolerance_cost_per_claim: s.tolerance_cost_per_claim,
    tolerance_seconds_per_claim: s.tolerance_seconds_per_claim,
    round_spending_limit_usd: s.round_spending_limit_usd,
    improver_eval_concurrency: s.improver_eval_concurrency,
    default_auto_rounds: s.default_auto_rounds,
  };
}

function NumericField({
  id,
  label,
  value,
  step,
  min,
  max,
  disabled,
  onChange,
}: Readonly<{
  id: string;
  label: string;
  value: number;
  step: number;
  min: number;
  max?: number;
  disabled: boolean;
  onChange: (val: number) => void;
}>) {
  return (
    <div className="form-field">
      <label htmlFor={id} className="meta-label">
        {label}
      </label>
      <input
        id={id}
        type="number"
        className="text-input mono-num"
        value={String(value)}
        step={step}
        min={min}
        max={max}
        disabled={disabled}
        onChange={(e) => {
          const parsed = Number(e.target.value);
          if (!Number.isNaN(parsed)) onChange(parsed);
        }}
      />
    </div>
  );
}

function NoiseToleranceGrid({
  draft,
  canEdit,
  onPatch,
}: Readonly<{
  draft: UpdateSettingsRequest;
  canEdit: boolean;
  onPatch: (patch: Partial<UpdateSettingsRequest>) => void;
}>) {
  return (
    <div className="section-block">
      <h3 className="section-title">Noise &amp; Tolerance Thresholds</h3>
      <p
        className="brand-subtitle compact-text"
        style={{ marginBottom: "10px" }}
      >
        Accuracy and grade compare as absolute differences; cost and time
        compare as fractions of the current version (0.15 = 15%, 1.0 = double).
      </p>
      <div className="settings-grid">
        <NumericField
          id="set-noise-acc"
          label="Noise: Accuracy"
          value={draft.noise_accuracy}
          step={0.01}
          min={0}
          max={1}
          disabled={!canEdit}
          onChange={(v) => {
            onPatch({ noise_accuracy: v });
          }}
        />
        <NumericField
          id="set-tol-acc"
          label="Tolerance: Accuracy"
          value={draft.tolerance_accuracy}
          step={0.01}
          min={0}
          max={1}
          disabled={!canEdit}
          onChange={(v) => {
            onPatch({ tolerance_accuracy: v });
          }}
        />
        <NumericField
          id="set-noise-grade"
          label="Noise: Grade"
          value={draft.noise_grade}
          step={0.05}
          min={0}
          max={3}
          disabled={!canEdit}
          onChange={(v) => {
            onPatch({ noise_grade: v });
          }}
        />
        <NumericField
          id="set-tol-grade"
          label="Tolerance: Grade"
          value={draft.tolerance_grade}
          step={0.05}
          min={0}
          max={3}
          disabled={!canEdit}
          onChange={(v) => {
            onPatch({ tolerance_grade: v });
          }}
        />
        <NumericField
          id="set-noise-cost"
          label="Noise: Cost / Claim"
          value={draft.noise_cost_per_claim}
          step={0.05}
          min={0}
          max={10}
          disabled={!canEdit}
          onChange={(v) => {
            onPatch({ noise_cost_per_claim: v });
          }}
        />
        <NumericField
          id="set-tol-cost"
          label="Tolerance: Cost / Claim"
          value={draft.tolerance_cost_per_claim}
          step={0.05}
          min={0}
          max={10}
          disabled={!canEdit}
          onChange={(v) => {
            onPatch({ tolerance_cost_per_claim: v });
          }}
        />
        <NumericField
          id="set-noise-time"
          label="Noise: Time / Claim"
          value={draft.noise_seconds_per_claim}
          step={0.05}
          min={0}
          max={10}
          disabled={!canEdit}
          onChange={(v) => {
            onPatch({ noise_seconds_per_claim: v });
          }}
        />
        <NumericField
          id="set-tol-time"
          label="Tolerance: Time / Claim"
          value={draft.tolerance_seconds_per_claim}
          step={0.05}
          min={0}
          max={10}
          disabled={!canEdit}
          onChange={(v) => {
            onPatch({ tolerance_seconds_per_claim: v });
          }}
        />
      </div>
    </div>
  );
}

function AllowedModelsSection({
  allowedModels,
}: Readonly<{ allowedModels: AllowedModelDetail[] }>) {
  return (
    <section className="panel" aria-label="Allowed Models">
      <div className="panel-header compact-header">
        <div>
          <h3>Allowed Claim Agent Models</h3>
          <p className="brand-subtitle">
            Managed in data/allowed_models.json (read-only). The improver cannot
            propose models or reasoning efforts outside this list.
          </p>
        </div>
        <SemanticBadge label="Read only" variant="indigo" />
      </div>
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">Model ID</th>
              <th scope="col">Reasoning Efforts</th>
              <th scope="col" className="amount-cell">
                Input / 1M Tokens
              </th>
              <th scope="col" className="amount-cell">
                Output / 1M Tokens
              </th>
            </tr>
          </thead>
          <tbody>
            {allowedModels.map((m) => (
              <tr key={m.model}>
                <td className="mono-num">{m.model}</td>
                <td className="mono-num">{m.reasoning_efforts.join(", ")}</td>
                <td className="amount-cell">
                  {formatUsd(m.input_price_per_million)}
                </td>
                <td className="amount-cell">
                  {formatUsd(m.output_price_per_million)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function OperationalSettingsGrid({
  draft,
  canEdit,
  onPatch,
}: Readonly<{
  draft: UpdateSettingsRequest;
  canEdit: boolean;
  onPatch: (patch: Partial<UpdateSettingsRequest>) => void;
}>) {
  return (
    <div className="section-block">
      <h3 className="section-title">
        Operational Limits &amp; Business Objectives
      </h3>
      <div className="settings-grid">
        <NumericField
          id="set-approval-limit"
          label="Payout Approval Limit (USD)"
          value={draft.payout_approval_limit}
          step={50}
          min={1}
          disabled={!canEdit}
          onChange={(v) => {
            onPatch({ payout_approval_limit: v });
          }}
        />
        <NumericField
          id="set-obj-acc"
          label="Objective: Held-Out Accuracy Floor (0–1)"
          value={draft.objective_accuracy}
          step={0.05}
          min={0}
          max={1}
          disabled={!canEdit}
          onChange={(v) => {
            onPatch({ objective_accuracy: v });
          }}
        />
        <NumericField
          id="set-obj-grade"
          label="Objective: Held-Out Grade Floor (0–3)"
          value={draft.objective_grade}
          step={0.1}
          min={0}
          max={3}
          disabled={!canEdit}
          onChange={(v) => {
            onPatch({ objective_grade: v });
          }}
        />
        <NumericField
          id="set-spending-limit"
          label="Spending Limit per Round (USD)"
          value={draft.round_spending_limit_usd}
          step={0.1}
          min={0.05}
          disabled={!canEdit}
          onChange={(v) => {
            onPatch({ round_spending_limit_usd: v });
          }}
        />
        <NumericField
          id="set-eval-concurrency"
          label="Improver Eval Concurrency (1–25)"
          value={draft.improver_eval_concurrency}
          step={1}
          min={1}
          max={25}
          disabled={!canEdit}
          onChange={(v) => {
            onPatch({ improver_eval_concurrency: Math.round(v) });
          }}
        />
        <NumericField
          id="set-auto-rounds"
          label="Default Auto Mode Rounds (1–10)"
          value={draft.default_auto_rounds}
          step={1}
          min={1}
          max={10}
          disabled={!canEdit}
          onChange={(v) => {
            onPatch({ default_auto_rounds: Math.round(v) });
          }}
        />
      </div>
    </div>
  );
}

export function SettingsView({
  settings,
  allowedModels,
  currentHandler,
  themePreference,
  isBusy,
  onSaveSettings,
  onChangeTheme,
}: Readonly<SettingsViewProps>) {
  const [draft, setDraft] = useState<UpdateSettingsRequest | null>(
    settings ? toDraft(settings) : null,
  );
  const [confirmOpen, setConfirmOpen] = useState(false);

  const canEdit = Boolean(currentHandler?.can_approve_over_limit);
  const activeDraft = draft ?? (settings ? toDraft(settings) : null);

  const patchDraft = (patch: Partial<UpdateSettingsRequest>) => {
    if (!activeDraft) return;
    setDraft({ ...activeDraft, ...patch });
  };

  return (
    <div className="scoreboard-stage">
      <div className="detail-stack">
        <section className="panel" aria-label="Platform Settings">
          <div className="panel-header">
            <div>
              <h2>Settings</h2>
              <p className="brand-subtitle">
                Configure payout approval thresholds, held-out business
                objectives, noise/tolerance gates, spending limits, and
                appearance.
              </p>
            </div>
            {settings?.updated_at ? (
              <span className="brand-subtitle mono-num">
                Last updated by {settings.updated_by_name ?? "System"} ·{" "}
                {formatTimestamp(settings.updated_at)}
              </span>
            ) : null}
          </div>

          {currentHandler && !canEdit ? (
            <p className="permission-notice" role="status">
              {currentHandler.name} ({currentHandler.role}) has read-only access
              to platform settings. Only handlers authorized to sign off
              over-limit payouts may change settings.
            </p>
          ) : null}

          <div className="section-block" style={{ marginTop: "14px" }}>
            <div className="panel-header compact-header">
              <div>
                <h3 className="section-title compact-text">Appearance</h3>
                <p className="brand-subtitle compact-text">
                  Saved per browser. Choose Light, Dark, or match your computer.
                </p>
              </div>
              <div
                className="filter-tabs compact-text"
                role="group"
                aria-label="Appearance preference"
              >
                {(["light", "dark", "system"] as const).map((pref) => (
                  <button
                    key={pref}
                    type="button"
                    className={`filter-pill ${themePreference === pref ? "active" : ""}`}
                    aria-pressed={themePreference === pref}
                    onClick={() => {
                      onChangeTheme(pref);
                    }}
                  >
                    {pref.charAt(0).toUpperCase() + pref.slice(1)}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {activeDraft ? (
            <div className="detail-stack" style={{ marginTop: "14px" }}>
              <OperationalSettingsGrid
                draft={activeDraft}
                canEdit={canEdit}
                onPatch={patchDraft}
              />
              <NoiseToleranceGrid
                draft={activeDraft}
                canEdit={canEdit}
                onPatch={patchDraft}
              />

              <div className="settings-actions">
                <button
                  type="button"
                  className="btn-secondary"
                  disabled={!canEdit || isBusy || !settings}
                  onClick={() => {
                    if (settings) setDraft(toDraft(settings));
                  }}
                >
                  Reset changes
                </button>
                <button
                  type="button"
                  className="btn-primary"
                  disabled={!canEdit || isBusy}
                  onClick={() => {
                    setConfirmOpen(true);
                  }}
                >
                  Save settings
                </button>
              </div>
            </div>
          ) : (
            <p className="accent-callout">Loading settings...</p>
          )}
        </section>

        <AllowedModelsSection allowedModels={allowedModels} />
      </div>

      <ConfirmDialog
        open={confirmOpen}
        title="Save Platform Settings"
        description="Updated approval limits apply immediately to the next recorded claim decision. Improvement settings apply to the next round started."
        confirmLabel="Save settings"
        confirmVariant="primary"
        isBusy={isBusy}
        onCancel={() => {
          setConfirmOpen(false);
        }}
        onConfirm={() => {
          if (!activeDraft) return;
          void onSaveSettings(activeDraft).then(() => {
            setConfirmOpen(false);
          });
        }}
      />
    </div>
  );
}
