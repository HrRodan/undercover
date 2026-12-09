# UnderCover Self-Improving Claim Agent, Versioned Configuration & Handler Sign-In Plan

> **SIDENOTE (from `docs/IMPROVE.md`):** For consistency with the course, please read `labs/week2day5.ipynb` and build the judge, the configuration's versions and the improver in the same style as the lab. Where the lab and this brief differ, follow the brief. Include this sidenote in your plan too.

> **Project Adaptations (Agreed Scope):** This plan adapts `docs/IMPROVE.md` to our existing Week 2 Day 4 platform (durable hand-written LangGraph `StateGraph` Claim Agent with `policy_wording.md` + `claims_manual.md`, `prechecks`, `calculate_payout`, `qdrant-find`, `ask_handler`, Handler Inbox, Payouts Ledger, granular telemetry, and 4 evaluation datasets) with four explicit enhancements:
> 1. **Models strictly from `labs/week2day5.ipynb`**: Judge = `liquid/d1.3-ultra`, Improver = `openai/gpt-6.1-terra` (`medium`), Allowed Claim Agent models = `openai/gpt-6-luna` (`low`, `medium`), `meta/muse-ember` (`low`, `medium`), `anthropic/claude-haiku-5.5` (`low`, `medium`), and `openai/gpt-6.1-terra` (`low`).
> 2. **First-class Configuration Versioning & Manual Rollback in the Web UI**: Clear active-version indicator across the app, full lineage (`parent_version`, provenance, status, held-out scores), and one-click manual **Roll back to vN** with an audited rollback log and pre-rollback diff confirmation.
> 3. **Clear, Traceable Diff Viewer everywhere**: Structured backend `difflib` engine powering a reusable `<DiffView />` component (Unified & Side-by-Side modes, line numbers, color-coded additions/removals, and model/reasoning metadata deltas) for comparing any version against its parent, any two versions `vA -> vB`, pending proposals, and recipe versions.
> 4. **Optional Auto Mode (`X` configurable rounds)** + **Rich Optimizer Context**: Alongside interactive Human-in-the-Loop (HITL) rounds, authorized senior handlers can run an automated multi-round optimization batch (`1..10` configurable rounds, stoppable at any time, bounded by per-round and session spending limits, using the exact same deterministic held-out keep/rollback gate). The optimizer receives comprehensive evaluation diagnostics tailored to our full LangGraph Claim Agent (including `mistake_type`, `policy_section`, judge probabilities, failure-pattern summaries, telemetry, rejection history, and per-model cost estimates — while never seeing held-out claims or decisions).

---

## 1. Gap Analysis & Project Adaptations

| Area | Current Implementation (`week2day4`) | `docs/IMPROVE.md` + `labs/week2day5.ipynb` | Adapted Plan Decision |
| :--- | :--- | :--- | :--- |
| **Handler identity & auth** | Unauthenticated `localStorage` "Acting as" dropdown (`HND-01..HND-05` in `data/handlers.json`, all `can_approve_over_limit: true`). | Supabase Auth email/password sign-in (`@supabase/supabase-js`, no sign-up), PyJWT JWKS verification on backend, `can_approve_over_limit: false` for Marcus Oyelaran & Priya Raman. | **Adopt Supabase Auth.** Keep all 5 handlers in `data/handlers.json` (all have emails), set `can_approve_over_limit: false` for Marcus (`HND-02`) and Priya (`HND-03`). Protect every handler mutation route (including Handler Inbox responses, sign-offs, dispatches, evals, rounds, rollbacks, settings). Add offline `e2e/stub_auth_service.py` so `npm run check` stays 100% offline. |
| **Models (Claim Agent, Judge, Improver)** | Claim agent uses `openai/gpt-6-luna` (`low`); no judge or improver. | Brief mentions `typesafe/jev-1.13` and Luna (`medium`) for improver; **`labs/week2day5.ipynb` uses `liquid/d1.3-ultra` (Judge), `openai/gpt-6.1-terra` (`medium`, Improver), and 4 allowed claim models**. | **Follow the notebook's models (user priority).** Default Judge = `liquid/d1.3-ultra` (`JUDGE_MODEL`), Improver = `openai/gpt-6.1-terra` (`medium`), Allowed Claim Models in `data/allowed_models.json` = `openai/gpt-6-luna`, `meta/muse-ember`, `anthropic/claude-haiku-5.5`, `openai/gpt-6.1-terra` with exact numeric token prices. Keep `MODEL_NAME` free-model override support (`reasoning_effort="default"`, price `0`, judge skipped). |
| **Configuration versioning & rollback** | Single mutable `instructions` row synced from `backend/seed.py`; model/effort read from env only. | Versioned `(instructions, model, reasoning_effort)` records; automatic keep/rollback in improvement rounds; **Configuration** page replaces Instructions. | **Adopt & upgrade.** Add `config_versions` + `config_rollbacks` tables, `parent_version` lineage, `config_version` recorded on every dispatch/evaluation `agent_runs` row, agent-safe score-free fetch endpoint, **manual Rollback to any version** in the UI (with diff preview + confirmation dialog + audit log), and an **any-to-any Version Diff Viewer** (`Unified` & `Side-by-Side`). |
| **Explanation Judge** | Code-only evaluation scoring (`decision_accuracy`, `accuracy`, `cost_of_mistakes`, `straight_through_rate`, etc.). `eval_answer_keys` already stores `reason` and `reference`. | Reference-guided judge via OpenRouter Decisions Alpha (`grade` 0–3 over `F/C/B/A`, `same_grounds` noul, `same_section` noul), parallel grading in `score_evaluation` (`10s` timeout, no SDK retries), separate `judge_cost_usd`. | **Adopt in `backend/judge.py`.** Use `liquid/d1.3-ultra` via `openrouter` SDK (`server_url` from `OPENROUTER_DECISIONS_URL`). Letter = argmax of probabilities (never rounded score). Undecided claims get `F`/`0.0` without calling judge; failed/timed-out calls stay ungraded and excluded from `avg_grade`. Add `e2e/stub_judge_service.py` for offline E2E. |
| **Improver agent & information access** | 5-part agent architecture (`graph.py`, `tools.py`, `checkpointer.py`, `main.py`, `dispatcher.py`). Claim agent has `policy_wording.md`, `claims_manual.md`, `prechecks`, `calculate_payout`, `qdrant-find`, `ask_handler`. | 6th part `agent/improver.py` (`create_agent`, `parallel_tool_calls=False`, `HumanInTheLoopMiddleware` on `propose_change`/`propose_recipe`, `PostgresSaver`), 4 lab tools (`read_results`, `propose_change`, `run_evaluation`, `propose_recipe`), dedicated client module separate from claim agent. | **Adopt & enrich.** Put improver client in `agent/improver_api.py` (strictly isolated from `agent/tools.py`). Enrich `read_results` with our project's full evaluation diagnostics (`mistake_type`, `policy_section`, judge grades + `same_grounds`/`same_section`, failure-pattern summary, per-claim telemetry, rejection history, per-model budget estimates) while enforcing zero leakage of held-out claim details. |
| **Improvement execution modes** | None. | Single-round interactive HITL mode (pause on `propose_change` and `propose_recipe`). | **Add Optional Auto Mode (`X` rounds).** Keep HITL mode as default; add an optional **Auto Mode** toggle where an authorized handler sets `X` (`1..10` rounds, default `3`) and `allow_auto_recipe` (default `true`). Runs up to `X` sequential rounds under one `auto_session_id`, auto-approving valid proposals with full diff/audit logging (`Auto (started by <handler>)`), enforcing the exact same held-out keep/rollback gate and spending caps, and supporting immediate graceful Stop. |
| **Settings & Theme** | Approval limit fixed from `data/company.json`; topbar Light/Dark toggle (not persisted, no System mode). | **Settings** page for approval limit, objectives, noise, tolerance, round spending limit, eval concurrency (25), read-only allowed models, and persisted `Light`/`Dark`/`System` appearance. | **Adopt in `backend/settings_store.py` & `SettingsView.tsx`.** Seed from `data/company.json` + `data/improvement_settings.json`. Sync `payout_approval_limit` live so the next claim decision uses it immediately. Also include `default_auto_rounds` setting. Persist `Light`/`Dark`/`System` in `localStorage` and apply `data-theme` cleanly in `styles.css`. |
| **Enterprise UI quality** | Clean Nordic Obsidian & Precision Daylight UI across 5 tabs. | Consistent enterprise headers, spacing, right-aligned tabular numbers with units, custom confirmation dialogs, smooth polling without layout jump, light/dark designer audit. | **Adopt across all 7 tabs** (`Claims Workspace`, `Handler Inbox`, `Payouts Ledger`, `Scoreboard`, `Configuration`, `Improvement`, `Settings`) + `LoginView`. Add reusable `<ConfirmDialog />`, `<DiffView />`, and `<VersionScoresChart />` (pure SVG, zero new chart libs). |

---

## 2. Architecture Overview

### 2.1 Models & Seed Files (from `labs/week2day5.ipynb`)

1. **`data/allowed_models.json`** (read-only on Settings page; numeric prices in USD per 1M tokens for spending estimates):
   - `openai/gpt-6-luna`: `reasoning_efforts: ["low", "medium"]`, `input_price_per_million: 0.10`, `output_price_per_million: 0.50`
   - `meta/muse-ember`: `reasoning_efforts: ["low", "medium"]`, `input_price_per_million: 0.10`, `output_price_per_million: 0.50`
   - `anthropic/claude-haiku-5.5`: `reasoning_efforts: ["low", "medium"]`, `input_price_per_million: 0.10`, `output_price_per_million: 0.50`
   - `openai/gpt-6.1-terra`: `reasoning_efforts: ["low"]`, `input_price_per_million: 1.00`, `output_price_per_million: 5.00`
2. **`data/improvement_settings.json`** (defaults from `labs/week2day5.ipynb` + `docs/IMPROVE.md`):
   - `objective_accuracy: 0.60`, `objective_grade: 1.00`
   - `noise_accuracy: 0.10`, `noise_grade: 0.15`, `noise_cost_per_claim: 0.15`, `noise_seconds_per_claim: 0.15`
   - `tolerance_accuracy: 0.10`, `tolerance_grade: 0.15`, `tolerance_cost_per_claim: 1.00`, `tolerance_seconds_per_claim: 0.25`
   - `round_spending_limit_usd: 0.50`
   - `improver_eval_concurrency: 25`
   - `default_auto_rounds: 3`
3. **`data/initial_instructions.md`** & **`data/initial_recipe.md`**:
   - `data/initial_instructions.md`: Version 1 Claim Agent instructions (extracted from our proven `CLAIM_INSTRUCTIONS`, preserving exports in `backend/seed.py`).
   - `data/initial_recipe.md`: Version 1 Improver recipe (exact 5-step recipe from `labs/week2day5.ipynb` Cell 47).
4. **Judge & Improver Models**:
   - Judge: `JUDGE_MODEL` env var, defaulting to `liquid/d1.3-ultra` (via OpenRouter Decisions Alpha at `OPENROUTER_DECISIONS_URL`, default `https://openrouter.ai`).
   - Improver: `IMPROVER_MODEL_NAME` env var, defaulting to `openai/gpt-6.1-terra` with `IMPROVER_REASONING_EFFORT=medium` and `parallel_tool_calls=False`.
   - Free-model override: When `MODEL_NAME` is set in env, both Claim Agent and Improver use `MODEL_NAME` at `reasoning_effort="default"`, Allowed Models resolves to `[MODEL_NAME]` at price `$0.00`, and Judge calls are skipped.

### 2.2 Database Schema Additions (Postgres `undercover` schema & Offline SQLite)

1. **`config_versions`**:
   - `version` (PK int, 1..N), `parent_version` (nullable int, version this change branched from), `instructions` (Text), `model` (String), `reasoning_effort` (String: `"low"`, `"medium"`, `"default"`), `reason` (Text), `source` (`"seed"` | `"improver"` | `"manual"`), `status` (`"active"` | `"kept"` | `"rolled_back"` | `"superseded"` | `"pending"`), `is_current` (Boolean, indexed), `proposed_by` (String), `approved_by` (String | None), `approved_by_name` (String | None), `round_id` (String | None, indexed), `diff_added_lines` (int), `diff_removed_lines` (int), `created_at` (String), `approved_at` (String | None).
2. **`config_rollbacks`**:
   - `id` (PK autoincrement), `from_version` (int), `to_version` (int), `reason` (Text), `handler_id` (String), `handler_name` (String), `created_at` (String).
   - Provides a full immutable audit trail whenever a senior handler manually rolls back the active configuration, without mutating historical versions or invalidating their held-out baseline scores.
3. **`recipe_versions`**:
   - `version` (PK int, 1..N), `parent_version` (nullable int), `content` (Text), `reason` (Text), `is_current` (Boolean, indexed), `proposed_by` (String), `approved_by` (String | None), `approved_by_name` (String | None), `round_id` (String | None), `diff_added_lines` (int), `diff_removed_lines` (int), `created_at` (String), `approved_at` (String | None).
4. **`platform_settings`**:
   - `id` (PK int = 1), `payout_approval_limit` (Float), `objective_accuracy` (Float), `objective_grade` (Float), `noise_accuracy` (Float), `noise_grade` (Float), `noise_cost_per_claim` (Float), `noise_seconds_per_claim` (Float), `tolerance_accuracy` (Float), `tolerance_grade` (Float), `tolerance_cost_per_claim` (Float), `tolerance_seconds_per_claim` (Float), `round_spending_limit_usd` (Float), `improver_eval_concurrency` (int), `default_auto_rounds` (int), `updated_by` (String | None), `updated_by_name` (String | None), `updated_at` (String | None).
5. **Extensions to `agent_runs` & `agent_run_claims`**:
   - `agent_runs`: add `config_version` (int, default 1, indexed), `improvement_round_id` (String | None, indexed), `is_round_eval` (Boolean, default False, indexed), `avg_grade` (Float | None), `graded_count` (int, default 0), `judge_cost_usd` (Float, default 0.0).
   - `agent_run_claims`: add `policy_section` (String | None), `handler_reference` (String | None), `judge_grade` (Float | None), `judge_letter` (String | None), `judge_same_grounds` (Float | None), `judge_same_section` (Float | None), `judge_cost_usd` (Float, default 0.0).
6. **`auto_improvement_sessions`**:
   - `session_id` (PK String, e.g., `AUTO-...`), `status` (`"running"` | `"completed"` | `"stopped"` | `"stopped_budget"` | `"failed"`), `target_rounds` (int), `completed_rounds` (int), `allow_auto_recipe` (Boolean), `started_by` (String), `started_by_name` (String), `total_cost_usd` (Float), `stop_reason` (Text | None), `started_at` (String), `finished_at` (String | None).
7. **`improvement_rounds`**:
   - `round_id` (PK String, e.g., `RND-...`), `round_number` (int, sequential), `thread_id` (String, unique UUID per round for `PostgresSaver`), `mode` (`"manual"` | `"auto"`), `auto_session_id` (String | None, indexed), `auto_round_index` (int | None), `status` (`"running"` | `"waiting_approval"` | `"completed"` | `"stopped"` | `"failed"`), `stage` (`"baseline_eval_1"` | `"baseline_eval_2"` | `"baseline_eval_3"` | `"improver_working"` | `"awaiting_config_approval"` | `"candidate_eval_1"` | `"candidate_eval_2"` | `"candidate_eval_3"` | `"verdict_recorded"` | `"awaiting_recipe_approval"` | `"finished"` | `"stopped"`), `stage_detail` (Text), `recipe_version` (int), `base_version` (int), `candidate_version` (int | None), `proposed_recipe_version` (int | None), `settings_snapshot_json` (Text — frozen at round start), `improver_reason` (Text | None), `held_out_before_json` (Text | None), `held_out_after_json` (Text | None), `eval_after_json` (Text | None), `verdict` (`"kept"` | `"rolled_back"` | `"no_proposal"` | `"stopped"` | None), `verdict_reason` (Text | None), `improver_cost_usd` (Float), `eval_cost_usd` (Float), `judge_cost_usd` (Float), `total_cost_usd` (Float), `started_by` (String), `started_by_name` (String), `stopped_by` (String | None), `started_at` (String), `finished_at` (String | None).
8. **`improvement_proposals`**:
   - `id` (PK autoincrement), `round_id` (String, indexed), `kind` (`"config"` | `"recipe"`), `status` (`"pending"` | `"approved"` | `"rejected"` | `"auto_approved"` | `"auto_rejected"` | `"cancelled"`), `base_version` (int), `target_version` (int | None — populated once saved), `proposed_model` (String | None), `proposed_reasoning_effort` (String | None), `proposed_text` (Text), `reason` (Text), `diff_json` (Text), `decided_by` (String | None), `decided_by_name` (String | None), `decision_reason` (Text | None), `created_at` (String), `decided_at` (String | None).

### 2.3 Rich Optimizer Context Contract (`read_results`)

To ensure the Optimizer has every piece of diagnostic evidence it needs to make generalizable, policy-grounded improvements (without ever seeing held-out claims):
- **Active Configuration**: `version`, `parent_version`, `model`, `reasoning_effort`, `instructions`, `reason`.
- **Aggregated Scores (Evaluation & Held-Out)**: `accuracy`, `decision_accuracy`, `grade`, `cost_of_mistakes`, `straight_through_rate`, `cost_per_claim`, `seconds_per_claim`, `avg_tokens_per_claim`, `avg_model_calls`, `runs_counted` (counted strictly from whole-set round evaluations). **Held-out set exposes aggregated scores ONLY.**
- **Evaluation-Set Diagnostic Breakdown** (from current version's latest whole-set `eval` run):
  - `failure_pattern_summary`: counts by `mistake_type` (`wrongful_payment`, `wrongful_decline`, `wrong_payout`, `needless_referral`), undecided claims count, `same_grounds_false_count`, `same_section_false_count`, and letter distribution (`A`/`B`/`C`/`F`/ungraded).
  - `wrong`: every evaluation claim where `is_right == False`, showing `claim_id`, `claim_type`, `difficulty`, `summary`, `agent` (`decision`, `payout`, `policy_section`, `rationale`, `model_calls`, `cost_usd`, `work_duration_seconds`), `handler` (`decision`, `payout`, `reference`, `reason`), `evaluation` (`decision_match`, `mistake_type`, `mistake_cost`), and `judge` (`grade`, `letter`, `same_grounds`, `same_section`).
  - `explained_least_well`: the 5 right claims (`is_right == True`) with the lowest `judge_grade`, in the exact same structure.
- **Earlier Rounds & Feedback**: full history of past rounds (`round_number`, `mode`, `recipe_version`, `base_version`, `candidate_version`, `model`, `reasoning_effort`, `reason`, `diff_summary`, `held_out_before`, `held_out_after`, `verdict`, `verdict_reason`, `rejection_feedback`, `total_cost_usd`).
- **Governance & Budget**: `objectives`, `noise`, `tolerance`, `rule`, `spending_limit_usd`, `spent_so_far_usd`, `budget_remaining_usd`, `allowed_models` (with numeric input/output prices and `estimated_3_run_cost_usd` per model).

---

## 3. Implementation Phases

### Phase 1: Handler Authentication (Supabase Auth), Role Permissions & Offline E2E Auth Stand-In

#### What This Phase Builds
Replaces the unauthenticated topbar handler switcher with real Supabase Auth email/password sign-in (no sign-up), enforces JWT signature verification via JWKS and role permissions on every backend handler action, updates `data/handlers.json` so Marcus Oyelaran and Priya Raman cannot approve over-limit payouts or perform admin/improver actions, and adds an offline Auth stand-in for Playwright E2E tests.

#### Files Affected
- Modify: `pyproject.toml` (promote `pyjwt[crypto]` into main `project.dependencies` via `uv add "pyjwt[crypto]"`)
- Modify: `package.json` (add `@supabase/supabase-js`)
- Modify: `data/handlers.json` (set `can_approve_over_limit: false` for Marcus Oyelaran `HND-02` and Priya Raman `HND-03`)
- Modify: `backend/config.py` (read `VITE_SUPABASE_URL` once into `BackendConfig.supabase_url`)
- Create: `backend/auth.py` (PyJWT `PyJWKClient` verifying tokens against `{supabase_url}/auth/v1/.well-known/jwks.json` with audience `authenticated`, resolving email -> `HandlerRecord`; FastAPI `Annotated` dependencies `CurrentHandler` and `SeniorHandler` returning `401` when unauthenticated and `403` when `not handler.can_approve_over_limit`; clean test override hook)
- Modify: `backend/schemas.py` & `backend/db.py` (remove `handler_id` from `SignOffRequest` and `InboxRespondRequest` since handler identity comes strictly from the verified JWT; add `GET /api/auth/me` returning the signed-in `HandlerDetail`; enforce `can_approve_over_limit` when signing off/approving a payout over `approval_limit`)
- Modify: `backend/main.py` (add `GET /api/auth/me`, guard `sign_off_claim`, `respond_to_inbox_item`, `start_dispatch`, `start_evaluation`, `run_claim_agent`, `run_selected_claims`, `run_all_claims`, `stop_all_claims`, `reset_single_claim`, `reset_selected_claims`, `reset_claims` with `CurrentHandler`, and enforce over-limit permission check on sign-off / inbox approval)
- Create: `dashboard/src/supabase.ts` (thin `@supabase/supabase-js` client reading `VITE_SUPABASE_URL` & `VITE_SUPABASE_PUBLISHABLE_KEY`, exposing `signInWithPassword`, `signOut`, `getSession`, `onAuthStateChange`)
- Create: `dashboard/src/components/LoginView.tsx` (clean enterprise sign-in screen in Nordic Obsidian & Precision Daylight with email, password, inline error state, no sign-up link)
- Modify: `dashboard/vite.config.ts` (set `envDir: ".."` only for `command === "serve"` / dev mode so Vitest and offline checks never read root `.env`)
- Modify: `dashboard/src/api.ts`, `dashboard/src/useDashboardData.ts`, `dashboard/src/App.tsx`, `dashboard/src/components/Topbar.tsx`, `dashboard/src/components/ClaimDetail.tsx`, `dashboard/src/components/HandlerInbox.tsx` (attach `Authorization: Bearer <token>` on requests; gate entire dashboard on signed-in session; replace handler `<select>` with signed-in handler badge + role + Sign Out button; show clear disabled explanation when a non-senior handler views a held over-limit payout)
- Create: `e2e/stub_auth_service.py` (offline FastAPI auth stand-in generating an ephemeral RSA keypair, serving `/auth/v1/token?grant_type=password`, `/auth/v1/.well-known/jwks.json`, `/auth/v1/user`, `/auth/v1/logout`, and CORS headers)
- Modify: `playwright.config.ts`, `e2e/health.spec.ts`, `e2e/swarm.spec.ts` (boot stub Auth server on port `8004`, inject `VITE_SUPABASE_URL=http://127.0.0.1:8004`, sign in via the login form)
- Create/Modify: `backend/tests/test_auth.py`, `backend/tests/test_api.py`, `dashboard/src/App.test.tsx`

#### Why This Approach
Building sign-in first (as specified in `docs/IMPROVE.md`) ensures every subsequent feature — manual configuration rollbacks, settings updates, improvement round approvals, and Auto Mode launches — is authored with real identity and authorization from day one. Using `PyJWKClient` against Supabase's public JWKS endpoint requires zero shared secrets, while `e2e/stub_auth_service.py` mirrors the exact JWKS + password grant protocol offline so `npm run check` never touches the network or `.env`.

#### Success Criteria
- [x] `data/handlers.json` sets `can_approve_over_limit: false` for Marcus Oyelaran (`HND-02`) and Priya Raman (`HND-03`), while Dana Whitfield (`HND-01`) remains `true`.
- [x] Unit/API tests in `backend/tests/test_auth.py` verify:
  - Missing, malformed, expired, or wrong-audience JWTs return `401` on every protected handler action (`sign-off`, `inbox respond`, `dispatches/start`, `evaluations/start`, `claims/*/run`, `claims/reset`, `claims/stop-all`).
  - Valid JWT resolves to the matching `HandlerRecord` via email and records that handler on `payments` and `claim_notes` without any client-supplied `handler_id`.
  - Marcus Oyelaran (`can_approve_over_limit=false`) receives `403` when attempting to sign off or approve a payout over the approval limit, while Dana Whitfield succeeds (`200`).
  - Agent service internal routes (`/api/claims/*/decision`, `/api/claims/*/pay`, `/api/runs/*`) remain accessible to the agent service.
- [x] Dashboard Vitest tests verify `LoginView` renders when signed out, signs in with email/password, displays signed-in handler name + Sign Out button in Topbar, and explains why Marcus cannot approve an over-limit payout.
- [x] Playwright E2E tests sign in through `LoginView` against `e2e/stub_auth_service.py` and pass completely.
- [x] `npm run check` passes with `.env` moved out of the way (`ruff`, `pyright`, `pytest >= 80%`, `prettier`, `eslint`, `tsc`, `vitest >= 80%`, `playwright`).

---

### Phase 2: Versioned Agent Configuration, Manual Rollback, Diff Engine & Settings Page

#### What This Phase Builds
Introduces first-class versioned Claim Agent configurations (`instructions`, `model`, `reasoning_effort`) and recipes in the database, a `difflib`-powered structured diff engine, manual **Roll back to vN** with audit logging, a live database-backed **Settings** store (with dynamic approval limit and read-only Allowed Models from the notebook), dynamic config loading in the Claim Agent & Dispatcher, and two new enterprise dashboard pages: **Configuration** (replacing `Agent Instructions`) and **Settings**, plus reusable `<DiffView />` and `<ConfirmDialog />` components.

#### Files Affected
- Create: `data/allowed_models.json` (exact 4 notebook models + numeric input/output prices per 1M tokens)
- Create: `data/improvement_settings.json` (exact lab defaults + `improver_eval_concurrency: 25` + `default_auto_rounds: 3`)
- Create: `data/initial_instructions.md` (Version 1 Claim Agent instructions)
- Create: `data/initial_recipe.md` (Version 1 Improver recipe from `labs/week2day5.ipynb`)
- Modify: `backend/config.py`, `backend/models.py`, `backend/seed.py`, `backend/db.py`, `backend/schemas.py` (add `ConfigVersionRecord`, `ConfigRollbackRecord`, `RecipeVersionRecord`, `PlatformSettingsRecord`; add `config_version` to `AgentRunRecord`; seed v1 config with `openai/gpt-6-luna` at `low`, v1 recipe, and initial `platform_settings` reading approval limit from `data/company.json`; update `get_approval_limit` to read from `platform_settings`)
- Create: `backend/config_versions.py` (version queries, `compute_text_diff` using Python's `difflib.unified_diff` + structured line-numbered hunks & `+added/-removed` counts, `compare_config_versions(v_from, v_to)`, `rollback_to_version(target_version, reason, handler)` updating `is_current` + inserting `ConfigRollbackRecord`, agent-safe score-free config payload builder)
- Create: `backend/settings_store.py` (read/update `platform_settings` with `SeniorHandler` enforcement, `get_allowed_models()` honoring `MODEL_NAME` free-model override, validation of numeric ranges)
- Modify: `backend/runs.py` & `backend/evaluations.py` (store `config_version` on every dispatch & evaluation `AgentRunRecord` and return it in `AgentRunSummary` / `AgentRunDetail`)
- Modify: `backend/main.py` (add routes with `operation_id`, one-line docstrings, `Annotated` deps, no optional inputs:
  - `GET /api/config-versions` (`list_config_versions`)
  - `GET /api/config-versions/{version}` (`get_config_version`)
  - `GET /api/config-versions/diff/{from_version}/{to_version}` (`diff_config_versions`)
  - `POST /api/config-versions/{version}/rollback` (`rollback_config_version`, `SeniorHandler`)
  - `GET /api/agent/config/active` (`get_active_agent_config`, score-free for Claim Agent)
  - `GET /api/agent/config/{version}` (`get_agent_config_version`, score-free for Claim Agent)
  - `GET /api/settings` (`get_platform_settings`)
  - `PUT /api/settings` (`update_platform_settings`, `SeniorHandler`)
  - `GET /api/allowed-models` (`list_allowed_models`))
- Modify: `agent/config.py`, `agent/main.py`, `agent/graph.py`, `agent/dispatcher.py`, `agent/runner.py`, `agent/service.py` (fetch active or specified `config_version` via score-free `/api/agent/config/*`; construct `ChatOpenAI` from version's `model` and `reasoning_effort` [recording `"default"` when unset instead of `"none"`, matching `docs/IMPROVE.md`]; pass version's `instructions` into `build_claim_graph`; record `config_version` on every dispatch and evaluation run)
- Create: `dashboard/src/components/DiffView.tsx` (reusable enterprise diff component: Unified & Side-by-Side toggle, line numbers in `Geist Mono`, green `+` / red `-` tinted rows, metadata delta bar for model & reasoning effort, zero-diff empty state)
- Create: `dashboard/src/components/ConfirmDialog.tsx` (accessible modal dialog replacing any browser alerts/confirms, supporting custom body such as a `<DiffView />` preview)
- Create: `dashboard/src/components/ConfigurationView.tsx` (replaces `InstructionsView.tsx`: Active Version header card with model/effort/held-out scores & provenance; Version History table with status pills, diff counts `+X/-Y`, held-out Accuracy/Grade/Cost/Time, **Compare** & **Roll back** buttons; Rollback Audit Trail; interactive **Version Diff Viewer** comparing any version to its parent or any `vA -> vB`; read-only Policy Wording & Claims Manual reference tabs)
- Create: `dashboard/src/components/SettingsView.tsx` (editable Approval Limit, Business Objectives, Noise & Tolerance table, Spending Limit, Eval Concurrency, Default Auto Rounds with `updated_by`/`updated_at` audit footer and `<ConfirmDialog />` on save; read-only notice for non-senior handlers; read-only Allowed Models table from `data/allowed_models.json`; persisted `Light`/`Dark`/`System` appearance selector)
- Modify: `dashboard/src/styles.css`, `dashboard/src/App.tsx`, `dashboard/src/components/Topbar.tsx`, `dashboard/src/components/ScoreboardView.tsx`, `dashboard/src/components/DispatchPanel.tsx`, `dashboard/src/api.ts`, `dashboard/src/types.ts`, `dashboard/src/useDashboardData.ts` (replace `Agent Instructions` tab with `Configuration`, add `Settings` tab, show active config version badge in Topbar & run tables, wire `Light`/`Dark`/`System` theme via `data-theme` + `prefers-color-scheme`)
- Create/Modify: `backend/tests/test_config_versions.py`, `backend/tests/test_settings.py`, `agent/tests/test_agent.py`, `dashboard/src/components/ConfigurationView.test.tsx`, `dashboard/src/components/SettingsView.test.tsx`

#### Why This Approach
Making configuration versions and rollback first-class before building the improver guarantees that the Claim Agent, Dispatcher, Scoreboard, and UI all speak the exact same versioned contract. Separating `/api/agent/config/{version}` (which returns only `version`, `instructions`, `model`, `reasoning_effort` — zero scores) preserves the strict information boundary between the Claim Agent and evaluation metrics. Implementing manual rollback as an audited pointer move (`is_current` + `config_rollbacks` + `parent_version` lineage) preserves existing held-out baselines on older versions, prevents wasteful re-evaluation, and lets any two versions be diffed cleanly.

#### Success Criteria
- [x] Seeding (`npm run seed`) creates Config Version 1 (`openai/gpt-6-luna`, `low`, instructions from `data/initial_instructions.md`), Recipe Version 1 (from `data/initial_recipe.md`), and `platform_settings` (approval limit `$1,000`, lab objectives/noise/tolerance, `$0.50` round limit, `N=25`, `default_auto_rounds=3`).
- [x] Unit/API tests verify:
  - `GET /api/agent/config/active` and `GET /api/agent/config/1` return `version`, `instructions`, `model`, `reasoning_effort` and **zero** score or handler-decision fields.
  - `GET /api/config-versions/diff/{from}/{to}` returns accurate `difflib` hunks, line numbers, `+added/-removed` counts, and model/effort change indicators.
  - `POST /api/config-versions/1/rollback` moves active version back to `v1`, logs an entry in `config_rollbacks` with handler name & timestamp, and refuses Marcus Oyelaran with `403`.
  - Updating `payout_approval_limit` via `PUT /api/settings` (as Dana Whitfield) immediately applies to the next `POST /api/claims/{id}/decision` call; Marcus Oyelaran receives `403`.
  - Setting `MODEL_NAME` restricts `GET /api/allowed-models` to that single model at `default` reasoning effort and `$0.00` price.
  - Dispatches and Scoreboard evaluations record `config_version` and execute with the active version's `instructions`, `model`, and `reasoning_effort` (recording `"default"` when effort is unset).
- [x] Dashboard component tests verify `ConfigurationView` renders version table, interactive Unified/Side-by-Side `<DiffView />`, and `<ConfirmDialog />` for rollback; `SettingsView` saves settings with confirmation, displays Allowed Models read-only, shows disabled state for Marcus, and switches `Light`/`Dark`/`System` appearance.
- [x] `playwright-cli` inspection confirms Configuration & Settings pages render cleanly in light and dark mode with zero console errors.
- [x] `npm run check` passes completely offline.

---

### Phase 3: Reference-Guided Explanation Judge (`liquid/d1.3-ultra`) & Scoreboard Upgrade

#### What This Phase Builds
Adds the reference-guided explanation judge (`backend/judge.py`) using OpenRouter's Decisions Alpha endpoint and the notebook's `liquid/d1.3-ultra` model, integrates parallel grading into evaluation finalization (`score_evaluation`) within the 20-second budget, surfaces `Avg Grade`, `Judge Cost`, and per-claim `Grade` / `Same Grounds` / `Same Section` on the Scoreboard, and adds an offline Judge stand-in for E2E tests.

#### Files Affected
- Modify: `backend/config.py` (read `OPENROUTER_DECISIONS_URL` [default `https://openrouter.ai`] and `JUDGE_MODEL` [default `liquid/d1.3-ultra`] once into `BackendConfig`; detect `MODEL_NAME` free-model override)
- Create: `backend/judge.py` (single module wrapping `openrouter.OpenRouter(api_key=..., timeout_ms=10_000, retry_config=...)` calling `alpha.decisions.create(model=..., state=..., questions=..., server_url=...)` with exact lab `RUBRIC` [`F`, `C`, `B`, `A`] and `JUDGE_QUESTIONS` [`grade`, `same_grounds`, `same_section`]; computes `letter = GRADES[int(max(probabilities, key=probabilities.get))]`; `grade_evaluation_claims(...)` running parallel `ThreadPoolExecutor(max_workers=10)` where undecided claims get `F`/`0.0` without calling judge, exceptions/timeouts return ungraded `None`, and `MODEL_NAME` override returns ungraded without calling OpenRouter)
- Modify: `backend/models.py`, `backend/schemas.py`, `backend/runs.py`, `backend/evaluations.py` (add `avg_grade`, `graded_count`, `judge_cost_usd` to `AgentRunRecord`/`AgentRunSummary`/`AgentRunDetail`; add `policy_section`, `handler_reference`, `judge_grade`, `judge_letter`, `judge_same_grounds`, `judge_same_section`, `judge_cost_usd` to `AgentRunClaimRecord`/`RunClaimDetail`; invoke `grade_evaluation_claims` inside `score_evaluation`, recording `judge_cost_usd` separately from claim agent `total_cost_usd` and excluding ungraded claims from `avg_grade`)
- Modify: `dashboard/src/types.ts`, `dashboard/src/components/ScoreboardView.tsx`, `dashboard/src/components/ScoreboardView.test.tsx` (add `Version`, `Avg Grade`, and `Judge Cost` columns to Scoreboard table; add `Grade` [letter badge + score], `Same Grounds` [`Yes`/`No`], and `Same Section` [`Yes`/`No`] columns to Evaluation Claim Breakdown; handle `Not graded` cleanly)
- Create: `e2e/stub_judge_service.py` (offline stand-in responding to `POST /api/alpha/decisions` with deterministic probability distributions and cost)
- Modify: `playwright.config.ts` (boot stub Judge server on port `8005` and set `OPENROUTER_DECISIONS_URL=http://127.0.0.1:8005` for backend)
- Create: `backend/tests/test_judge.py` (unit tests with stubbed OpenRouter responses & HTTP mock)

#### Why This Approach
Keeping the judge strictly inside `backend/judge.py` guarantees that handler reasons and references for the held-out set never leave the backend process. Passing `server_url` explicitly on every call (as required by the alpha SDK) allows unit and E2E tests to point at `e2e/stub_judge_service.py` without monkeypatching SDK internals. Running up to 10 concurrent judge calls with a 10-second timeout and retries disabled ensures grading 25 claims finishes well inside the 20-second target and the agent's 30-second finish timeout.

#### Success Criteria
- [x] Unit tests in `backend/tests/test_judge.py` verify:
  - `letter` is always chosen by highest probability (`argmax(probabilities)`), verified with a test case where `score=1.4` (rounds to `C`) yet `B` has the highest probability (`0.45`) -> letter is `"B"`.
  - A claim the agent did not decide (`decision=None`) gets `grade=0.0`, `letter="F"`, `same_grounds=0.0`, `same_section=0.0` without calling the judge endpoint.
  - A claim whose judge call times out or fails is marked ungraded (`judge_grade=None`, `judge_letter=None`) and excluded from `run.avg_grade`; when all claims are ungraded, `run.avg_grade is None`.
  - `judge_cost_usd` is recorded separately from claim agent `total_cost_usd` on `AgentRunRecord`.
  - When `MODEL_NAME` is set in env, the judge is not called and claims show as not graded.
  - `server_url` is read from `OPENROUTER_DECISIONS_URL` and passed on every Decisions call.
- [x] Scoreboard UI tests verify `Version`, `Avg Grade`, `Judge Cost`, and per-claim `Grade` (`A/B/C/F` or `Not graded`), `Same Grounds` (`Yes`/`No`), and `Same Section` (`Yes`/`No`) render with right-aligned tabular numbers.
- [x] `npm run check` passes completely offline.

---

### Phase 4: Improver Backend State, Keep/Rollback Rule, Spending Limits & Rich Optimizer Context

#### What This Phase Builds
Implements the complete backend persistence, deterministic governance rules, spending guardrails, and rich Optimizer diagnostic API for improvement rounds (both interactive HITL and multi-round Auto Mode), while strictly preserving the isolation of `agent/tools.py` from scores and answer keys.

#### Files Affected
- Modify: `backend/models.py` & `backend/schemas.py` (add `AutoImprovementSessionRecord`, `ImprovementRoundRecord`, `ImprovementProposalRecord`, plus `improvement_round_id` & `is_round_eval` on `AgentRunRecord`; define typed Pydantic schemas for rounds, proposals, auto sessions, diff payloads, version score aggregates, and the rich Optimizer context bundle)
- Create: `backend/improvement.py` (core backend domain logic):
  - `get_version_scores(session, version)`: averages **only** whole-set (`tiny_only=False`), completed evaluations tagged `is_round_eval=True` for that `config_version`, separated into `eval` and `held_out` (with `runs_counted`).
  - `compare_scores(new, old, settings)` & `keep_or_roll_back(new, old, settings)`: exact lab rule — `accuracy` and `grade` compared as differences (`+ noise` / `- tolerance`), `cost_per_claim` and `seconds_per_claim` compared as fractions of `old` (`*(1 - noise)` / `*(1 + tolerance)`), meets objectives (`accuracy >= floor` and `grade >= floor`), at least one measure improves beyond noise, none worsens beyond tolerance, and any candidate with `grade is None` is always rolled back.
  - `estimate_eval_cost(session, model_name, claim_count)`: uses highest `avg_cost_per_claim_usd` observed for `model_name`, or for an unseen model scales current model's max cost per claim by `max(new_in/cur_in, new_out/cur_out)` using numeric prices from `data/allowed_models.json`.
  - `check_round_budget(session, round_id, additional_estimate)` & live mid-evaluation spend check (`is_round_budget_exceeded(session, round_id)`): refuses evaluations predicted to exceed remaining limit; tracks `improver_cost_usd + eval_cost_usd + judge_cost_usd` against frozen `settings_snapshot.round_spending_limit_usd`.
  - `build_optimizer_context(session, round_id)`: constructs the comprehensive Optimizer report (current version, both sets' aggregated scores with **zero** held-out claim details, latest eval-set failure pattern summary + all wrong claims + 5 weakest-explained right claims with agent vs. handler vs. judge + telemetry, earlier rounds + handler rejection reasons, objectives/noise/tolerance/rule, remaining budget, allowed models with estimated 3-run cost each).
  - Round & Auto-Session lifecycle helpers: start round (enforces single open round at a time, snapshots settings), start auto session (`target_rounds` 1..10, `allow_auto_recipe`), record stage updates, record/approve/reject proposals (saving new `ConfigVersionRecord` or `RecipeVersionRecord` only after approval), record verdict (auto-activating kept version or rolling back), stop round/session (refusing any further writes from a stopped round; preserving verdict if stopped after verdict, keeping old version if stopped before verdict).
- Modify: `backend/agent_client.py` (add proxy calls to Agent Service: `start_improvement_round`, `start_auto_improvement`, `approve_improvement_proposal`, `reject_improvement_proposal`, `stop_improvement_round`)
- Modify: `backend/main.py` (add authenticated handler routes + internal agent-service recording routes, all obeying `operation_id`, one-line docstring, `Annotated` deps, no optional inputs):
  - Handler routes (`CurrentHandler` for reads, `SeniorHandler` for mutations):
    - `GET /api/improvement/rounds` (`list_improvement_rounds`)
    - `GET /api/improvement/rounds/{round_id}` (`get_improvement_round`)
    - `GET /api/improvement/auto-sessions/active` (`get_active_auto_session`)
    - `GET /api/improvement/recipes` (`list_recipe_versions`)
    - `GET /api/improvement/recipes/diff/{from_version}/{to_version}` (`diff_recipe_versions`)
    - `POST /api/improvement/rounds/start` (`start_improvement_round`, `SeniorHandler`)
    - `POST /api/improvement/auto/start` (`start_auto_improvement`, `SeniorHandler`)
    - `POST /api/improvement/rounds/{round_id}/approve` (`approve_improvement_proposal`, `SeniorHandler` -> proxies to Agent Service; records nothing if service refuses)
    - `POST /api/improvement/rounds/{round_id}/reject` (`reject_improvement_proposal`, `SeniorHandler` -> proxies reason to Agent Service; records nothing if service refuses)
    - `POST /api/improvement/rounds/{round_id}/stop` (`stop_improvement_round`, `SeniorHandler`)
  - Agent-service internal routes (never exposed in `agent/tools.py`):
    - `GET /api/improver/rounds/{round_id}/context` (`get_improver_context`)
    - `POST /api/improver/rounds/{round_id}/state` (`update_improver_round_state` — stage, pending proposal, improver model cost, verdict, completion; returns `409` if round is already marked `stopped`)
    - `POST /api/improver/rounds/{round_id}/proposals/{proposal_id}/decide` (`record_proposal_decision` — called by Agent Service right before resuming the improver)
    - `POST /api/improver/rounds/{round_id}/evaluate-check` (`check_improver_eval_budget`)
    - `POST /api/improver/rounds/{round_id}/verdict` (`apply_improver_verdict`)
- Create: `backend/tests/test_improvement.py`

#### Why This Approach
Centralizing the keep-or-rollback rule, score aggregation, spending estimator, and Optimizer context assembly in `backend/improvement.py` guarantees deterministic, auditable governance that the LLM improver can never bypass or tamper with. Because the backend snapshots `platform_settings` onto each round at start time, mid-round edits on the Settings page never destabilize an in-flight round. Passing approvals/rejections through the backend to the Agent Service — where the service checks the single-run lock and records the decision before resuming — prevents ghost approvals when a dispatch or evaluation is busy.

#### Success Criteria
- [ ] Unit tests in `backend/tests/test_improvement.py` verify every rule with hand-worked numbers:
  - Candidate kept when meeting objectives, >= 1 metric improves > noise, and 0 metrics worsen > tolerance.
  - Candidate rolled back when missing an objective, when no metric improves > noise, when any metric worsens > tolerance (testing accuracy/grade as differences and cost/time as fractions of old value), or when `grade is None`.
  - `get_version_scores` averages **only** whole-set (`tiny_only=False`), round-initiated (`is_round_eval=True`) evaluations and ignores ad-hoc Scoreboard or tiny runs.
  - `build_optimizer_context` includes failure-pattern summary, wrong claims, 5 weakest-explained right claims, handler reasons/references, judge grades + `same_grounds`/`same_section`, earlier rounds, rejection feedback, and per-model cost estimates — and holds **zero** held-out claim IDs, stories, or handler reasons (verified via recursive JSON assertion).
  - Spending estimate scales unseen models by `max(in_ratio, out_ratio)` and refuses evaluations exceeding remaining budget.
  - Marking a round `stopped` immediately causes subsequent `/api/improver/rounds/{id}/state` writes to fail with `409`, leaves current active version unchanged if stopped before verdict, and preserves it if stopped after verdict.
  - Changing settings after round start does not mutate the open round's frozen `settings_snapshot`.
  - Marcus Oyelaran receives `403` on start round, start auto mode, approve, reject, and stop; unauthenticated callers receive `401`.
- [ ] `npm run check:python` passes with `>= 80%` coverage.

---

### Phase 5: The Improver Agent (`agent/improver.py`), HITL + Auto Mode Orchestration & Improvement Page

#### What This Phase Builds
Implements the 6th part of the agent (`agent/improver.py`) and its isolated backend client (`agent/improver_api.py`), wires unified single-run locking and both **Interactive (HITL)** and **Auto Mode (`X` rounds)** orchestration into `agent/runner.py` and `agent/service.py`, adds Langfuse session + round-tag tracing, and builds the complete **Improvement** dashboard page (`ImprovementView.tsx` + pure-SVG `VersionScoresChart.tsx`).

#### Files Affected
- Create: `agent/improver_api.py` (dedicated HTTP client for improver backend routes; keeps `agent/tools.py` 100% free of score/eval/improver functions so `test_the_agent_cant_read_the_scoreboard` continues to pass)
- Create: `agent/improver.py`:
  - Builds improver LLM on `openai/gpt-6.1-terra` (`reasoning_effort="medium"`, `parallel_tool_calls=False`, `timeout=300`, `max_retries=5`, `extra_body={"usage": {"include": True}}`, or `MODEL_NAME` override when set) with capped model calls per round.
  - Goal-oriented system prompt wrapping the current recipe: describes our Claim Agent's inputs (`instructions`, `policy_wording.md`, `claims_manual.md`, `prechecks`, `claim`, `policy`, `customer.previous_claims`), tools (`calculate_payout`, `qdrant-find`, `ask_handler` [disabled in evals]), structured output (`ClaimDecision`), and explicitly states that changes must be general policy-grounded improvements and never name specific claim IDs.
  - Defines the 4 lab tools with exact names: `read_results`, `propose_change`, `run_evaluation`, `propose_recipe`.
    - `propose_change` validates `(model, reasoning_effort)` against `allowed_models` **before** reaching a human (or auto-approval) — invalid choices return an error message directly to the improver without pausing for a handler!
    - `run_evaluation` triggers the 3 round evaluations (`1 eval + 2 held_out`) through the existing swarm dispatcher (`agent/dispatcher.py`) inside a **fresh `contextvars.Context`** (`contextvars.Context().run(...)`), passing a round budget callback so no new claim starts if the round's spending limit is reached, and tagging every claim trace with both `run_id` and `round_id`.
  - Uses LangChain `create_agent` with `HumanInTheLoopMiddleware(interrupt_on={"propose_change": {"allowed_decisions": ["approve", "reject"]}, "propose_recipe": {"allowed_decisions": ["approve", "reject"]}})` and a dedicated `PostgresSaver` (`durability="sync"`, unique `thread_id` per round) so waiting approvals survive service restarts.
  - Records improver LLM call `usage.cost` to the round in the backend and puts all stretches of one round into a single Langfuse session (`round-{round_id}`).
- Modify: `agent/runner.py` & `agent/service.py`:
  - Extend the single-run lock so only one of `{dispatch, evaluation, improver stretch}` runs at a time; refusals (`409`) explicitly name what is currently running (e.g., `"A dispatch run (DSP-...) is already running."`).
  - While an interactive round is **waiting for handler approval**, the run lock is released so operational dispatches and Scoreboard evaluations can run freely; approving or rejecting re-acquires the lock (refusing with `409` if a dispatch/evaluation is running, recording nothing).
  - Baseline step: when a round starts, if the current active version lacks `1 eval` + `2 held_out` whole-set round evaluations, the service runs the missing baseline evaluations first (showing `1, 2 or 3 of 3` live) before invoking the improver.
  - **Auto Mode Orchestrator** (`start_auto_improvement(target_rounds, allow_auto_recipe, handler)`): creates an `auto_improvement_sessions` record and executes up to `X` sequential rounds (`1..X`), inside each round automatically approving valid `propose_change` (and `propose_recipe` when `allow_auto_recipe=True`) interrupts with full diff logging and `"Auto (started by <handler>)"` attribution, applying the exact deterministic held-out `keep_or_roll_back` rule after every round, and stopping cleanly if the user clicks **Stop**, budget runs out, or the improver proposes nothing.
  - On service startup: mark any stale `"running"` rounds/auto-sessions as `"stopped"`, while leaving `"waiting_approval"` rounds intact so handlers can still approve/reject them after a restart!
  - Add Agent Service routes: `POST /improvement/rounds/start`, `POST /improvement/auto/start`, `POST /improvement/rounds/{round_id}/approve`, `POST /improvement/rounds/{round_id}/reject`, `POST /improvement/rounds/{round_id}/stop`.
- Modify: `e2e/stub_agent_service.py` (support stubbed improvement round + approval/rejection + auto-mode responses for offline E2E)
- Create: `dashboard/src/components/VersionScoresChart.tsx` (pure SVG dual-series chart of held-out Accuracy [%] and Judge Grade [0–3] across versions tried, with Jade Emerald & Sky Cyan series, objective floor dashed reference lines, tabular tooltips/labels, responsive viewBox, zero new libraries)
- Create: `dashboard/src/components/ImprovementView.tsx`:
  - Enterprise page header + **Active Round / Auto-Session Progress Card** showing exact live stage (`Baseline evaluation 1/3..3/3`, `Improver analyzing`, `Waiting for config approval`, `Candidate evaluation 1/3..3/3`, `Verdict`, `Waiting for recipe approval`, `Finished`/`Stopped`), auto-mode counter (`Round 2 of 5`), running spend vs. limit bar, and **Stop Round / Stop Auto Run** button (with `<ConfirmDialog />`).
  - **Start Improvement Card**: mode switcher (`Interactive HITL` vs. `Auto Mode`), Auto Mode `Rounds (1–10)` input + `Auto-approve recipe updates` checkbox + estimated max budget display + `Start` button (disabled with explanation for non-senior handlers like Marcus).
  - **Pending Proposal Review Card** (when awaiting approval): shows proposal type (Config Change vs. Recipe Update), improver's reason, model/reasoning delta pills, inline `<DiffView />`, **Approve** (with `<ConfirmDialog />`) and **Reject with reason** form.
  - **Held-Out Trend Chart** (`<VersionScoresChart />`).
  - **Rounds History Table** (newest first: Round #, Mode badge `Manual`/`Auto`, Recipe vN, Version Tried, Model/Effort, Held-Out Acc before->after, Held-Out Grade before->after, Verdict badge + why, Round Cost, expandable Diff & proposal audit details).
  - **Recipe Versions Section**: version list + shared `<DiffView />` comparing any recipe version against its predecessor.
- Modify: `dashboard/src/App.tsx`, `dashboard/src/components/Topbar.tsx`, `dashboard/src/api.ts`, `dashboard/src/types.ts`, `dashboard/src/useDashboardData.ts` (add `Improvement` tab, live polling while a round or auto session is active)
- Create: `agent/tests/test_improver.py`, `dashboard/src/components/ImprovementView.test.tsx`

#### Why This Approach
Running `run_evaluation` inside a fresh `contextvars.Context` avoids LangGraph checkpointer context bleeding from the improver's thread into the child claim graphs. Implementing Auto Mode directly on top of the exact same `HumanInTheLoopMiddleware` interrupt loop guarantees zero behavioral divergence between Manual and Auto rounds: invalid models still bounce back to the improver, every change still generates a full structured diff and audit record, and every candidate version is still gated by the deterministic held-out rule and spending cap.

#### Success Criteria
- [ ] Unit tests in `agent/tests/test_improver.py` with a stub model & stub judge verify:
  - A config proposal changes nothing until approved; approving creates the new version, runs 1 eval + 2 held-out evals, and keeps or rolls back via backend rule.
  - Rejecting a proposal passes the handler's rejection reason back into the improver's conversation so it can propose again.
  - Proposing a disallowed model/reasoning effort returns an error directly to the improver without pausing for a handler.
  - Approval/rejection is refused with `409` naming the active dispatch when a dispatch is running, recording nothing in the backend.
  - Budget cutoff refuses evaluations estimated to exceed remaining round limit, and stops starting new claims mid-evaluation if spend crosses the limit (marking the evaluation `stopped` and rolling back the candidate version).
  - **Auto Mode** with `X=2` runs 2 sequential rounds automatically, logs `"Auto (started by ...)"` provenance + diffs, applies held-out gating after each round, and stops early when Stop is triggered.
  - A round waiting for approval survives a simulated runner restart (checkpointer resumes from persisted `thread_id`).
  - `test_the_agent_cant_read_the_scoreboard` confirms `agent/tools.py` has zero functions referencing scores, evaluations, or improver endpoints.
- [ ] Dashboard Vitest tests verify `ImprovementView` renders live round stages, Manual vs. Auto Mode (`X` rounds) controls, Pending Proposal `<DiffView />` with Approve/Reject, pure-SVG `<VersionScoresChart />`, Rounds table, and Recipe versions diff.
- [ ] `npm run check` passes completely offline (`ruff`, `pyright`, `pytest >= 80%`, `prettier`, `eslint`, `tsc`, `vitest >= 80%`, `playwright`).

---

### Phase 6: Enterprise UI Polish, Designer Audit, Full Offline E2E, Documentation & Live Runs

#### What This Phase Builds
Brings every dashboard page (existing and new) up to unified enterprise software polish per `docs/BRAND.md`, adds comprehensive offline Playwright E2E coverage for all new workflows, runs the live end-to-end verification sequence against Supabase + OpenRouter + Langfuse, conducts a fresh-subagent senior product designer screenshot audit in both light and dark mode (fixing all findings), and updates all product documentation.

#### Files Affected
- Modify: `dashboard/src/styles.css` and existing view components (`ClaimsQueue.tsx`, `ClaimDetail.tsx`, `HandlerInbox.tsx`, `PayoutsView.tsx`, `ScoreboardView.tsx`, `DispatchPanel.tsx`, `OverviewMetrics.tsx`, `Topbar.tsx`, `ConfigurationView.tsx`, `ImprovementView.tsx`, `SettingsView.tsx`, `LoginView.tsx`) — unify enterprise page headers, spacing (`24px` panel padding / `16px` gaps), active nav indicator, right-aligned tabular numeric columns with units, semantic badges (color + word), consistent button styles, custom `<ConfirmDialog />` before destructive/agent-changing actions, helpful loading/empty/error states, zero layout shift during polling, laptop-viewport (`1280x800` / `1440x900`) ergonomics, and full `Light`/`Dark`/`System` theme contrast.
- Create: `e2e/improve.spec.ts` (offline Playwright E2E covering: sign-in as Dana & Marcus, Marcus role blocks, Configuration version list + Unified/Side-by-Side Diff + manual Rollback with confirmation dialog, Settings update + persistence + theme switch Light/Dark/System, Improvement round approval played out through API + Auto Mode launcher + Recipe diff)
- Modify: `docs/SPEC.md`, `docs/TECH_STACK.md`, `docs/PROCESS.md`, `docs/CODE_STANDARDS.md` (document 6-part agent with `agent/improver.py` & `agent/improver_api.py` and `dashboard/src/supabase.ts`), `docs/STATUS.md`, `data/README.md`

#### Why This Approach
Separating the cross-cutting visual polish, designer screenshot audit, and live verification into the final phase lets us evaluate the entire 7-tab application holistically in both light and dark themes, catch alignment or contrast inconsistencies across old and new pages, and keep live OpenRouter spend tightly budgeted (`< $1`) in a single clean post-seed verification run.

#### Success Criteria
- [ ] Offline verification: `npm run check` passes with `.env` moved out of the way (`npm run check:python`, `npm run check:ts`, `npm run e2e` including `e2e/improve.spec.ts`), zero skipped tests, `>= 80%` coverage in Python and TypeScript.
- [ ] Live verification (after one `npm run seed`, with `npm run dev` running):
  - Signed in as **Dana Whitfield** via `playwright-cli`: run two interactive rounds from the Improvement page (reject the first proposal with a reason, approve the next proposal and remaining proposals), verifying live stage updates, scores before/after, verdict, cost, Configuration page versions + diffs, and manual rollback UI verification (rolling back and restoring cleanly).
  - Verify through Langfuse's API that each round's improver traces appear in one session (`round-{round_id}`) and evaluation claims carry both `run_id` and `round_id` tags.
  - Report how far Version 1's two held-out runs differed on each measure (`accuracy`, `grade`, `cost_per_claim`, `seconds_per_claim`) beside the configured `noise` and `tolerance`.
  - Start a dispatch at `N=25` on the current version. Sign in as **Marcus Oyelaran** and confirm an over-limit payout cannot be signed off, settings cannot be changed, rollback is disabled, and improvement actions are blocked (both in UI and backend `403`). Sign back in as **Dana Whitfield** and sign off & pay the same claim.
  - Report total live API spend (claim agent + judge + improver; target `< $1`).
- [ ] Visual designer audit: capture `playwright-cli` screenshots of every page (`Login`, `Workspace`, `Handler Inbox`, `Payouts Ledger`, `Scoreboard`, `Configuration`, `Improvement`, `Settings`) in both **light** and **dark** mode, have a fresh subagent review them as a senior product designer against `docs/BRAND.md` and `docs/IMPROVE.md` point 8, fix all reported issues, and re-verify `npm run check`.
- [ ] Documentation updated: `docs/SPEC.md`, `docs/TECH_STACK.md`, `docs/PROCESS.md`, `docs/CODE_STANDARDS.md`, `docs/STATUS.md`, and `data/README.md` accurately describe the finished product.
