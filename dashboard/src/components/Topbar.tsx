import type { HandlerDetail } from "../types";

export type ActiveTab =
  "workspace" | "inbox" | "payouts" | "scoreboard" | "instructions";

export interface TopbarProps {
  activeTab: ActiveTab;
  theme: "light" | "dark";
  pendingInboxCount: number;
  currentHandler: HandlerDetail | null;
  onSelectTab: (tab: ActiveTab) => void;
  onSignOut: () => void;
  onToggleTheme: () => void;
}

export function Topbar({
  activeTab,
  theme,
  pendingInboxCount,
  currentHandler,
  onSelectTab,
  onSignOut,
  onToggleTheme,
}: Readonly<TopbarProps>) {
  return (
    <header className="topbar">
      <div className="brand-group">
        <h1 className="brand-title">UnderCover</h1>
        <span className="brand-subtitle">Claims Platform</span>
      </div>

      <nav className="nav-tabs" aria-label="Main navigation">
        <button
          type="button"
          className={`nav-tab ${activeTab === "workspace" ? "active" : ""}`}
          aria-current={activeTab === "workspace" ? "page" : undefined}
          onClick={() => {
            onSelectTab("workspace");
          }}
        >
          Claims Workspace
        </button>
        <button
          type="button"
          className={`nav-tab ${activeTab === "inbox" ? "active" : ""}`}
          aria-current={activeTab === "inbox" ? "page" : undefined}
          onClick={() => {
            onSelectTab("inbox");
          }}
        >
          Handler Inbox
          {pendingInboxCount > 0 ? (
            <span className="tab-pill pill-amber mono-num">
              {String(pendingInboxCount)}
            </span>
          ) : null}
        </button>
        <button
          type="button"
          className={`nav-tab ${activeTab === "payouts" ? "active" : ""}`}
          aria-current={activeTab === "payouts" ? "page" : undefined}
          onClick={() => {
            onSelectTab("payouts");
          }}
        >
          Payouts Ledger
        </button>
        <button
          type="button"
          className={`nav-tab ${activeTab === "scoreboard" ? "active" : ""}`}
          aria-current={activeTab === "scoreboard" ? "page" : undefined}
          onClick={() => {
            onSelectTab("scoreboard");
          }}
        >
          Scoreboard
        </button>
        <button
          type="button"
          className={`nav-tab ${activeTab === "instructions" ? "active" : ""}`}
          aria-current={activeTab === "instructions" ? "page" : undefined}
          onClick={() => {
            onSelectTab("instructions");
          }}
        >
          Agent Instructions
        </button>
      </nav>

      <div className="topbar-controls">
        {currentHandler ? (
          <div className="handler-identity" aria-label="Signed-in handler">
            <span className="handler-identity-name">{currentHandler.name}</span>
            <span className="brand-subtitle">{currentHandler.role}</span>
          </div>
        ) : null}

        <button type="button" className="btn-secondary" onClick={onToggleTheme}>
          {theme === "light" ? "Dark mode" : "Light mode"}
        </button>

        <button type="button" className="btn-secondary" onClick={onSignOut}>
          Sign out
        </button>
      </div>
    </header>
  );
}
