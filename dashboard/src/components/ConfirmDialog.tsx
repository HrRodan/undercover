import { type ReactNode, useEffect } from "react";

export interface ConfirmDialogProps {
  open: boolean;
  title: string;
  description: string;
  confirmLabel: string;
  confirmVariant?: "primary" | "emerald" | "rose";
  isBusy?: boolean;
  children?: ReactNode;
  onConfirm: () => void;
  onCancel: () => void;
}

const BUTTON_CLASS: Record<"primary" | "emerald" | "rose", string> = {
  primary: "btn-primary",
  emerald: "btn-emerald",
  rose: "btn-rose",
};

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel,
  confirmVariant = "primary",
  isBusy = false,
  children,
  onConfirm,
  onCancel,
}: Readonly<ConfirmDialogProps>) {
  useEffect(() => {
    if (!open) return;
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !isBusy) {
        onCancel();
      }
    };
    window.addEventListener("keydown", handleKey);
    return () => {
      window.removeEventListener("keydown", handleKey);
    };
  }, [open, isBusy, onCancel]);

  if (!open) return null;

  return (
    <div className="modal-backdrop" role="presentation">
      <div
        className="modal-dialog panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="confirm-dialog-title"
      >
        <div className="panel-header compact-header">
          <h3 id="confirm-dialog-title">{title}</h3>
        </div>
        <p className="compact-text">{description}</p>
        {children ? <div className="modal-body">{children}</div> : null}
        <div className="modal-actions">
          <button
            type="button"
            className="btn-secondary"
            disabled={isBusy}
            onClick={onCancel}
          >
            Cancel
          </button>
          <button
            type="button"
            className={BUTTON_CLASS[confirmVariant]}
            disabled={isBusy}
            onClick={onConfirm}
          >
            {isBusy ? "Working..." : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
