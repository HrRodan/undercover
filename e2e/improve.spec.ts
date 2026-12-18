import { expect, test } from "@playwright/test";
import {
  AGENT_API_HEADERS,
  DANA_EMAIL,
  getAuthHeaders,
  MARCUS_EMAIL,
  signInAs,
  signOutAndSignInAs,
  STUB_AGENT_URL,
} from "./authHelper";

interface StubCall {
  method: string;
  url: string;
  body: Record<string, unknown> | null;
}

test("covers handler roles, versioned config diff & rollback, settings, and improvement HITL + Auto Mode", async ({
  page,
  request,
}) => {
  await request.post(`${STUB_AGENT_URL}/_clear`);
  const danaHeaders = await getAuthHeaders(request, DANA_EMAIL);
  const marcusHeaders = await getAuthHeaders(request, MARCUS_EMAIL);

  await signInAs(page, DANA_EMAIL);

  // 1. Open Improvement tab, test Auto Mode (4 rounds) launcher -> reaches stub agent
  await page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("button", { name: "Improvement" })
    .click();
  await expect(
    page.getByRole("heading", { name: "Self-Improvement" }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Auto Mode" }).click();
  await page.getByLabel("Rounds (1–10)").fill("4");
  await page.getByLabel("Auto-approve recipe updates").check();
  await page
    .getByRole("button", { name: "Start Auto Mode (4 Rounds)" })
    .click();

  await expect
    .poll(async () => {
      const res = await request.get(`${STUB_AGENT_URL}/_calls`);
      const data = (await res.json()) as { calls: StubCall[] };
      return data.calls.some(
        (c) =>
          c.url === "/improvement/auto/start" &&
          c.body?.target_rounds === 4 &&
          c.body.allow_auto_recipe === true,
      );
    })
    .toBe(true);

  // 2. Create a waiting_approval round with a pending config proposal via backend API
  const roundId = `RND-E2E-${String(Date.now())}`;
  const createRes = await request.post("/api/improver/rounds", {
    headers: AGENT_API_HEADERS,
    data: {
      round_id: roundId,
      thread_id: `thr-${roundId}`,
      mode: "manual",
      auto_session_id: null,
      started_by: "HND-01",
      started_by_name: "Dana Whitfield",
    },
  });
  expect(createRes.status()).toBe(200);

  const stateRes = await request.post(`/api/improver/rounds/${roundId}/state`, {
    headers: AGENT_API_HEADERS,
    data: {
      status: "waiting_approval",
      stage: "waiting_config_approval",
      stage_detail: "Waiting for senior handler approval",
      add_improver_cost_usd: 0.012,
      error_message: null,
      pending_proposal: {
        kind: "config",
        tool_call_id: "tc-e2e-1",
        proposed_model: "openai/gpt-6-luna",
        proposed_reasoning_effort: "medium",
        proposed_text:
          "You are the UnderCover Claim Agent.\nAlways cite exact policy sections and verify receipts.",
        reason: "Improve explanation clarity and receipt verification.",
      },
    },
  });
  expect(stateRes.status()).toBe(200);
  const stateJson = (await stateRes.json()) as {
    pending_proposal: { id: number };
  };
  const proposalId = stateJson.pending_proposal.id;

  // Reload Improvement tab and verify pending proposal DiffView + Approve flow
  await page.reload();
  await page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("button", { name: "Improvement" })
    .click();

  const pendingPanel = page.getByRole("region", {
    name: "Pending Improver Proposal",
  });
  await expect(pendingPanel).toBeVisible();
  await expect(
    pendingPanel.getByText(/Improve explanation clarity/),
  ).toBeVisible();
  await pendingPanel.getByRole("button", { name: "Side-by-Side" }).click();
  await pendingPanel.getByRole("button", { name: "Approve Proposal" }).click();
  await page.getByRole("button", { name: "Approve & Resume" }).click();

  await expect
    .poll(async () => {
      const res = await request.get(`${STUB_AGENT_URL}/_calls`);
      const data = (await res.json()) as { calls: StubCall[] };
      return data.calls.some(
        (c) => c.url === `/improvement/rounds/${roundId}/approve`,
      );
    })
    .toBe(true);

  // Persist approval via internal decide + mark round completed & promote v2
  const decideRes = await request.post(
    `/api/improver/rounds/${roundId}/proposals/${String(proposalId)}/decide`,
    {
      headers: AGENT_API_HEADERS,
      data: {
        decision: "approve",
        handler_id: "HND-01",
        handler_name: "Dana Whitfield",
        note: "",
      },
    },
  );
  expect(decideRes.status()).toBe(200);
  const decided = (await decideRes.json()) as { candidate_version: number };
  const newVer = decided.candidate_version;
  expect(newVer).toBeGreaterThanOrEqual(2);

  await request.post(`/api/improver/rounds/${roundId}/state`, {
    headers: AGENT_API_HEADERS,
    data: {
      status: "completed",
      stage: "completed",
      stage_detail: "Completed in E2E",
      add_improver_cost_usd: 0.0,
      error_message: null,
      pending_proposal: null,
    },
  });

  // 3. Configuration tab: view v1..vN, inspect Unified & Side-by-Side diff, and roll back
  await page.reload();
  await page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("button", { name: "Configuration" })
    .click();
  await expect(
    page.getByRole("heading", { name: "Version Comparison & Diff" }),
  ).toBeVisible();
  await expect(page.getByText(`v${String(newVer)}`).first()).toBeVisible();

  // Roll back using the UI button + ConfirmDialog
  const targetRollbackBtn = page
    .getByRole("button", { name: "Roll back", exact: true })
    .first();
  await expect(targetRollbackBtn).toBeVisible();
  await targetRollbackBtn.click();
  await page.getByLabel("Rollback reason").fill("E2E rollback verification");
  await page.getByRole("button", { name: /^Confirm Rollback/ }).click();
  await expect(page.getByText("E2E rollback verification")).toBeVisible();

  // 4. Settings tab: update spending limit, switch theme to Dark & back to Light
  await page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("button", { name: "Settings" })
    .click();
  await expect(
    page.getByRole("heading", { name: "Settings", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Dark", exact: true }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.getByRole("button", { name: "Light", exact: true }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");

  const limitInput = page.getByLabel("Spending Limit per Round (USD)");
  await limitInput.fill("0.75");
  await page.getByRole("button", { name: "Save settings" }).first().click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Save settings" })
    .click();
  await expect(limitInput).toHaveValue("0.75");

  // Restore limit to 0.50 so DB stays clean
  await limitInput.fill("0.5");
  await page.getByRole("button", { name: "Save settings" }).first().click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Save settings" })
    .click();

  // 5. Sign out and sign in as Marcus Oyelaran -> verify UI read-only & backend 403
  await signOutAndSignInAs(page, MARCUS_EMAIL);
  await page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("button", { name: "Settings" })
    .click();
  await expect(
    page.getByRole("button", { name: "Save settings" }),
  ).toBeDisabled();
  await expect(page.getByText(/read-only access/)).toBeVisible();

  await page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("button", { name: "Improvement" })
    .click();
  await expect(
    page.getByRole("button", { name: "Start Improvement Round" }),
  ).toHaveCount(0);

  const marcusStartRes = await request.post("/api/improvement/rounds/start", {
    headers: marcusHeaders,
  });
  expect(marcusStartRes.status()).toBe(403);

  // Confirm Dana still gets authorized response (not 403)
  const danaSettingsRes = await request.get("/api/settings", {
    headers: danaHeaders,
  });
  expect(danaSettingsRes.status()).toBe(200);
});
