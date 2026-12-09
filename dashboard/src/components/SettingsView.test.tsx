import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MOCK_HANDLERS } from "../testFixtures";
import type { AllowedModelDetail, PlatformSettingsDetail } from "../types";
import { SettingsView } from "./SettingsView";

const MOCK_SETTINGS: PlatformSettingsDetail = {
  payout_approval_limit: 1000,
  objective_accuracy: 0.6,
  objective_grade: 1.0,
  noise_accuracy: 0.1,
  noise_grade: 0.15,
  noise_cost_per_claim: 0.15,
  noise_seconds_per_claim: 0.15,
  tolerance_accuracy: 0.1,
  tolerance_grade: 0.15,
  tolerance_cost_per_claim: 1.0,
  tolerance_seconds_per_claim: 0.25,
  round_spending_limit_usd: 0.5,
  improver_eval_concurrency: 25,
  default_auto_rounds: 3,
  updated_by: "HND-01",
  updated_by_name: "Dana Whitfield",
  updated_at: "2026-12-09T10:00:00Z",
};

const MOCK_MODELS: AllowedModelDetail[] = [
  {
    model: "openai/gpt-6-luna",
    reasoning_efforts: ["low", "medium"],
    input_price_per_million: 0.1,
    output_price_per_million: 0.5,
  },
  {
    model: "openai/gpt-6.1-terra",
    reasoning_efforts: ["low"],
    input_price_per_million: 1.0,
    output_price_per_million: 5.0,
  },
];

describe("SettingsView", () => {
  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("allows senior handler to edit and save settings with confirmation and switch theme", async () => {
    const onSave = vi.fn(() => Promise.resolve());
    const onTheme = vi.fn();

    render(
      <SettingsView
        settings={MOCK_SETTINGS}
        allowedModels={MOCK_MODELS}
        currentHandler={MOCK_HANDLERS[0]}
        themePreference="light"
        isBusy={false}
        onSaveSettings={onSave}
        onChangeTheme={onTheme}
      />,
    );

    expect(screen.getByText("openai/gpt-6-luna")).toBeTruthy();
    expect(screen.getByText("openai/gpt-6.1-terra")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "System" }));
    expect(onTheme).toHaveBeenCalledWith("system");

    fireEvent.change(screen.getByLabelText("Payout Approval Limit (USD)"), {
      target: { value: "750" },
    });
    fireEvent.change(screen.getByLabelText("Default Auto Mode Rounds (1–10)"), {
      target: { value: "5" },
    });

    fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
    await waitFor(() => {
      expect(screen.getByRole("dialog")).toBeTruthy();
    });
    const dialogButtons = screen.getAllByRole("button", {
      name: "Save settings",
    });
    fireEvent.click(dialogButtons[dialogButtons.length - 1]);

    await waitFor(() => {
      expect(onSave).toHaveBeenCalledWith(
        expect.objectContaining({
          payout_approval_limit: 750,
          default_auto_rounds: 5,
        }),
      );
    });
  });

  it("shows read-only notice and disables saving for Marcus Oyelaran", () => {
    render(
      <SettingsView
        settings={MOCK_SETTINGS}
        allowedModels={MOCK_MODELS}
        currentHandler={MOCK_HANDLERS[1]}
        themePreference="dark"
        isBusy={false}
        onSaveSettings={vi.fn(() => Promise.resolve())}
        onChangeTheme={vi.fn()}
      />,
    );

    expect(
      screen.getByText(/has read-only access to platform settings/),
    ).toBeTruthy();
    expect(
      screen
        .getByRole("button", { name: "Save settings" })
        .hasAttribute("disabled"),
    ).toBe(true);
  });
});
