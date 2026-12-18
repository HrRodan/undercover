import { expect, test } from "@playwright/test";
import {
  AGENT_API_HEADERS,
  DANA_EMAIL,
  getAuthHeaders,
  LUKAS_EMAIL,
  MARCUS_EMAIL,
  signInAs,
  signOutAndSignInAs,
} from "./authHelper";

const STUB_AGENT_URL = "http://127.0.0.1:18003";

interface StubCall {
  method: string;
  url: string;
  body: Record<string, unknown> | null;
}

test("displays 75-claim overview, multi-select parallel dispatch, Handler Inbox workflows reaching stub agent service, single-payout ledger, granular reset, and Claim Agent instructions", async ({
  page,
  request,
}) => {
  const headers = await getAuthHeaders(request, DANA_EMAIL);
  await request.post(`${STUB_AGENT_URL}/_clear`);
  await request.post("/api/claims/reset", { headers });
  await signInAs(page, DANA_EMAIL);

  await expect(
    page.getByRole("heading", { name: "UnderCover", exact: true }),
  ).toBeVisible();
  await expect(page.getByText("Showing 76 of 76 claims")).toBeVisible();
  await expect(page.getByText("0 / 25")).toBeVisible();
  await expect(page.getByRole("button", { name: "CLM-1001" })).toBeVisible();

  const queueScrollOverflows = await page
    .locator(".queue-table")
    .evaluate((el) => el.scrollWidth > (el.parentElement?.clientWidth ?? 0));
  expect(queueScrollOverflows).toBe(false);

  const itemsScrollOverflows = await page
    .locator(".items-table")
    .evaluate((el) => el.scrollWidth > (el.parentElement?.clientWidth ?? 0));
  expect(itemsScrollOverflows).toBe(false);

  // Select two claims with checkboxes and trigger Run Selected -> reaches stub Agent Service
  await page.getByLabel("Select CLM-1001").check();
  await page.getByLabel("Select CLM-1002").check();
  await expect(page.getByText("2 selected")).toBeVisible();
  await page.getByRole("button", { name: "Run Selected" }).click();

  await expect
    .poll(async () => {
      const res = await request.get(`${STUB_AGENT_URL}/_calls`);
      const data = (await res.json()) as { calls: StubCall[] };
      return data.calls.some((c) => c.url === "/runs");
    })
    .toBe(true);

  // Stop All terminates active runs and returns in-progress claims to waiting
  await expect(
    page.getByRole("button", { name: "Stop All (2)" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Stop All (2)" }).click();
  await expect
    .poll(async () => {
      const res = await request.get(`${STUB_AGENT_URL}/_calls`);
      const data = (await res.json()) as { calls: StubCall[] };
      return data.calls.some((c) => c.url === "/stop");
    })
    .toBe(true);
  await expect
    .poll(async () => {
      const res = await request.get("/api/claims/CLM-1001", { headers });
      const data = (await res.json()) as { status: string };
      return data.status;
    })
    .toBe("waiting");

  // Record an over-limit approval on CLM-1003 + Inbox item; verify direct payment is blocked (409)
  const overLimitDec = await request.post("/api/claims/CLM-1003/decision", {
    headers: AGENT_API_HEADERS,
    data: {
      decision: "approve",
      payout: 3750.0,
      policy_section: "Section 7: Emergency Medical",
      reason:
        "Emergency fracture reduction in Lisbon is covered less $50 deductible.",
    },
  });
  expect(overLimitDec.status()).toBe(200);
  expect(
    (
      await request.post("/api/claims/CLM-1003/pay", {
        headers: AGENT_API_HEADERS,
        data: { amount: 3750 },
      })
    ).status(),
  ).toBe(409);

  await request.post("/api/claims/CLM-1003/inbox", {
    headers: AGENT_API_HEADERS,
    data: {
      kind: "approval",
      prompt_title: "Approve payout for CLM-1003 ($3,750.00)",
      prompt_body:
        "Emergency fracture reduction in Lisbon is covered less $50 deductible.",
      proposed_payout: 3750.0,
      policy_section: "Section 7: Emergency Medical",
    },
  });

  // Also queue an Agent Question on CLM-1005
  await request.post("/api/claims/CLM-1005/inbox", {
    headers: AGENT_API_HEADERS,
    data: {
      kind: "question",
      prompt_title: "Agent question on CLM-1005",
      prompt_body: "Please confirm the safari lodge letter is acceptable.",
      proposed_payout: 0.0,
      policy_section: "",
    },
  });

  // Sign in as Marcus Oyelaran -> verify Approve & Pay is blocked (disabled + notice)
  await signOutAndSignInAs(page, MARCUS_EMAIL);
  await page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("button", { name: /Handler Inbox/ })
    .click();
  await expect(
    page.getByText(/cannot sign off payouts over the approval limit/),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Approve & Pay" }),
  ).toBeDisabled();

  // Sign in as Lukas Weber (HND-04) -> approve CLM-1003 and answer CLM-1005
  await signOutAndSignInAs(page, LUKAS_EMAIL);
  await page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("button", { name: /Handler Inbox/ })
    .click();

  await expect(page.getByText(/Approve payout for CLM-1003/)).toBeVisible();
  await expect(
    page.getByText(/Please confirm the safari lodge letter is acceptable/),
  ).toBeVisible();

  // Approve CLM-1003 with a note -> must reach stub Agent Service /claims/CLM-1003/resume
  await page
    .getByLabel("Handler Note (optional)")
    .fill("Verified Lisbon hospital invoice.");
  await page.getByRole("button", { name: "Approve & Pay" }).click();

  await expect
    .poll(async () => {
      const res = await request.get(`${STUB_AGENT_URL}/_calls`);
      const data = (await res.json()) as { calls: StubCall[] };
      return data.calls.some(
        (c) =>
          c.url === "/claims/CLM-1003/resume" &&
          c.body !== null &&
          c.body.handler_id === "HND-04" &&
          c.body.action === "approve",
      );
    })
    .toBe(true);

  // Answer Agent Question on CLM-1005 -> must reach /claims/CLM-1005/resume
  await page
    .getByLabel("Handler Answer")
    .fill("Yes, the lodge letter is valid.");
  await page.getByRole("button", { name: "Send Answer to Agent" }).click();

  await expect
    .poll(async () => {
      const res = await request.get(`${STUB_AGENT_URL}/_calls`);
      const data = (await res.json()) as { calls: StubCall[] };
      return data.calls.some(
        (c) =>
          c.url === "/claims/CLM-1005/resume" &&
          c.body?.action === "answer_question",
      );
    })
    .toBe(true);

  // Simulate resumed agent issuing payment twice -> idempotent single row in Payouts Ledger
  expect(
    (
      await request.post("/api/claims/CLM-1003/pay", {
        headers: AGENT_API_HEADERS,
        data: { amount: 3750 },
      })
    ).status(),
  ).toBe(200);
  expect(
    (
      await request.post("/api/claims/CLM-1003/pay", {
        headers: AGENT_API_HEADERS,
        data: { amount: 3750 },
      })
    ).status(),
  ).toBe(200);

  await page.reload();
  await page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("button", { name: /Payouts Ledger/ })
    .click();
  const ledger = page.getByRole("region", { name: "Payouts Ledger" });
  await expect(ledger.getByText("Lukas Weber (HND-04)")).toBeVisible();
  await expect(
    ledger.getByText("Verified Lisbon hospital invoice."),
  ).toBeVisible();

  // Inspect CLM-1003 from Payouts Ledger and test single-claim Reset Claim
  await page.getByRole("button", { name: "CLM-1003" }).click();
  await expect(page.getByRole("heading", { name: /CLM-1003/ })).toBeVisible();
  await page.getByRole("button", { name: "Reset Claim" }).click();
  await expect
    .poll(async () => {
      const res = await request.get("/api/payments", { headers });
      const list = (await res.json()) as unknown[];
      return list.length;
    })
    .toBe(0);

  // Check Configuration tab (replaces Agent Instructions; includes versions, diff, and manual)
  await page.getByRole("button", { name: "Configuration" }).click();
  await expect(
    page.getByRole("heading", { name: "Configuration", exact: true }),
  ).toBeVisible();
  await expect(page.getByText("Active: v1")).toBeVisible();
  await page.getByRole("button", { name: /Claims Handling Manual/ }).click();
  await expect(
    page.getByText(/UnderCover Claims Handling Manual/),
  ).toBeVisible();

  // Check Settings tab -> Allowed Models + Theme toggle
  await page.getByRole("button", { name: "Settings" }).click();
  await expect(
    page.getByRole("heading", { name: "Settings", exact: true }),
  ).toBeVisible();
  await expect(page.getByText("openai/gpt-6-luna").first()).toBeVisible();
  await expect(page.getByText("openai/gpt-6.1-terra").first()).toBeVisible();
  await page.getByRole("button", { name: "Dark", exact: true }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.getByRole("button", { name: "Light", exact: true }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
});
