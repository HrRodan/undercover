import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { setAuthProviderForTests } from "../supabase";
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
  MOCK_METRICS_SUMMARY,
  MOCK_PAYMENTS,
  MOCK_POLICY,
  TRACKED_SAMPLE,
} from "../testFixtures";

function jsonResp(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function resolveUrl(input: RequestInfo | URL): string {
  if (typeof input === "string") return input;
  if (input instanceof URL) return input.toString();
  return input.url;
}

const STATIC_GET: Record<string, unknown> = {
  "/api/auth/me": MOCK_HANDLERS[0],
  "/api/claims": MOCK_CLAIMS,
  "/api/handlers": MOCK_HANDLERS,
  "/api/inbox": [MOCK_INBOX_APPROVAL],
  "/api/payments": MOCK_PAYMENTS,
  "/api/agent/status": MOCK_AGENT_STATUS,
  "/api/metrics/summary": MOCK_METRICS_SUMMARY,
  "/api/runs": [MOCK_DISPATCH_RUN],
  "/api/evaluations": [MOCK_EVAL_SUMMARY],
  "/api/improvement/rounds": [],
  "/api/improvement/auto-sessions/active": null,
  "/api/improvement/recipes": [],
  "/api/instructions": { instructions: "Instr", claim_instructions: "Instr" },
  "/api/policy-wording": { version: "2026.1", content: "W" },
  "/api/claims-manual": { version: "2026.2", content: "M" },
};

function handleSwarmPost(url: string, dispatchStatus: number): Response {
  if (url === "/api/dispatches/start") {
    if (dispatchStatus >= 400) {
      return jsonResp(
        { detail: "A dispatch run is already running." },
        dispatchStatus,
      );
    }
    return jsonResp({
      status: "accepted",
      run_id: MOCK_DISPATCH_RUN.run_id,
      kind: "dispatch",
      concurrency: 8,
      message: "Started dispatch.",
    });
  }
  if (url === "/api/evaluations/start") {
    return jsonResp({
      status: "accepted",
      run_id: MOCK_EVAL_DETAIL.run_id,
      kind: "evaluation",
      concurrency: 5,
      message: "Started evaluation.",
    });
  }
  return jsonResp({ status: "ok" });
}

function handleSwarmGet(url: string): Response {
  if (url in STATIC_GET) return jsonResp(STATIC_GET[url]);
  if (url.startsWith("/api/runs/")) return jsonResp(MOCK_DISPATCH_RUN);
  if (url.startsWith("/api/evaluations/")) return jsonResp(MOCK_EVAL_DETAIL);
  if (url.startsWith("/api/policies/")) return jsonResp(MOCK_POLICY);
  if (url.startsWith("/api/customers/")) return jsonResp(MOCK_CUSTOMER);

  const cid = url.split("/")[3];
  if (cid.startsWith("EVAL-")) {
    return jsonResp(
      makeDetail({
        ...MOCK_CLAIMS[1],
        claim_id: cid,
        is_eval_copy: true,
        eval_run_id: MOCK_EVAL_DETAIL.run_id,
        tracking: TRACKED_SAMPLE,
      }),
    );
  }
  const found = MOCK_CLAIMS.find((c) => c.claim_id === cid) ?? MOCK_CLAIMS[0];
  return jsonResp(makeDetail(found));
}

function makeSwarmFetchMock(dispatchStatus = 200) {
  const calls: { url: string; method: string; body?: string }[] = [];
  const fn = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = resolveUrl(input);
    const method = init?.method ?? "GET";
    const body = typeof init?.body === "string" ? init.body : undefined;
    calls.push({ url, method, body });
    const response =
      method === "POST"
        ? handleSwarmPost(url, dispatchStatus)
        : handleSwarmGet(url);
    return Promise.resolve(response);
  });

  return { fn, calls };
}

describe("Swarm Dispatch Panel, Per-Claim Telemetry & Scoreboard", () => {
  beforeEach(() => {
    setAuthProviderForTests({
      getSession: () =>
        Promise.resolve({
          accessToken: "tok-dana",
          email: "dana.whitfield@undercover.example",
        }),
      signInWithPassword: () =>
        Promise.resolve({
          accessToken: "tok-dana",
          email: "dana.whitfield@undercover.example",
        }),
      signOut: () => Promise.resolve(),
      onAuthStateChange: () => () => undefined,
    });
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
    setAuthProviderForTests(null);
    window.localStorage.clear();
  });

  it("renders aggregated telemetry, dispatch panel, and starts dispatch with N", async () => {
    const { fn, calls } = makeSwarmFetchMock(200);
    vi.stubGlobal("fetch", fn);
    render(<App />);

    await waitFor(() => {
      expect(screen.getByLabelText("Aggregated Agent Telemetry")).toBeTruthy();
      expect(screen.getByLabelText("Dispatch Run Status")).toBeTruthy();
    });

    // Change claims to process to 10 and parallel agents from 3 to 8, then click Start Dispatch
    const maxClaimsSelect = screen.getByLabelText("Claims to process");
    expect((maxClaimsSelect as HTMLSelectElement).value).toBe("76");
    fireEvent.change(maxClaimsSelect, { target: { value: "10" } });

    const nInput = screen.getByLabelText("Parallel agents for queue dispatch");
    expect((nInput as HTMLInputElement).value).toBe("3");
    fireEvent.change(nInput, { target: { value: "8" } });
    fireEvent.click(screen.getByRole("button", { name: "Start Dispatch" }));

    await waitFor(() => {
      const dispatchCall = calls.find((c) => c.url === "/api/dispatches/start");
      expect(dispatchCall).toBeTruthy();
      expect(dispatchCall?.body).toBe(
        JSON.stringify({ concurrency: 8, max_claims: 10 }),
      );
    });

    // Completed dispatch omits redundant sign-off / in-progress overview boxes
    const queue = screen.getByLabelText("Claims Queue");
    const dispatchPanel = screen.getByLabelText("Dispatch Run Status");
    expect(
      within(dispatchPanel).queryByText(/Payouts Waiting for Sign-Off/),
    ).toBeNull();
    expect(within(dispatchPanel).queryByText(/Still In Progress/)).toBeNull();
    fireEvent.click(
      within(dispatchPanel).getByRole("button", { name: /Show run claims/ }),
    );
    fireEvent.click(
      within(dispatchPanel).getByRole("button", { name: "CLM-1003" }),
    );
    await waitFor(() => {
      const telemetry = screen.getByLabelText("Execution & Cost Telemetry");
      expect(telemetry).toBeTruthy();
      expect(within(telemetry).getByText(/\$0\.0042/)).toBeTruthy();
    });
    expect(
      within(queue).getByRole("button", { name: "CLM-1003" }),
    ).toBeTruthy();
  });

  it("displays 409 conflict message when a dispatch is already running", async () => {
    const { fn } = makeSwarmFetchMock(409);
    vi.stubGlobal("fetch", fn);
    render(<App />);

    await waitFor(() => {
      expect(screen.getByLabelText("Dispatch Run Status")).toBeTruthy();
      expect(
        screen
          .getByRole("button", { name: "Start Dispatch" })
          .hasAttribute("disabled"),
      ).toBe(false);
    });
    fireEvent.click(screen.getByRole("button", { name: "Start Dispatch" }));
    await waitFor(() => {
      expect(screen.getByRole("alert").textContent).toContain(
        "A dispatch run is already running.",
      );
    });
  });

  it("launches evaluations on Scoreboard, highlights misses, and opens read-only copy", async () => {
    const { fn, calls } = makeSwarmFetchMock(200);
    vi.stubGlobal("fetch", fn);
    render(<App />);

    await waitFor(() => {
      expect(screen.getByRole("button", { name: "Scoreboard" })).toBeTruthy();
    });

    fireEvent.click(screen.getByRole("button", { name: "Scoreboard" }));
    await waitFor(() => {
      expect(screen.getByLabelText("Evaluation Scoreboard")).toBeTruthy();
      expect(screen.getAllByText("EVL-20261207-001").length).toBeGreaterThan(0);
      expect(screen.getByText("Wrongful decline")).toBeTruthy();
      expect(screen.getByText("1 miss")).toBeTruthy();
      expect(screen.getByText("1.50 / 3")).toBeTruthy();
      expect(screen.getByText("A · 2.65")).toBeTruthy();
      expect(screen.getByText("F · 0.35")).toBeTruthy();
      // OverviewMetrics must not duplicate operational KPIs on the Scoreboard tab
      expect(screen.queryByLabelText("Operations Overview")).toBeNull();
    });

    // Click evaluation row button to load details explicitly
    fireEvent.click(screen.getByRole("button", { name: "EVL-20261207-001" }));
    await waitFor(() => {
      expect(
        calls.some((c) => c.url === "/api/evaluations/EVL-20261207-001"),
      ).toBe(true);
    });

    // Select Held-Out Set, All 25 claims, 10 parallel agents and launch evaluation
    fireEvent.change(screen.getByLabelText("Evaluation dataset"), {
      target: { value: "held_out" },
    });
    fireEvent.change(screen.getByLabelText("Claims to evaluate"), {
      target: { value: "full" },
    });
    fireEvent.change(screen.getByLabelText("Parallel agents for evaluation"), {
      target: { value: "10" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Start Evaluation" }));

    await waitFor(() => {
      const evalCall = calls.find((c) => c.url === "/api/evaluations/start");
      expect(evalCall).toBeTruthy();
      expect(evalCall?.body).toBe(
        JSON.stringify({
          dataset: "held_out",
          tiny_only: false,
          concurrency: 10,
        }),
      );
    });

    // Click an evaluation copy -> opens Claim Detail in read-only mode (NO sign-off form!)
    fireEvent.click(screen.getByRole("button", { name: "EVAL-001-CLM-1102" }));
    await waitFor(() => {
      expect(screen.getByText("Evaluation Copy (Read-Only)")).toBeTruthy();
      expect(screen.queryByLabelText("Handler Action Required")).toBeNull();
      expect(screen.queryByRole("button", { name: "Reset Claim" })).toBeNull();
    });

    // Back to Scoreboard returns cleanly
    fireEvent.click(screen.getByRole("button", { name: "Back to Scoreboard" }));
    await waitFor(() => {
      expect(screen.getByLabelText("Evaluation Scoreboard")).toBeTruthy();
    });
  });
});
