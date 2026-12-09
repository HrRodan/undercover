import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MOCK_CONFIG_V1, MOCK_PLATFORM_SETTINGS } from "../swarmFixtures";
import { MOCK_HANDLERS } from "../testFixtures";
import type {
  AutoImprovementSessionDetail,
  ConfigVersionDetail,
  ImprovementRoundDetail,
  RecipeVersionDetail,
} from "../types";
import { ImprovementView } from "./ImprovementView";

const MOCK_V2: ConfigVersionDetail = {
  ...MOCK_CONFIG_V1,
  version: 2,
  parent_version: 1,
  instructions:
    "You are the UnderCover Claim Agent.\nCheck receipts carefully.",
  model: "openai/gpt-6-luna",
  reasoning_effort: "medium",
  reason: "Clarify receipt validation.",
  source: "improver",
  status: "active",
  is_current: true,
  approved_by: "HND-01",
  approved_by_name: "Dana Whitfield",
  diff_added_lines: 1,
  diff_removed_lines: 0,
  held_out_scores: {
    runs_counted: 2,
    decision_accuracy: 0.88,
    accuracy: 0.84,
    grade: 2.25,
    cost_of_mistakes: 150,
    straight_through_rate: 0.92,
    cost_per_claim: 0.003,
    seconds_per_claim: 6.5,
  },
};

const MOCK_V1_SCORED: ConfigVersionDetail = {
  ...MOCK_CONFIG_V1,
  is_current: false,
  status: "kept",
  held_out_scores: {
    runs_counted: 2,
    decision_accuracy: 0.72,
    accuracy: 0.68,
    grade: 1.55,
    cost_of_mistakes: 900,
    straight_through_rate: 0.88,
    cost_per_claim: 0.0025,
    seconds_per_claim: 7.0,
  },
};

const MOCK_WAITING_ROUND: ImprovementRoundDetail = {
  round_id: "RND-20261209-001",
  round_number: 1,
  thread_id: "improver-RND-20261209-001",
  mode: "manual",
  auto_session_id: null,
  status: "waiting_approval",
  stage: "waiting_config_approval",
  stage_detail: "Waiting for senior handler approval on proposed config",
  base_version: 1,
  candidate_version: null,
  recipe_version: 1,
  new_recipe_version: null,
  started_by: "HND-01",
  started_by_name: "Dana Whitfield",
  kept: null,
  verdict_reason: null,
  held_out_before: MOCK_V1_SCORED.held_out_scores,
  held_out_after: null,
  settings_snapshot: MOCK_PLATFORM_SETTINGS,
  improver_cost_usd: 0.015,
  eval_cost_usd: 0.04,
  judge_cost_usd: 0.006,
  total_cost_usd: 0.061,
  error_message: null,
  pending_proposal: {
    id: 11,
    round_id: "RND-20261209-001",
    kind: "config",
    status: "pending",
    tool_call_id: "tc-1",
    proposed_model: "openai/gpt-6-luna",
    proposed_reasoning_effort: "medium",
    proposed_text: "Updated instructions with baggage receipt check.",
    base_model: "openai/gpt-6-luna",
    base_reasoning_effort: "low",
    reason: "Fixes missed baggage delay receipts.",
    decision_by: null,
    decision_by_name: null,
    decision_note: null,
    resulting_version: null,
    diff: {
      added_lines: 1,
      removed_lines: 1,
      unified_diff: "-old\n+new",
      lines: [
        { line_type: "remove", old_line: 1, new_line: null, text: "Old rule." },
        {
          line_type: "add",
          old_line: null,
          new_line: 1,
          text: "Check receipts carefully.",
        },
      ],
    },
    created_at: "2026-12-09T12:00:00Z",
    decided_at: null,
  },
  proposals: [
    {
      id: 11,
      round_id: "RND-20261209-001",
      kind: "config",
      status: "pending",
      tool_call_id: "tc-1",
      proposed_model: "openai/gpt-6-luna",
      proposed_reasoning_effort: "medium",
      proposed_text: "Updated instructions with baggage receipt check.",
      base_model: "openai/gpt-6-luna",
      base_reasoning_effort: "low",
      reason: "Fixes missed baggage delay receipts.",
      decision_by: null,
      decision_by_name: null,
      decision_note: null,
      resulting_version: null,
      diff: {
        added_lines: 1,
        removed_lines: 1,
        unified_diff: "-old\n+new",
        lines: [
          {
            line_type: "remove",
            old_line: 1,
            new_line: null,
            text: "Old rule.",
          },
          {
            line_type: "add",
            old_line: null,
            new_line: 1,
            text: "Check receipts carefully.",
          },
        ],
      },
      created_at: "2026-12-09T12:00:00Z",
      decided_at: null,
    },
  ],
  started_at: "2026-12-09T11:55:00Z",
  finished_at: null,
};

const MOCK_RECIPES: RecipeVersionDetail[] = [
  {
    version: 2,
    parent_version: 1,
    content: "1. Read results.\n2. Fix systemic gaps.\n3. Propose recipe.",
    reason: "Prefer general policy rules over per-claim patches.",
    is_current: true,
    proposed_by: "Improver Agent",
    approved_by: "HND-01",
    approved_by_name: "Dana Whitfield",
    round_id: "RND-20261209-001",
    diff_added_lines: 1,
    diff_removed_lines: 1,
    created_at: "2026-12-09T12:15:00Z",
    approved_at: "2026-12-09T12:16:00Z",
  },
  {
    version: 1,
    parent_version: null,
    content: "1. Read results.\n2. Patch misses.\n3. Propose recipe.",
    reason: "Initial recipe.",
    is_current: false,
    proposed_by: "System seed",
    approved_by: null,
    approved_by_name: "System seed",
    round_id: null,
    diff_added_lines: 0,
    diff_removed_lines: 0,
    created_at: "2026-12-09T10:00:00Z",
    approved_at: "2026-12-09T10:00:00Z",
  },
];

describe("ImprovementView", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders pending proposal diff, supports approve/reject/stop, chart, rounds & recipe diff", async () => {
    const onApprove = vi.fn();
    const onReject = vi.fn();
    const onStop = vi.fn();
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          new Response(
            JSON.stringify({
              from_version: 1,
              to_version: 2,
              diff: {
                added_lines: 1,
                removed_lines: 1,
                unified_diff: "-patch\n+systemic",
                lines: [
                  {
                    line_type: "remove",
                    old_line: 2,
                    new_line: null,
                    text: "2. Patch misses.",
                  },
                  {
                    line_type: "add",
                    old_line: null,
                    new_line: 2,
                    text: "2. Fix systemic gaps.",
                  },
                ],
              },
            }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        ),
      ),
    );

    render(
      <ImprovementView
        rounds={[MOCK_WAITING_ROUND]}
        activeAutoSession={null}
        configVersions={[MOCK_V2, MOCK_V1_SCORED]}
        recipes={MOCK_RECIPES}
        settings={MOCK_PLATFORM_SETTINGS}
        currentHandler={MOCK_HANDLERS[0]}
        isBusy={false}
        onStartManualRound={vi.fn()}
        onStartAutoMode={vi.fn()}
        onApproveProposal={onApprove}
        onRejectProposal={onReject}
        onStopRound={onStop}
      />,
    );

    // Trend chart SVG rendered
    expect(
      screen.getByRole("img", {
        name: /Held-out accuracy and judge grade/,
      }),
    ).toBeTruthy();

    // Pending proposal card & DiffView rendered
    const pendingPanel = screen.getByLabelText("Pending Improver Proposal");
    expect(
      within(pendingPanel).getByText(/Fixes missed baggage delay receipts/),
    ).toBeTruthy();
    expect(
      within(pendingPanel).getByText("Check receipts carefully."),
    ).toBeTruthy();

    // Approve with confirmation dialog
    fireEvent.click(
      within(pendingPanel).getByRole("button", { name: "Approve Proposal" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Approve & Resume" }));
    expect(onApprove).toHaveBeenCalledWith("RND-20261209-001");

    // Reject with reason
    fireEvent.change(
      within(pendingPanel).getByLabelText(/Reject with feedback/),
      { target: { value: "Keep it shorter." } },
    );
    fireEvent.click(
      within(pendingPanel).getByRole("button", { name: "Reject" }),
    );
    expect(onReject).toHaveBeenCalledWith(
      "RND-20261209-001",
      "Keep it shorter.",
    );

    // Stop round via confirm dialog
    fireEvent.click(screen.getByRole("button", { name: "Stop Round" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm Stop" }));
    expect(onStop).toHaveBeenCalledWith("RND-20261209-001");

    // Expand round diffs in history table
    fireEvent.click(screen.getByRole("button", { name: "Diffs (1)" }));
    expect(screen.getByText("Configuration Proposal")).toBeTruthy();

    // Load recipe diff v1 -> v2
    fireEvent.click(screen.getByRole("button", { name: "Diff vs v1" }));
    await waitFor(() => {
      expect(screen.getByText("2. Fix systemic gaps.")).toBeTruthy();
    });
  });

  it("supports switching to Auto Mode with configurable X rounds and blocks junior handler", () => {
    const onStartManual = vi.fn();
    const onStartAuto = vi.fn();
    const autoSess: AutoImprovementSessionDetail = {
      session_id: "AUTO-1",
      status: "completed",
      target_rounds: 3,
      completed_rounds: 3,
      allow_auto_recipe: false,
      started_by: "HND-01",
      started_by_name: "Dana Whitfield",
      stop_reason: null,
      total_cost_usd: 0.42,
      started_at: "2026-12-09T10:00:00Z",
      finished_at: "2026-12-09T10:20:00Z",
    };

    const { rerender } = render(
      <ImprovementView
        rounds={[]}
        activeAutoSession={autoSess}
        configVersions={[MOCK_CONFIG_V1]}
        recipes={MOCK_RECIPES}
        settings={MOCK_PLATFORM_SETTINGS}
        currentHandler={MOCK_HANDLERS[0]}
        isBusy={false}
        onStartManualRound={onStartManual}
        onStartAutoMode={onStartAuto}
        onApproveProposal={vi.fn()}
        onRejectProposal={vi.fn()}
        onStopRound={vi.fn()}
      />,
    );

    // Start manual round
    fireEvent.click(
      screen.getByRole("button", { name: "Start Improvement Round" }),
    );
    expect(onStartManual).toHaveBeenCalledTimes(1);

    // Switch to Auto Mode, set 5 rounds, toggle allow_auto_recipe, launch
    fireEvent.click(screen.getByRole("button", { name: "Auto Mode" }));
    fireEvent.change(screen.getByLabelText("Rounds (1–10)"), {
      target: { value: "5" },
    });
    fireEvent.click(screen.getByLabelText("Auto-approve recipe updates"));
    fireEvent.click(
      screen.getByRole("button", { name: "Start Auto Mode (5 Rounds)" }),
    );
    expect(onStartAuto).toHaveBeenCalledWith(5, true);

    // Re-render as Marcus (non-senior handler) -> controls replaced with read-only notice
    const marcus = { ...MOCK_HANDLERS[1], can_approve_over_limit: false };
    rerender(
      <ImprovementView
        rounds={[MOCK_WAITING_ROUND]}
        activeAutoSession={null}
        configVersions={[MOCK_CONFIG_V1]}
        recipes={MOCK_RECIPES}
        settings={MOCK_PLATFORM_SETTINGS}
        currentHandler={marcus}
        isBusy={false}
        onStartManualRound={onStartManual}
        onStartAutoMode={onStartAuto}
        onApproveProposal={vi.fn()}
        onRejectProposal={vi.fn()}
        onStopRound={vi.fn()}
      />,
    );
    expect(
      screen.queryByRole("button", { name: "Approve Proposal" }),
    ).toBeNull();
    expect(
      screen.getAllByText(/Only senior handlers authorized/).length,
    ).toBeGreaterThan(0);
  });
});
