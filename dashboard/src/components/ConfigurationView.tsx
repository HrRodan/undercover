import { useEffect, useState } from "react";
import { fetchConfigDiff } from "../api";
import type {
  ClaimsManualResponse,
  ConfigDiffResponse,
  ConfigRollbackDetail,
  ConfigVersionDetail,
  HandlerDetail,
  PolicyWordingResponse,
} from "../types";
import {
  ActiveVersionBanner,
  ReferenceDocsSection,
  RollbacksAuditSection,
  VersionHistoryTable,
} from "./ConfigurationSections";
import { ConfirmDialog } from "./ConfirmDialog";
import { DiffView } from "./DiffView";

export interface ConfigurationViewProps {
  versions: ConfigVersionDetail[];
  rollbacks: ConfigRollbackDetail[];
  currentHandler: HandlerDetail | null;
  policyWording: PolicyWordingResponse | null;
  claimsManual: ClaimsManualResponse | null;
  isBusy: boolean;
  onRollback: (version: number, reason: string) => Promise<void>;
}

function buildMetaChanges(diff: ConfigDiffResponse) {
  return [
    { label: "Model", before: diff.from_model, after: diff.to_model },
    {
      label: "Reasoning",
      before: diff.from_reasoning_effort,
      after: diff.to_reasoning_effort,
    },
  ];
}

function RollbackConfirmModal({
  activeVersion,
  target,
  reason,
  preview,
  isBusy,
  onChangeReason,
  onCancel,
  onConfirm,
}: Readonly<{
  activeVersion: number;
  target: ConfigVersionDetail | null;
  reason: string;
  preview: ConfigDiffResponse | null;
  isBusy: boolean;
  onChangeReason: (val: string) => void;
  onCancel: () => void;
  onConfirm: () => void;
}>) {
  const targetVer = target ? String(target.version) : "";
  return (
    <ConfirmDialog
      open={target !== null}
      title={
        target
          ? `Roll back to Configuration v${targetVer}`
          : "Roll back Configuration"
      }
      description={
        target
          ? `Switch active Claim Agent configuration from v${String(activeVersion)} to v${targetVer} (${target.model} · ${target.reasoning_effort}).`
          : ""
      }
      confirmLabel={
        target ? `Confirm Rollback to v${targetVer}` : "Confirm Rollback"
      }
      confirmVariant="rose"
      isBusy={isBusy}
      onCancel={onCancel}
      onConfirm={onConfirm}
    >
      <div className="detail-stack">
        <div className="form-field">
          <label htmlFor="rollback-reason-input" className="meta-label">
            Rollback reason
          </label>
          <input
            id="rollback-reason-input"
            type="text"
            className="text-input"
            placeholder="Explain why you are rolling back..."
            value={reason}
            onChange={(e) => {
              onChangeReason(e.target.value);
            }}
          />
        </div>
        {preview ? (
          <DiffView
            title={`Changes applied by rollback (v${String(preview.from_version)} -> v${String(preview.to_version)})`}
            diff={preview.diff}
            metadataChanges={buildMetaChanges(preview)}
          />
        ) : null}
      </div>
    </ConfirmDialog>
  );
}

export function ConfigurationView({
  versions,
  rollbacks,
  currentHandler,
  policyWording,
  claimsManual,
  isBusy,
  onRollback,
}: Readonly<ConfigurationViewProps>) {
  const active = versions.find((v) => v.is_current) ?? versions.at(0) ?? null;
  const latest = versions.at(0) ?? null;
  const second = versions.at(1) ?? null;
  const initialTo = latest ? latest.version : 1;
  const initialFrom = latest?.parent_version ?? second?.version ?? initialTo;

  const [fromVer, setFromVer] = useState<number>(initialFrom);
  const [toVer, setToVer] = useState<number>(initialTo);
  const [diffData, setDiffData] = useState<ConfigDiffResponse | null>(null);
  const [diffError, setDiffError] = useState<string | null>(null);
  const [rollbackTarget, setRollbackTarget] =
    useState<ConfigVersionDetail | null>(null);
  const [rollbackReason, setRollbackReason] = useState("");
  const [rollbackPreview, setRollbackPreview] =
    useState<ConfigDiffResponse | null>(null);

  const canRollback = Boolean(currentHandler?.can_approve_over_limit);

  useEffect(() => {
    if (versions.length === 0) return;
    let cancelled = false;
    void fetchConfigDiff(fromVer, toVer)
      .then((res) => {
        if (!cancelled) {
          setDiffData(res);
          setDiffError(null);
        }
      })
      .catch(() => {
        if (!cancelled) setDiffError("Unable to load configuration diff.");
      });
    return () => {
      cancelled = true;
    };
  }, [fromVer, toVer, versions.length]);

  if (!active) {
    return (
      <section className="panel" aria-label="Configuration">
        <h2>Configuration</h2>
        <p className="accent-callout">No configuration versions loaded yet.</p>
      </section>
    );
  }

  const openRollbackDialog = (target: ConfigVersionDetail) => {
    setRollbackTarget(target);
    setRollbackReason("");
    setRollbackPreview(null);
    void fetchConfigDiff(active.version, target.version)
      .then(setRollbackPreview)
      .catch(() => null);
  };

  return (
    <div className="scoreboard-stage">
      <div className="detail-stack">
        <ActiveVersionBanner active={active} />

        <VersionHistoryTable
          versions={versions}
          canRollback={canRollback}
          isBusy={isBusy}
          onSelectDiff={(f, t) => {
            setFromVer(f);
            setToVer(t);
          }}
          onRequestRollback={openRollbackDialog}
        />

        <section className="panel" aria-label="Compare Configuration Versions">
          <div className="panel-header">
            <div>
              <h3>Version Comparison &amp; Diff</h3>
              <p className="brand-subtitle">
                Compare any two configuration versions side-by-side or unified.
              </p>
            </div>
            <div className="eval-launcher">
              <div className="eval-control-group">
                <label htmlFor="diff-from-select" className="meta-label">
                  From version
                </label>
                <select
                  id="diff-from-select"
                  className="handler-select"
                  value={String(fromVer)}
                  onChange={(e) => {
                    setFromVer(Number(e.target.value));
                  }}
                >
                  {versions.map((v) => (
                    <option key={v.version} value={String(v.version)}>
                      v{String(v.version)} ({v.model})
                    </option>
                  ))}
                </select>
              </div>
              <div className="eval-control-group">
                <label htmlFor="diff-to-select" className="meta-label">
                  To version
                </label>
                <select
                  id="diff-to-select"
                  className="handler-select"
                  value={String(toVer)}
                  onChange={(e) => {
                    setToVer(Number(e.target.value));
                  }}
                >
                  {versions.map((v) => (
                    <option key={v.version} value={String(v.version)}>
                      v{String(v.version)} ({v.model})
                    </option>
                  ))}
                </select>
              </div>
            </div>
          </div>

          {diffError ? (
            <div role="alert" className="error-banner">
              {diffError}
            </div>
          ) : null}

          {diffData ? (
            <DiffView
              title={`Configuration Diff: v${String(diffData.from_version)} -> v${String(diffData.to_version)}`}
              diff={diffData.diff}
              metadataChanges={buildMetaChanges(diffData)}
            />
          ) : null}
        </section>

        <RollbacksAuditSection rollbacks={rollbacks} />

        <ReferenceDocsSection
          active={active}
          policyWording={policyWording}
          claimsManual={claimsManual}
        />
      </div>

      <RollbackConfirmModal
        activeVersion={active.version}
        target={rollbackTarget}
        reason={rollbackReason}
        preview={rollbackPreview}
        isBusy={isBusy}
        onChangeReason={setRollbackReason}
        onCancel={() => {
          setRollbackTarget(null);
        }}
        onConfirm={() => {
          if (!rollbackTarget) return;
          void onRollback(rollbackTarget.version, rollbackReason).then(() => {
            setRollbackTarget(null);
          });
        }}
      />
    </div>
  );
}
