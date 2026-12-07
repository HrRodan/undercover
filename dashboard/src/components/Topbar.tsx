import type { HandlerDetail } from "../types";

export type ActiveTab =
  "workspace" | "inbox" | "payouts" | "scoreboard" | "instructions";

export interface TopbarProps {
  activeTab: ActiveTab;
  theme: "light" | "dark";
  pendingInboxCount: number;
  paymentsCount: number;
  evaluationsCount: number;
  handlers: HandlerDetail[];
  activeHandlerId: string;
  onSelectTab: (tab: ActiveTab) => void;
  onSelectHandler: (handlerId: string) => void;
  onToggleTheme: () => void;
}

export function Topbar({
  activeTab,
  theme,
  pendingInboxCount,
  paymentsCount,
  evaluationsCount,
  handlers,
  activeHandlerId,
  onSelectTab,
  onSelectHandler,
  onToggleTheme,
}: Readonly<TopbarProps>) {
  return (
    <header className="topbar">
      <div className="brand-group">
        <h1 className="brand-title">UnderCover</h1>
        <span className="brand-subtitle">Durable Claims Platform</span>
      </div>

      <nav className="nav-tabs" aria-label="Main navigation">
        <button
          type="button"
          className={`nav-tab ${activeTab === "workspace" ? "active" : ""}`}
          onClick={() => {
            onSelectTab("workspace");
          }}
        >
          Claims Workspace
        </button>
        <button
          type="button"
          className={`nav-tab ${activeTab === "inbox" ? "active" : ""}`}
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
          onClick={() => {
            onSelectTab("payouts");
          }}
        >
          Payouts Ledger ({String(paymentsCount)})
        </button>
        <button
          type="button"
          className={`nav-tab ${activeTab === "scoreboard" ? "active" : ""}`}
          onClick={() => {
            onSelectTab("scoreboard");
          }}
        >
          Scoreboard
          {evaluationsCount > 0 ? (
            <span className="tab-pill pill-indigo mono-num">
              {String(evaluationsCount)}
            </span>
          ) : null}
        </button>
        <button
          type="button"
          className={`nav-tab ${activeTab === "instructions" ? "active" : ""}`}
          onClick={() => {
            onSelectTab("instructions");
          }}
        >
          Agent Instructions
        </button>
      </nav>

      <div className="topbar-controls">
        <label htmlFor="active-handler-select" className="brand-subtitle">
          Handler:
        </label>
        <select
          id="active-handler-select"
          aria-label="Active handler"
          className="handler-select"
          value={activeHandlerId}
          onChange={(e) => {
            onSelectHandler(e.target.value);
          }}
        >
          {handlers.map((h) => (
            <option key={h.handler_id} value={h.handler_id}>
              {h.name} ({h.handler_id})
            </option>
          ))}
        </select>

        <button type="button" className="btn-secondary" onClick={onToggleTheme}>
          {theme === "light" ? "Dark mode" : "Light mode"}
        </button>
      </div>
    </header>
  );
}
