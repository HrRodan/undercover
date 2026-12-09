import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MOCK_HANDLERS } from "../testFixtures";
import type {
  ConfigDiffResponse,
  ConfigRollbackDetail,
  ConfigVersionDetail,
} from "../types";
import { ConfigurationView } from "./ConfigurationView";

const V1: ConfigVersionDetail = {
  version: 1,
  parent_version: null,
  instructions: "Line 1\nLine 2\nLine 3",
  model: "openai/gpt-6-luna",
  reasoning_effort: "low",
  reason: "Seeded baseline.",
  source: "seed",
  status: "kept",
  is_current: false,
  proposed_by: "System seed",
  approved_by: null,
  approved_by_name: "System seed",
  round_id: null,
  diff_added_lines: 0,
  diff_removed_lines: 0,
  created_at: "2026-12-09T10:00:00Z",
  approved_at: "2026-12-09T10:00:00Z",
  held_out_scores: {
    runs_counted: 2,
    decision_accuracy: 0.84,
    accuracy: 0.8,
    grade: 2.1,
    cost_of_mistakes: 450,
    straight_through_rate: 0.9,
    cost_per_claim: 0.002,
    seconds_per_claim: 5.5,
  },
  eval_scores: null,
};

const V2: ConfigVersionDetail = {
  ...V1,
  version: 2,
  parent_version: 1,
  instructions: "Line 1\nLine 2 updated\nLine 3\nLine 4 added",
  model: "anthropic/claude-haiku-5.5",
  reasoning_effort: "medium",
  reason: "Add date verification rule.",
  source: "improver",
  status: "active",
  is_current: true,
  proposed_by: "improver",
  approved_by: "HND-01",
  approved_by_name: "Dana Whitfield",
  diff_added_lines: 2,
  diff_removed_lines: 1,
};

const MOCK_DIFF: ConfigDiffResponse = {
  from_version: 1,
  to_version: 2,
  from_model: "openai/gpt-6-luna",
  to_model: "anthropic/claude-haiku-5.5",
  from_reasoning_effort: "low",
  to_reasoning_effort: "medium",
  model_changed: true,
  reasoning_effort_changed: true,
  diff: {
    added_lines: 2,
    removed_lines: 1,
    lines: [
      { line_type: "context", old_line: 1, new_line: 1, text: "Line 1" },
      { line_type: "remove", old_line: 2, new_line: null, text: "Line 2" },
      { line_type: "add", old_line: null, new_line: 2, text: "Line 2 updated" },
      { line_type: "context", old_line: 3, new_line: 3, text: "Line 3" },
      { line_type: "add", old_line: null, new_line: 4, text: "Line 4 added" },
    ],
    unified_diff: "--- before\n+++ after\n-Line 2\n+Line 2 updated",
  },
};

const MOCK_ROLLBACKS: ConfigRollbackDetail[] = [
  {
    id: 1,
    from_version: 2,
    to_version: 1,
    reason: "Previous test rollback",
    handler_id: "HND-01",
    handler_name: "Dana Whitfield",
    created_at: "2026-12-09T11:00:00Z",
  },
];

describe("ConfigurationView & DiffView", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders versions, Unified & Side-by-Side diffs, rollback confirmation, and reference tabs", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          new Response(JSON.stringify(MOCK_DIFF), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        ),
      ),
    );
    const onRollback = vi.fn(() => Promise.resolve());

    render(
      <ConfigurationView
        versions={[V2, V1]}
        rollbacks={MOCK_ROLLBACKS}
        currentHandler={MOCK_HANDLERS[0]}
        policyWording={{ version: "2026.1", content: "Policy Wording Text" }}
        claimsManual={{ version: "2026.2", content: "Claims Manual Text" }}
        isBusy={false}
        onRollback={onRollback}
      />,
    );

    expect(screen.getByText("Active: v2")).toBeTruthy();
    expect(screen.getByText("Previous test rollback")).toBeTruthy();

    await waitFor(() => {
      expect(screen.getByText("Line 2 updated")).toBeTruthy();
    });

    // Switch DiffView to Side-by-Side and toggle Changes only
    fireEvent.click(screen.getByRole("button", { name: "Side-by-Side" }));
    expect(screen.getByText("Before")).toBeTruthy();
    expect(screen.getByText("After")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Changes only" }));
    fireEvent.click(screen.getByRole("button", { name: "Unified" }));

    // Switch reference document tabs
    fireEvent.click(
      screen.getByRole("button", { name: /Policy Wording \(2026.1\)/ }),
    );
    expect(screen.getByText("Policy Wording Text")).toBeTruthy();
    fireEvent.click(
      screen.getByRole("button", { name: /Claims Handling Manual/ }),
    );
    expect(screen.getByText("Claims Manual Text")).toBeTruthy();

    // Open Rollback confirmation dialog for v1, enter reason, and confirm
    fireEvent.click(screen.getByRole("button", { name: "Roll back" }));
    await waitFor(() => {
      expect(screen.getByRole("dialog")).toBeTruthy();
    });
    fireEvent.change(screen.getByLabelText("Rollback reason"), {
      target: { value: "Reverting for audit" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Confirm Rollback to v1" }),
    );
    await waitFor(() => {
      expect(onRollback).toHaveBeenCalledWith(1, "Reverting for audit");
    });
  });

  it("disables rollback for non-senior handlers like Marcus Oyelaran", () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(
          new Response(JSON.stringify(MOCK_DIFF), {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }),
        ),
      ),
    );
    render(
      <ConfigurationView
        versions={[V2, V1]}
        rollbacks={[]}
        currentHandler={MOCK_HANDLERS[1]}
        policyWording={null}
        claimsManual={null}
        isBusy={false}
        onRollback={vi.fn(() => Promise.resolve())}
      />,
    );
    expect(
      screen
        .getByRole("button", { name: "Roll back" })
        .hasAttribute("disabled"),
    ).toBe(true);
    expect(
      screen.getByText("Senior handler required for rollback"),
    ).toBeTruthy();
  });
});
