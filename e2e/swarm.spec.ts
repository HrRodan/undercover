import { expect, test, type APIRequestContext } from "@playwright/test";
import {
  AGENT_API_HEADERS,
  DANA_EMAIL,
  getAuthHeaders,
  signInAs,
} from "./authHelper";

const STUB_AGENT_URL = "http://127.0.0.1:18003";

interface StubCall {
  method: string;
  url: string;
  body: Record<string, unknown> | null;
}

interface PrepareEvalResponse {
  run_id: string;
  dataset: string;
  tiny_only: boolean;
  claim_ids: string[];
}

interface ClaimSummaryRow {
  claim_id: string;
}

async function recordEvalCopyOutcome(
  request: APIRequestContext,
  runId: string,
  copyId: string,
  index: number,
): Promise<void> {
  const isFirst = index === 0;
  await request.post(`/api/claims/${copyId}/model-calls`, {
    headers: AGENT_API_HEADERS,
    data: {
      run_id: runId,
      attempt_number: 1,
      node_name: "decide",
      phase: "initial",
      model_name: "openai/gpt-6-luna",
      reasoning_effort: "low",
      input_tokens: 1400,
      output_tokens: 260,
      reasoning_tokens: 80,
      cached_tokens: 200,
      total_tokens: 1740,
      cost_usd: 0.0042,
      duration_seconds: 1.85,
    },
  });
  await request.post(`/api/claims/${copyId}/work-segments`, {
    headers: AGENT_API_HEADERS,
    data: {
      run_id: runId,
      attempt_number: 1,
      phase: "initial",
      outcome: "decided",
      started_at: "2026-12-07T10:00:00Z",
      finished_at: "2026-12-07T10:00:02Z",
      duration_seconds: 2.1,
      model_calls_count: 1,
      tool_calls_count: 2,
      cost_usd: 0.0042,
      total_tokens: 1740,
    },
  });
  await request.post(`/api/claims/${copyId}/decision`, {
    headers: AGENT_API_HEADERS,
    data: {
      decision: isFirst ? "decline" : "refer",
      payout: 0.0,
      policy_section: "Section 3: Trip Cancellation",
      reason: isFirst
        ? "Simulated evaluation decline for E2E verification."
        : "Simulated evaluation referral for E2E verification.",
    },
  });
}

test("starts swarm dispatch with N, starts evaluation with N, and renders Scoreboard measures, misses, and read-only eval copy telemetry", async ({
  page,
  request,
}) => {
  const headers = await getAuthHeaders(request, DANA_EMAIL);
  await request.post(`${STUB_AGENT_URL}/_clear`);
  await request.post("/api/claims/reset", { headers });
  await signInAs(page, DANA_EMAIL);

  // 1. Start a swarm dispatch for 10 claims with 7 parallel agents -> reaches stub /dispatch
  await page.getByLabel("Claims to process").selectOption("10");
  await page.getByLabel("Parallel agents for queue dispatch").fill("7");
  await page.getByRole("button", { name: "Start Dispatch" }).click();

  await expect
    .poll(async () => {
      const res = await request.get(`${STUB_AGENT_URL}/_calls`);
      const data = (await res.json()) as { calls: StubCall[] };
      return data.calls.some(
        (c) =>
          c.url === "/dispatch" &&
          c.body?.concurrency === 7 &&
          c.body.max_claims === 10,
      );
    })
    .toBe(true);

  // 2. Navigate to Scoreboard and launch a held_out tiny evaluation with N=5
  await page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("button", { name: "Scoreboard" })
    .click();

  await expect(
    page.getByRole("heading", { name: "Scoreboard", exact: true }),
  ).toBeVisible();

  await page.getByLabel("Evaluation dataset").selectOption("held_out");
  await page.getByLabel("Claims to evaluate").selectOption("tiny");
  await page.getByLabel("Parallel agents for evaluation").fill("5");
  await page.getByRole("button", { name: "Start Evaluation" }).click();

  await expect
    .poll(async () => {
      const res = await request.get(`${STUB_AGENT_URL}/_calls`);
      const data = (await res.json()) as { calls: StubCall[] };
      return data.calls.some(
        (c) =>
          c.url === "/evaluate" &&
          c.body !== null &&
          c.body.dataset === "held_out" &&
          c.body.tiny_only === true &&
          c.body.concurrency === 5,
      );
    })
    .toBe(true);

  // 3. Play out an evaluation end-to-end via the backend API (isolated copies)
  const runId = `EVL-E2E-${String(Date.now())}`;
  const prepRes = await request.post("/api/evaluations/prepare", {
    headers: AGENT_API_HEADERS,
    data: {
      run_id: runId,
      dataset: "held_out",
      tiny_only: true,
      concurrency: 5,
      model_name: "openai/gpt-6-luna",
      reasoning_effort: "low",
    },
  });
  expect(prepRes.status()).toBe(200);
  const prepared = (await prepRes.json()) as PrepareEvalResponse;
  expect(prepared.claim_ids).toHaveLength(5);

  for (const [index, copyId] of prepared.claim_ids.entries()) {
    await recordEvalCopyOutcome(request, runId, copyId, index);
  }

  const scoreRes = await request.post(`/api/evaluations/${runId}/score`, {
    headers: AGENT_API_HEADERS,
    data: { status: "completed" },
  });
  expect(scoreRes.status()).toBe(200);

  // Operational queue must remain untouched at 76 claims
  const claimsRes = await request.get("/api/claims", { headers });
  const operationalClaims = (await claimsRes.json()) as ClaimSummaryRow[];
  expect(operationalClaims).toHaveLength(76);

  // 4. Reload Scoreboard and verify every measure, misses, and read-only eval copy
  await page.reload();
  await page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("button", { name: "Scoreboard" })
    .click();

  const scoreboard = page.getByRole("region", {
    name: "Evaluation Scoreboard",
  });
  await expect(scoreboard.getByText(runId).first()).toBeVisible();
  await expect(
    scoreboard.getByRole("cell", { name: "Held-Out Set (tiny 5)" }).first(),
  ).toBeVisible();
  await expect(scoreboard.getByText("$0.0042").first()).toBeVisible();
  await expect(scoreboard.getByText("openai/gpt-6-luna").first()).toBeVisible();

  // Click the first evaluation copy ID -> opens read-only Claim Detail with telemetry and NO sign-off controls
  const evalClaimsPanel = page.getByRole("region", {
    name: `Evaluation ${runId} Claims`,
  });
  const firstCopyId = prepared.claim_ids[0];
  expect(firstCopyId).toBeDefined();
  await evalClaimsPanel.getByRole("button", { name: firstCopyId }).click();

  await expect(page.getByText("Evaluation Copy (Read-Only)")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Execution & Cost Telemetry" }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve & Pay" })).toHaveCount(
    0,
  );
  await expect(page.getByRole("button", { name: "Reset Claim" })).toHaveCount(
    0,
  );

  // Return cleanly to Scoreboard
  await page.getByRole("button", { name: "Back to Scoreboard" }).click();
  await expect(
    page.getByRole("heading", { name: "Scoreboard", exact: true }),
  ).toBeVisible();
});
