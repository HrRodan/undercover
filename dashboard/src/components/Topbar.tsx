import type { ConfigVersionDetail, HandlerDetail } from "../types";

export type ActiveTab =
  | "workspace"
  | "inbox"
  | "payouts"
  | "scoreboard"
  | "improvement"
  | "configuration"
  | "settings";

export interface TopbarProps {
  activeTab: ActiveTab;
  effectiveTheme: "light" | "dark";
  pendingInboxCount: number;
  pendingProposalCount: number;
  currentHandler: HandlerDetail | null;
  activeConfig: ConfigVersionDetail | null;
  onSelectTab: (tab: ActiveTab) => void;
  onSignOut: () => void;
  onToggleTheme: () => void;
}

const NAV_TABS: readonly { id: ActiveTab; label: string }[] = [
  { id: "workspace", label: "Claims Workspace" },
  { id: "inbox", label: "Handler Inbox" },
  { id: "payouts", label: "Payouts Ledger" },
  { id: "scoreboard", label: "Scoreboard" },
  { id: "improvement", label: "Improvement" },
  { id: "configuration", label: "Configuration" },
  { id: "settings", label: "Settings" },
];

function shortModelName(model: string): string {
  const idx = model.lastIndexOf("/");
  return idx >= 0 ? model.slice(idx + 1) : model;
}

export function Topbar({
  activeTab,
  effectiveTheme,
  pendingInboxCount,
  pendingProposalCount,
  currentHandler,
  activeConfig,
  onSelectTab,
  onSignOut,
  onToggleTheme,
}: Readonly<TopbarProps>) {
  return (
    <header className="topbar">
      <div className="brand-group">
        <h1 className="brand-title">UnderCover</h1>
        {activeConfig ? (
          <button
            type="button"
            className="config-version-pill mono-num"
            title={`Active Claim Agent configuration: v${String(activeConfig.version)} (${activeConfig.model} · ${activeConfig.reasoning_effort})`}
            onClick={() => {
              onSelectTab("configuration");
            }}
          >
            v{String(activeConfig.version)} ·{" "}
            {shortModelName(activeConfig.model)}
          </button>
        ) : null}
      </div>

      <nav className="nav-tabs" aria-label="Main navigation">
        {NAV_TABS.map((item) => {
          const isCurrent = activeTab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              className={`nav-tab ${isCurrent ? "active" : ""}`}
              aria-current={isCurrent ? "page" : undefined}
              onClick={() => {
                onSelectTab(item.id);
              }}
            >
              {item.label}
              {item.id === "inbox" && pendingInboxCount > 0 ? (
                <span className="tab-pill pill-amber mono-num">
                  {String(pendingInboxCount)}
                </span>
              ) : null}
              {item.id === "improvement" && pendingProposalCount > 0 ? (
                <span className="tab-pill pill-amber mono-num">
                  {String(pendingProposalCount)}
                </span>
              ) : null}
            </button>
          );
        })}
      </nav>

      <div className="topbar-controls">
        {currentHandler ? (
          <div
            className="handler-identity"
            aria-label="Signed-in handler"
            title={`${currentHandler.name} — ${currentHandler.role}`}
          >
            <span className="handler-identity-name">{currentHandler.name}</span>
            <span className="brand-subtitle topbar-role-subtitle">
              {currentHandler.role}
            </span>
          </div>
        ) : null}

        <button type="button" className="btn-secondary" onClick={onToggleTheme}>
          {effectiveTheme === "light" ? "Dark mode" : "Light mode"}
        </button>

        <button type="button" className="btn-secondary" onClick={onSignOut}>
          Sign out
        </button>
      </div>
    </header>
  );
}
