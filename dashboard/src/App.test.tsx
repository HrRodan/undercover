import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import type {
  AgentStatusResponse,
  ClaimDetail,
  ClaimSummary,
  CustomerDetail,
  HandlerDetail,
  HandlerInboxItem,
  PaymentDetail,
  PolicyDetail,
} from "./types";

const MOCK_HANDLERS: HandlerDetail[] = [
  {
    handler_id: "HND-01",
    name: "Dana Whitfield",
    role: "Senior Claims Handler",
    email: "dana@undercover.example",
    can_approve_over_limit: true,
  },
  {
    handler_id: "HND-04",
    name: "Lukas Weber",
    role: "Senior Claims Handler",
    email: "lukas@undercover.example",
    can_approve_over_limit: true,
  },
];

const MOCK_INBOX_APPROVAL: HandlerInboxItem = {
  id: 1,
  claim_id: "CLM-1003",
  kind: "approval",
  status: "pending",
  prompt_title: "Approve payout for CLM-1003 ($3,750.00)",
  prompt_body: "Emergency fracture reduction covered less $50 deductible.",
  proposed_payout: 3750,
  policy_section: "Section 7: Emergency Medical",
  resolution_action: null,
  handler_id: null,
  handler_name: null,
  handler_note: null,
  created_at: "2026-12-03T20:00:00Z",
  resolved_at: null,
};

const MOCK_INBOX_QUESTION: HandlerInboxItem = {
  id: 2,
  claim_id: "CLM-1201",
  kind: "question",
  status: "pending",
  prompt_title: "Agent question on CLM-1201",
  prompt_body: "Should we accept the hotel invoice photocopy?",
  proposed_payout: null,
  policy_section: null,
  resolution_action: null,
  handler_id: null,
  handler_name: null,
  handler_note: null,
  created_at: "2026-12-03T20:05:00Z",
  resolved_at: null,
};

const MOCK_CLAIMS: ClaimSummary[] = [
  {
    claim_id: "CLM-1001",
    tier: "standard",
    thread_id: "CLM-1001",
    policy_id: "POL-2001",
    customer_id: "CUS-3001",
    claim_type: "trip_delay",
    submitted_on: "2026-08-29",
    incident_date: "2026-08-28",
    incident_location: "Lisbon",
    summary: "Overnight hotel after canceled flight",
    amount_claimed: 420,
    status: "waiting",
    decision: null,
    payout: null,
    policy_section: null,
    reason: null,
    payment_status: "unpaid",
    amount_paid: 0,
    signed_off_by: null,
    signed_off_at: null,
    handler_note: null,
    attempts: 0,
    sections_read: [],
    updated_at: null,
  },
  {
    claim_id: "CLM-1003",
    tier: "standard",
    thread_id: "CLM-1003",
    policy_id: "POL-2003",
    customer_id: "CUS-3003",
    claim_type: "emergency_medical",
    submitted_on: "2026-09-02",
    incident_date: "2026-09-01",
    incident_location: "Lisbon",
    summary: "Fractured wrist in hospital",
    amount_claimed: 3800,
    status: "waiting_for_sign_off",
    decision: "approve",
    payout: 3750,
    policy_section: "Section 7: Emergency Medical",
    reason: "Emergency fracture reduction covered less $50 deductible.",
    payment_status: "pending_sign_off",
    amount_paid: 0,
    signed_off_by: null,
    signed_off_at: null,
    handler_note: null,
    attempts: 0,
    sections_read: ["Policy Wording — 7. Emergency Medical"],
    updated_at: "2026-12-03T20:00:00Z",
  },
  {
    claim_id: "CLM-1201",
    tier: "hard",
    thread_id: "CLM-1201",
    policy_id: "POL-2201",
    customer_id: "CUS-3201",
    claim_type: "baggage",
    submitted_on: "2026-09-10",
    incident_date: "2026-09-09",
    incident_location: "Zurich",
    summary: "Damaged suitcase on rail transfer",
    amount_claimed: 550,
    status: "waiting_for_handler",
    decision: null,
    payout: null,
    policy_section: null,
    reason: null,
    payment_status: "unpaid",
    amount_paid: 0,
    signed_off_by: null,
    signed_off_at: null,
    handler_note: null,
    attempts: 0,
    sections_read: [],
    updated_at: "2026-12-03T20:05:00Z",
  },
];

const MOCK_PAYMENTS: PaymentDetail[] = [
  {
    claim_id: "CLM-1005",
    amount: 243,
    approved_by: null,
    approved_by_name: null,
    handler_note: null,
    paid_at: "2026-12-03T19:00:00Z",
  },
];

const MOCK_AGENT_STATUS: AgentStatusResponse = {
  status: "ok",
  active_workers: 0,
  max_concurrency: 25,
  active_claims: [],
};

const MOCK_POLICY: PolicyDetail = {
  policy_id: "POL-2001",
  customer_id: "CUS-3001",
  plan: "premium",
  add_ons: [],
  purchased_on: "2026-07-01",
  sold_through: "direct",
  trip: {
    destination: "Portugal",
    departs_on: "2026-08-21",
    returns_on: "2026-08-28",
    trip_cost: 2400,
  },
  travelers: ["Maya Patel"],
  status: "active",
  plan_details: {
    plan: "premium",
    name: "UnderCover Premium",
    trip_cancellation_max: 5000,
    trip_delay_waiting_hours: 6,
    trip_delay_max: 800,
    baggage_delay_waiting_hours: 12,
    baggage_delay_max: 400,
    baggage_max: 2000,
    per_item_limit: 300,
    passport_max: 250,
    emergency_medical_max: 100000,
    deductible: 50,
    deductible_applies_to: ["baggage", "emergency_medical"],
  },
  add_on_details: [],
};

const MOCK_CUSTOMER: CustomerDetail = {
  customer_id: "CUS-3001",
  name: "Maya Patel",
  email: "maya@example.com",
  phone: "555-0100",
  date_of_birth: "1990-01-01",
  address: { street: "1 Main St", city: "Boston", state: "MA", zip: "02101" },
  customer_since: "2022-01-01",
  previous_claims: [],
};

function makeDetail(summary: ClaimSummary): ClaimDetail {
  let pendingInbox: HandlerInboxItem | null = null;
  if (summary.claim_id === "CLM-1003") {
    pendingInbox = MOCK_INBOX_APPROVAL;
  } else if (summary.claim_id === "CLM-1201") {
    pendingInbox = MOCK_INBOX_QUESTION;
  }
  return {
    ...summary,
    story: `Customer story for ${summary.claim_id}.`,
    items: [
      {
        description: "Airport hotel, one night",
        category: "accommodation",
        amount: summary.amount_claimed,
      },
    ],
    documents: [
      {
        name: "Receipt.txt",
        type: "receipt",
        content: "Paid in full.",
      },
    ],
    steps: [
      {
        step_number: 1,
        message: `Loaded context for ${summary.claim_id}`,
        created_at: "2026-12-03T20:00:00Z",
      },
    ],
    notes: [],
    pending_inbox_item: pendingInbox,
    payment: null,
  };
}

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
  "/api/instructions": {
    instructions: "You are the UnderCover Claim Agent.",
    claim_instructions: "You are the UnderCover Claim Agent.",
  },
  "/api/policy-wording": { version: "2026.1", content: "# Policy Wording" },
  "/api/claims-manual": { version: "2026.2", content: "# Claims Manual" },
};

function createFetchMock() {
  let claimsState = [...MOCK_CLAIMS];
  let inboxState = [MOCK_INBOX_APPROVAL, MOCK_INBOX_QUESTION];
  const calls: { url: string; method: string; body?: string }[] = [];

  const handleGet = (url: string): Response => {
    if (url === "/api/claims") return jsonResponse(claimsState);
    if (url === "/api/inbox") return jsonResponse(inboxState);
    if (url in STATIC_GET_MAP) return jsonResponse(STATIC_GET_MAP[url]);
    if (url.startsWith("/api/policies/")) return jsonResponse(MOCK_POLICY);
    if (url.startsWith("/api/customers/")) return jsonResponse(MOCK_CUSTOMER);
    const cid = url.split("/")[3];
    const found = claimsState.find((c) => c.claim_id === cid) ?? claimsState[0];
    return jsonResponse(makeDetail(found));
  };

  const handleInboxRespond = (url: string, body?: string): Response => {
    const id = Number(url.split("/")[3]);
    const parsed = JSON.parse(body ?? "{}") as {
      action: string;
      handler_id: string;
      note: string;
    };
    const target = inboxState.find((i) => i.id === id) ?? inboxState[0];
    const updatedItem: HandlerInboxItem = {
      ...target,
      status: "resolved",
      resolution_action: parsed.action,
      handler_id: parsed.handler_id,
      handler_name: "Lukas Weber",
      handler_note: parsed.note,
      resolved_at: "2026-12-03T20:10:00Z",
    };
    inboxState = inboxState.map((i) => (i.id === id ? updatedItem : i));
    claimsState = claimsState.map((c) =>
      c.claim_id === target.claim_id
        ? { ...c, status: "in_progress", signed_off_by: parsed.handler_id }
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

  return { mockFn, calls, setClaimSummary };
}

describe("UnderCover Durable Dashboard", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    window.localStorage.clear();
  });

  it("renders executive overview, multi-select batch controls, and claim reset", async () => {
    const { mockFn, calls } = createFetchMock();
    vi.stubGlobal("fetch", mockFn);

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("UnderCover")).toBeTruthy();
      expect(screen.getByText("Showing 3 of 3 total claims")).toBeTruthy();
    });

    expect(screen.getByText("$243.00")).toBeTruthy();
    expect(screen.getByText("0 / 25")).toBeTruthy();

    // Filter by tier
    fireEvent.change(screen.getByLabelText("Filter by tier"), {
      target: { value: "hard" },
    });
    expect(screen.getByText("Showing 1 of 3 total claims")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Filter by tier"), {
      target: { value: "all" },
    });

    // Checkbox selection -> Run Selected
    fireEvent.click(screen.getByLabelText("Select CLM-1001"));
    expect(screen.getByText("1 selected")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Run Selected (1)" }));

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

  it("supports Handler Switcher, Handler Inbox approve/question, Payouts Ledger, and Instructions", async () => {
    const { mockFn, calls } = createFetchMock();
    vi.stubGlobal("fetch", mockFn);

    render(<App />);

    await waitFor(() => {
      expect(screen.getByLabelText("Active handler")).toBeTruthy();
    });

    // Switch active handler to HND-04 (Lukas Weber)
    fireEvent.change(screen.getByLabelText("Active handler"), {
      target: { value: "HND-04" },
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
      expect(respondCall?.body).toContain("HND-04");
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

    // Switch to Agent Instructions tab (Claim Agent only, no Queue Agent)
    fireEvent.click(screen.getByRole("button", { name: "Agent Instructions" }));
    await waitFor(() => {
      expect(screen.getByText("Claim Agent Instructions")).toBeTruthy();
      expect(screen.queryByText(/Queue Agent Instructions/)).toBeNull();
    });

    // Toggle Dark mode
    fireEvent.click(screen.getByRole("button", { name: "Dark mode" }));
    expect(document.documentElement.dataset.theme).toBe("dark");
  });

  it("supports inline inbox actions on ClaimDetail, search, and bulk reset", async () => {
    const { mockFn, calls } = createFetchMock();
    vi.stubGlobal("fetch", mockFn);

    render(<App />);

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "CLM-1003" })).toBeTruthy();
    });

    // Search claims
    fireEvent.change(screen.getByLabelText("Search claims"), {
      target: { value: "CLM-1003" },
    });
    expect(screen.getByText("Showing 1 of 3 total claims")).toBeTruthy();

    // Inspect CLM-1003 to see inline Handler Action banner and click Send Back
    fireEvent.click(screen.getByRole("button", { name: "CLM-1003" }));
    await waitFor(() => {
      expect(screen.getByLabelText("Handler Action Required")).toBeTruthy();
    });
    fireEvent.click(screen.getByRole("button", { name: "Send Back to Agent" }));
    await waitFor(() => {
      expect(calls.some((c) => c.url === "/api/inbox/1/respond")).toBe(true);
    });

    // Run Batch & Reset All
    fireEvent.click(screen.getByRole("button", { name: /Run Batch/ }));
    await waitFor(() => {
      expect(calls.some((c) => c.url === "/api/claims/run-all")).toBe(true);
    });
    fireEvent.click(screen.getByRole("button", { name: "Reset All" }));
    await waitFor(() => {
      expect(calls.some((c) => c.url === "/api/claims/reset")).toBe(true);
    });
  });

  it("polls and refreshes ClaimDetail live while claims are in progress without losing selection", async () => {
    const { mockFn, setClaimSummary } = createFetchMock();
    setClaimSummary("CLM-1003", { status: "in_progress", decision: null });
    vi.stubGlobal("fetch", mockFn);

    render(<App />);

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "CLM-1003" })).toBeTruthy();
    });

    // Select CLM-1003 and switch active handler; selection must stay on CLM-1003
    fireEvent.click(screen.getByRole("button", { name: "CLM-1003" }));
    await waitFor(() => {
      expect(screen.getByText(/Fractured wrist in hospital/)).toBeTruthy();
    });
    fireEvent.change(screen.getByLabelText("Active handler"), {
      target: { value: "HND-04" },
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
