import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { type AuthSession, setAuthProviderForTests } from "./supabase";
import {
  MOCK_ALLOWED_MODELS,
  MOCK_CONFIG_V1,
  MOCK_PLATFORM_SETTINGS,
} from "./swarmFixtures";
import {
  makeDetail,
  MOCK_AGENT_STATUS,
  MOCK_CLAIMS,
  MOCK_CUSTOMER,
  MOCK_DISPATCH_RUN,
  MOCK_EVAL_DETAIL,
  MOCK_EVAL_SUMMARY,
  MOCK_HANDLERS,
  MOCK_INBOX_APPROVAL,
  MOCK_INBOX_QUESTION,
  MOCK_METRICS_SUMMARY,
  MOCK_PAYMENTS,
  MOCK_POLICY,
  TRACKED_SAMPLE,
} from "./testFixtures";
import type { ClaimSummary, HandlerInboxItem } from "./types";

function jsonResponse(data: unknown): Response {
  return new Response(JSON.stringify(data), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

function resolveRequestUrl(input: RequestInfo | URL): string {
  if (typeof input === "string") return input;
  if (input instanceof URL) return input.toString();
  return input.url;
}

const STATIC_GET_MAP: Record<string, unknown> = {
  "/api/handlers": MOCK_HANDLERS,
  "/api/payments": MOCK_PAYMENTS,
  "/api/agent/status": MOCK_AGENT_STATUS,
  "/api/metrics/summary": MOCK_METRICS_SUMMARY,
  "/api/runs": [MOCK_DISPATCH_RUN],
  "/api/evaluations": [MOCK_EVAL_SUMMARY],
  "/api/improvement/rounds": [],
  "/api/improvement/auto-sessions/active": null,
  "/api/improvement/recipes": [],
  "/api/instructions": {
    instructions: "You are the UnderCover Claim Agent.",
    claim_instructions: "You are the UnderCover Claim Agent.",
  },
  "/api/config-versions": [MOCK_CONFIG_V1],
  "/api/config-versions/rollbacks": [],
  "/api/config-versions/diff/1/1": {
    from_version: 1,
    to_version: 1,
    from_model: "openai/gpt-6-luna",
    to_model: "openai/gpt-6-luna",
    from_reasoning_effort: "low",
    to_reasoning_effort: "low",
    model_changed: false,
    reasoning_effort_changed: false,
    diff: { added_lines: 0, removed_lines: 0, lines: [], unified_diff: "" },
  },
  "/api/settings": MOCK_PLATFORM_SETTINGS,
  "/api/allowed-models": MOCK_ALLOWED_MODELS,
  "/api/policy-wording": { version: "2026.1", content: "# Policy Wording" },
  "/api/claims-manual": { version: "2026.2", content: "# Claims Manual" },
};

function installMockAuth(initialSession: AuthSession | null) {
  let current = initialSession;
  let listener: ((session: AuthSession | null) => void) | null = null;
  setAuthProviderForTests({
    getSession: () => Promise.resolve(current),
    signInWithPassword: (email, password) => {
      if (password !== "secret") {
        return Promise.reject(new Error("Invalid email address or password."));
      }
      current = { accessToken: `tok-${email}`, email };
      listener?.(current);
      return Promise.resolve(current);
    },
    signOut: () => {
      current = null;
      listener?.(null);
      return Promise.resolve();
    },
    onAuthStateChange: (cb) => {
      listener = cb;
      return () => {
        listener = null;
      };
    },
  });
}

function createFetchMock(activeHandler = MOCK_HANDLERS[0]) {
  let currentHandler = activeHandler;
  let claimsState = [...MOCK_CLAIMS];
  let inboxState = [MOCK_INBOX_APPROVAL, MOCK_INBOX_QUESTION];
  const calls: { url: string; method: string; body?: string }[] = [];

  const handleGet = (url: string): Response => {
    if (url === "/api/auth/me") return jsonResponse(currentHandler);
    if (url === "/api/claims") return jsonResponse(claimsState);
    if (url === "/api/inbox") return jsonResponse(inboxState);
    if (url in STATIC_GET_MAP) return jsonResponse(STATIC_GET_MAP[url]);
    if (url.startsWith("/api/runs/")) return jsonResponse(MOCK_DISPATCH_RUN);
    if (url.startsWith("/api/evaluations/"))
      return jsonResponse(MOCK_EVAL_DETAIL);
    if (url.startsWith("/api/policies/")) return jsonResponse(MOCK_POLICY);
    if (url.startsWith("/api/customers/")) return jsonResponse(MOCK_CUSTOMER);
    const cid = url.split("/")[3];
    if (cid.startsWith("EVAL-")) {
      return jsonResponse(
        makeDetail({
          ...MOCK_CLAIMS[1],
          claim_id: cid,
          is_eval_copy: true,
          eval_run_id: MOCK_EVAL_DETAIL.run_id,
          tracking: TRACKED_SAMPLE,
        }),
      );
    }
    const found = claimsState.find((c) => c.claim_id === cid) ?? claimsState[0];
    return jsonResponse(makeDetail(found));
  };

  const handleInboxRespond = (url: string, body?: string): Response => {
    const id = Number(url.split("/")[3]);
    const parsed = JSON.parse(body ?? "{}") as {
      action: string;
      note: string;
    };
    const target = inboxState.find((i) => i.id === id) ?? inboxState[0];
    const updatedItem: HandlerInboxItem = {
      ...target,
      status: "resolved",
      resolution_action: parsed.action,
      handler_id: currentHandler.handler_id,
      handler_name: currentHandler.name,
      handler_note: parsed.note,
      resolved_at: "2026-12-03T20:10:00Z",
    };
    inboxState = inboxState.map((i) => (i.id === id ? updatedItem : i));
    claimsState = claimsState.map((c) =>
      c.claim_id === target.claim_id
        ? {
            ...c,
            status: "in_progress",
            signed_off_by: currentHandler.handler_id,
          }
        : c,
    );
    const updatedSummary =
      claimsState.find((c) => c.claim_id === target.claim_id) ?? claimsState[0];
    return jsonResponse({
      claim: makeDetail(updatedSummary),
      inbox_item: updatedItem,
      agent_notified: true,
    });
  };

  const handlePost = (url: string, body?: string): Response => {
    if (url.startsWith("/api/inbox/") && url.endsWith("/respond")) {
      return handleInboxRespond(url, body);
    }
    if (url === "/api/claims/CLM-1001/reset") {
      return jsonResponse({
        claim: makeDetail(claimsState[0]),
        agent_notified: true,
      });
    }
    if (url === "/api/claims/stop-all") {
      claimsState = claimsState.map((c) =>
        c.status === "in_progress" ? { ...c, status: "waiting" } : c,
      );
      return jsonResponse({
        status: "stopped",
        stopped_claim_ids: ["CLM-1003"],
        agent_notified: true,
      });
    }
    if (url === "/api/dispatches/start") {
      return jsonResponse({
        status: "accepted",
        run_id: MOCK_DISPATCH_RUN.run_id,
        kind: "dispatch",
        concurrency: 7,
        message: "Dispatch started.",
      });
    }
    if (url === "/api/evaluations/start") {
      return jsonResponse({
        status: "accepted",
        run_id: MOCK_EVAL_DETAIL.run_id,
        kind: "evaluation",
        concurrency: 5,
        message: "Evaluation started.",
      });
    }
    if (url.includes("/reset")) {
      return jsonResponse({ claims: claimsState, agent_notified: true });
    }
    return jsonResponse({
      status: "accepted",
      claim_ids: ["CLM-1001"],
      agent_notified: true,
    });
  };

  const mockFn = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = resolveRequestUrl(input);
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string" ? init.body : undefined;
    calls.push({ url, method, body });
    return Promise.resolve(
      method === "POST" ? handlePost(url, body) : handleGet(url),
    );
  });

  const setClaimSummary = (
    claimId: string,
    patch: Partial<ClaimSummary>,
  ): void => {
    claimsState = claimsState.map((c) =>
      c.claim_id === claimId ? { ...c, ...patch } : c,
    );
  };

  const setActiveHandler = (handler: (typeof MOCK_HANDLERS)[number]): void => {
    currentHandler = handler;
  };

  return { mockFn, calls, setClaimSummary, setActiveHandler };
}

describe("UnderCover Handler Sign-In", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    setAuthProviderForTests(null);
    window.localStorage.clear();
  });

  it("gates dashboard behind handler sign-in, signs out, and blocks Marcus on over-limit payouts", async () => {
    installMockAuth(null);
    const { mockFn, setActiveHandler } = createFetchMock(MOCK_HANDLERS[1]);
    vi.stubGlobal("fetch", mockFn);

    render(<App />);

    await waitFor(() => {
      expect(screen.getByLabelText("Handler Sign In")).toBeTruthy();
    });

    // Wrong password displays error banner
    fireEvent.change(screen.getByLabelText("Email address"), {
      target: { value: "marcus.oyelaran@undercover.example" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "wrong" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toContain("Invalid email");
    });

    // Correct password signs in as Marcus Oyelaran
    setActiveHandler(MOCK_HANDLERS[1]);
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "secret" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => {
      expect(screen.getByText("Marcus Oyelaran")).toBeTruthy();
    });

    // Open Handler Inbox -> Marcus sees permission notice and Approve & Pay is disabled
    fireEvent.click(
      screen.getAllByRole("button", { name: /Handler Inbox/ })[0],
    );
    await waitFor(() => {
      expect(
        screen.getByText(/cannot sign off payouts over the approval limit/),
      ).toBeTruthy();
    });
    expect(
      screen
        .getByRole("button", { name: "Approve & Pay" })
        .hasAttribute("disabled"),
    ).toBe(true);

    // Sign out returns to LoginView
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await waitFor(() => {
      expect(screen.getByLabelText("Handler Sign In")).toBeTruthy();
    });
  });
});

describe("UnderCover Durable Dashboard", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    setAuthProviderForTests(null);
    window.localStorage.clear();
  });

  it("renders executive overview, multi-select batch controls, and claim reset", async () => {
    installMockAuth({
      accessToken: "tok-dana",
      email: "dana.whitfield@undercover.example",
    });
    const { mockFn, calls } = createFetchMock();
    vi.stubGlobal("fetch", mockFn);

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("UnderCover")).toBeTruthy();
      expect(screen.getByText("Showing 3 of 3 claims")).toBeTruthy();
    });

    expect(screen.getByText("$243.00")).toBeTruthy();
    expect(screen.getByText("0 / 25")).toBeTruthy();

    // Filter by tier
    fireEvent.change(screen.getByLabelText("Filter by tier"), {
      target: { value: "hard" },
    });
    expect(screen.getByText("Showing 1 of 3 claims")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Filter by tier"), {
      target: { value: "all" },
    });

    // Checkbox selection -> Run Selected
    fireEvent.click(screen.getByLabelText("Select CLM-1001"));
    expect(screen.getByText("1 selected")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Run Selected" }));

    await waitFor(() => {
      expect(calls.some((c) => c.url === "/api/claims/run-selected")).toBe(
        true,
      );
    });

    // Individual Reset Claim button
    fireEvent.click(screen.getByRole("button", { name: "Reset Claim" }));
    await waitFor(() => {
      expect(calls.some((c) => c.url === "/api/claims/CLM-1001/reset")).toBe(
        true,
      );
    });
  });

  it("supports signed-in handler identity, Handler Inbox approve/question, Payouts Ledger, and Instructions", async () => {
    installMockAuth({
      accessToken: "tok-lukas",
      email: "lukas.weber@undercover.example",
    });
    const { mockFn, calls } = createFetchMock(MOCK_HANDLERS[2]);
    vi.stubGlobal("fetch", mockFn);

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Lukas Weber")).toBeTruthy();
    });

    // Open Handler Inbox tab
    fireEvent.click(
      screen.getAllByRole("button", { name: /Handler Inbox/ })[0],
    );
    await waitFor(() => {
      expect(screen.getByText(/Approve payout for CLM-1003/)).toBeTruthy();
      expect(
        screen.getByText(/Should we accept the hotel invoice photocopy/),
      ).toBeTruthy();
    });

    // Approve CLM-1003 with an optional note
    const approvalNote = screen.getByLabelText("Handler Note (optional)");
    fireEvent.change(approvalNote, {
      target: { value: "Hospital invoice confirmed." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Approve & Pay" }));

    await waitFor(() => {
      const respondCall = calls.find((c) => c.url === "/api/inbox/1/respond");
      expect(respondCall).toBeTruthy();
      expect(respondCall?.body).toContain("Hospital invoice confirmed.");
    });

    // Answer agent question on CLM-1201
    const answerBox = screen.getByLabelText("Handler Answer");
    fireEvent.change(answerBox, {
      target: { value: "Yes, accept photocopy." },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Send Answer to Agent" }),
    );
    await waitFor(() => {
      expect(calls.some((c) => c.url === "/api/inbox/2/respond")).toBe(true);
    });

    // Switch to Payouts Ledger tab
    fireEvent.click(screen.getByRole("button", { name: /Payouts Ledger/ }));
    await waitFor(() => {
      expect(screen.getByText("CLM-1005")).toBeTruthy();
      expect(screen.getByText("Straight-through")).toBeTruthy();
    });

    // Switch to Configuration tab (replaces Agent Instructions)
    fireEvent.click(screen.getByRole("button", { name: "Configuration" }));
    await waitFor(() => {
      expect(screen.getByText("Version History")).toBeTruthy();
      expect(
        screen.getByRole("button", { name: /Claim Agent Instructions \(v1\)/ }),
      ).toBeTruthy();
    });

    // Toggle Dark mode
    fireEvent.click(screen.getByRole("button", { name: "Dark mode" }));
    expect(document.documentElement.dataset.theme).toBe("dark");
  });

  it("supports inline inbox actions on ClaimDetail, search, and bulk reset", async () => {
    installMockAuth({
      accessToken: "tok-dana",
      email: "dana.whitfield@undercover.example",
    });
    const { mockFn, calls } = createFetchMock();
    vi.stubGlobal("fetch", mockFn);

    render(<App />);

    await waitFor(() => {
      const queue = screen.getByLabelText("Claims Queue");
      expect(
        within(queue).getByRole("button", { name: "CLM-1003" }),
      ).toBeTruthy();
    });

    // Search claims
    fireEvent.change(screen.getByLabelText("Search claims"), {
      target: { value: "CLM-1003" },
    });
    expect(screen.getByText("Showing 1 of 3 claims")).toBeTruthy();

    // Inspect CLM-1003 to see inline Handler Action banner and click Send Back
    const queue = screen.getByLabelText("Claims Queue");
    fireEvent.click(within(queue).getByRole("button", { name: "CLM-1003" }));
    await waitFor(() => {
      expect(screen.getByLabelText("Handler Action Required")).toBeTruthy();
    });
    fireEvent.click(screen.getByRole("button", { name: "Send Back to Agent" }));
    await waitFor(() => {
      expect(calls.some((c) => c.url === "/api/inbox/1/respond")).toBe(true);
    });

    // Reset All (no legacy Run Batch button)
    expect(screen.queryByRole("button", { name: /Run Batch/ })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Reset All" }));
    await waitFor(() => {
      expect(calls.some((c) => c.url === "/api/claims/reset")).toBe(true);
    });
  });

  it("polls and refreshes ClaimDetail live while claims are in progress without losing selection", async () => {
    installMockAuth({
      accessToken: "tok-dana",
      email: "dana.whitfield@undercover.example",
    });
    const { mockFn, calls, setClaimSummary } = createFetchMock();
    setClaimSummary("CLM-1003", { status: "in_progress", decision: null });
    vi.stubGlobal("fetch", mockFn);

    render(<App />);

    await waitFor(() => {
      const queue = screen.getByLabelText("Claims Queue");
      expect(
        within(queue).getByRole("button", { name: "CLM-1003" }),
      ).toBeTruthy();
      expect(screen.getByRole("button", { name: "Stop All (1)" })).toBeTruthy();
    });

    // Select CLM-1003 (in_progress row must have yellow in-progress-row class)
    const queue = screen.getByLabelText("Claims Queue");
    const inProgressBtn = within(queue).getByRole("button", {
      name: "CLM-1003",
    });
    expect(inProgressBtn.closest("tr")?.className).toContain("in-progress-row");
    fireEvent.click(inProgressBtn);
    await waitFor(() => {
      expect(screen.getByText(/Fractured wrist in hospital/)).toBeTruthy();
    });

    // Clicking Stop All dispatches POST /api/claims/stop-all
    fireEvent.click(screen.getByRole("button", { name: "Stop All (1)" }));
    await waitFor(() => {
      expect(calls.some((c) => c.url === "/api/claims/stop-all")).toBe(true);
    });

    // Simulate backend finishing CLM-1003 while the user watches ClaimDetail
    setClaimSummary("CLM-1003", {
      status: "decided",
      decision: "approve",
      payout: 420.0,
      payment_status: "paid",
      amount_paid: 420.0,
      reason: "Live update verified after background worker finished.",
    });

    await waitFor(
      () => {
        expect(
          screen.getByText(
            "Live update verified after background worker finished.",
          ),
        ).toBeTruthy();
      },
      { timeout: 3000 },
    );
  });
});
