# UnderCover Swarm Dispatcher, Per-Claim Telemetry & Evaluation Scoreboard Plan

> **SIDENOTE (from `docs/SWARM.md`):** For consistency with the course, please read `labs/week2day4.ipynb` and build the dispatcher in the same style as the lab. Where the lab and this brief differ, follow the brief. Include this sidenote in your plan too.

---

## 1. Gap Analysis: `docs/SWARM.md` vs. Current Implementation

Before deciding what to build, every requirement in `docs/SWARM.md` was audited against the current codebase (`backend/`, `agent/`, `dashboard/`, `e2e/`). Where our existing Week 2 Day 3 implementation is already stronger, we preserve it and integrate the new capabilities cleanly on top.

| Area | Current Implementation | `docs/SWARM.md` Requirement | Planned Decision |
| :--- | :--- | :--- | :--- |
| **Default model & reasoning** | Already uses `openai/gpt-6-luna` with `reasoning_effort="low"` by default (`agent/config.py`), sets `None` when `MODEL_NAME` overrides it, and sends `extra_body={"usage": {"include": True}}`. | Switch default to `openai/gpt-6-luna` (`low`); `MODEL_NAME` override sets `None` (recorded as `"none"`). | **Keep existing config.** Persist resolved `model_name` and `reasoning_effort` (`"none"` when unset) on every claim, model call, and run. |
| **Queue agent & `write_todos`** | Already completely removed in Week 2 Day 3. | Remove queue agent, `queue.md`, `write_todos`, its table, and bare `uv run -m agent`. Keep `uv run -m agent CLM-1001`. | **Keep.** Add positional `claim_id` support in `agent/__main__.py` so `uv run -m agent CLM-1001` works directly alongside existing `--claim`, `--claims`, `--cap`, `--concurrency`, and `--recover-only` flags. |
| **Operational queue & HITL** | 75 claims across 3 tiers (`standard`, `hard`, `even_harder`), search, tier/status filters, multi-select `Run Selected`, `Stop All` (cooperative + socket cancellation), granular `Reset`, full **Handler Inbox** (`Approve & Pay`, `Send Back`, `Decline`, `ask_handler` questions, audit notes), and **Payouts Ledger**. | 25 claims, Dispatch button with `N` (`1..25`, default `3`), single active run (`409`), live run panel with deterministic summary, sign-off for payouts `> $1,000`. | **Keep our superior 75-claim workspace, Handler Inbox, Payouts Ledger, multi-select, and `Stop All`.** Layer on the `N (1..25)` concurrency picker, `Start Dispatch` (resumes `in_progress` + `waiting` oldest-first), single-active-run guard (`409`), and live **Dispatch Run Panel** with deterministic summary + cost/time totals. |
| **Parallel dispatcher & retries** | `ThreadPoolExecutor(max_workers=25)` in `agent/runner.py`. Generic retry loop in `agent/graph.py`; any exception deletes the checkpoint thread and calls `/fail`. | LangGraph `StateGraph` in `agent/dispatcher.py` (`list_claims` -> `Send` fan-out -> `work_claim` with `max_concurrency=N`, `RetryPolicy(retry_on=(ModelRateLimitError, ModelTimeoutError))`, and `error_handler`), calling one single harness function. Non-transient failure retries once in the same dispatch. | **Adopt `agent/dispatcher.py`!** Matches `labs/week2day4.ipynb`, fixes rate-limit/timeout retries so checkpoints are preserved and resumed as the same attempt, provides the single-seam harness function needed for Week 3 AgentCore Runtime, and preserves our `RunCancellationToken` for `Stop All`. |
| **Checkpointer lock contention** | **Bottleneck found:** `agent/checkpointer.py` shares ONE `PostgresSaver(pool)` singleton across all 25 workers, which serializes every read/write behind `PostgresSaver.lock` (`threading.Lock`). Connection pools are already capped at 4. | Give each claim run its own `PostgresSaver(pool)` on the shared `ConnectionPool` (max 4 connections per process, `<= 12` total in Supabase). | **Adopt!** Keep the shared `ConnectionPool(max_size=4)` and one-time `setup()`, and construct a fresh `PostgresSaver(pool)` per claim run (using shared `InMemorySaver` in offline tests). Zero extra DB connections, true parallel checkpoint I/O. |
| **Tracking parameters in DB** | Token/cost/latency metrics are only extracted transiently in `ClaimRunMetrics` and sent to Langfuse — **nothing is persisted in Postgres/SQLite**. | Persist per-call tokens & OpenRouter `usage.cost` and active claim work time (excluding human sign-off wait), scoped by run (`dispatch`/`evaluation`) or `NULL`. | **Adopt & upgrade (Core Priority)!** Persist granular `claim_model_calls` + `claim_work_segments`, **explicit per-claim tracking & aggregated columns directly on `claims`** (total/avg/max call cost & duration, active work time, input/output/reasoning/cached/total tokens, model, effort), **per-run aggregations on `agent_runs` + `agent_run_claims`** (total/avg/min/max cost & time, wall time vs. sum time), and live global queue aggregations (`GET /api/metrics/summary`). |
| **Evaluations & Scoreboard** | Offline CLI harness (`agent/evals.py`) writing Markdown files only; no in-app Scoreboard or isolated DB copies. | In-app **Scoreboard** page running isolated claim copies through the same dispatcher; separate DB tables for held-out claims and answer keys; `eval` and `held_out` sets (Full 25 or Tiny 5); all lab measures; read-only copy inspection with sign-off refused (`409`). | **Adopt & upgrade!** Seed `eval_claim_templates` and `eval_answer_keys` for `eval` (25), `held_out` (25), plus `harder` (25) and `even_harder` (25) — all supporting Full & Tiny 5. Build the **Scoreboard** tab with run launcher, comparison drill-down, miss highlighting, and read-only eval copy inspection. Keep `agent/evals.py` CLI intact. |
| **Langfuse run tagging** | Unified per-claim session IDs (`claim-{claim_id}-{thread_id}`), but no dispatch/evaluation run tag. | Keep per-claim session IDs and tag every trace with the run's ID via `langfuse_tags` in metadata. | **Adopt!** Include `run_id` in `tags` and `metadata["langfuse_tags"]` so an entire dispatch or evaluation can be retrieved together via Langfuse's API and UI. |
| **Crash recovery on startup** | `agent/service.py` auto-resumes all `in_progress` claims immediately on startup. | Mark any `"running"` dispatch/evaluation as `"stopped"` on service startup; next dispatch carries on `in_progress` claims as the same attempts at the user's chosen `N`. | **Hybrid (best of both):** On startup, mark stale `"running"` runs as `"stopped"`, auto-resume claims with a **resolved Handler Inbox response**, and leave crashed mid-flight `in_progress` claims ready for the next Dispatch (which picks up `in_progress` + `waiting` oldest-first and continues them as the same attempts). |

---

## 2. Database Architecture for Tracking Parameters & Evaluations

Following Supabase Postgres best practices (`schema-data-types`, `schema-foreign-key-indexes`, `query-composite-indexes`), while staying 100% compatible with both Supabase Postgres (`undercover` schema) and local SQLite (offline tests):

### 2.1 Per-Claim Persisted Tracking & Aggregations (directly on `claims`)

Every row in `claims` maintains clean, always-up-to-date tracking and per-claim aggregated metrics (updated atomically on every model call / work segment, reset cleanly on claim reset):

- **Run & Model Context:** `last_run_id` (indexed), `model_name`, `reasoning_effort`, `started_at`, `finished_at`
- **Isolation Flags:** `is_eval_copy` (`Boolean`, default `False`, indexed), `eval_run_id` (`String(64) | None`, indexed)
- **Call & Token Totals:** `model_calls_count`, `tool_calls_count`, `input_tokens`, `output_tokens`, `reasoning_tokens`, `cached_tokens`, `total_tokens`
- **Cost (Total & Per-Call Aggregates):** `total_cost_usd`, `avg_call_cost_usd`, `max_call_cost_usd`
- **Active Agent Work Time (Excludes Human Wait) & Per-Call Latency Aggregates:** `work_duration_seconds`, `avg_call_duration_seconds`, `max_call_duration_seconds`

### 2.2 Granular Per-Call & Per-Segment Tables

1. **`claim_model_calls`** — one row per LLM call (`agent` node or `decide` structured-output node):
   - `id` (PK), `claim_id` (indexed), `run_id` (indexed, nullable), `attempt_number`, `node_name` (`"agent"` | `"decide"`), `phase` (`"run"` | `"recover"` | `"resume"`), `model_name`, `reasoning_effort`, `input_tokens`, `output_tokens`, `reasoning_tokens`, `cached_tokens`, `total_tokens`, `cost_usd` (from OpenRouter `usage.cost`), `duration_seconds`, `created_at`.
   - Composite indexes: `(claim_id, created_at)` and `(run_id, claim_id)`.
2. **`claim_work_segments`** — one row per active graph execution burst (stops at `interrupt()`, completion, or error, so human sign-off / inbox wait time is **never** counted):
   - `id` (PK), `claim_id` (indexed), `run_id` (indexed, nullable), `attempt_number`, `phase`, `outcome` (`"completed"` | `"interrupted"` | `"rate_limited"` | `"failed"` | `"cancelled"`), `started_at`, `finished_at`, `duration_seconds`, `model_calls_count`, `tool_calls_count`, `cost_usd`, `total_tokens`.
   - Composite indexes: `(claim_id, started_at)` and `(run_id, claim_id)`.

### 2.3 Run-Level Aggregations & Evaluation Tables

3. **`agent_runs`** — one row per Dispatch or Evaluation run, persisting all aggregated run statistics:
   - Identity & config: `run_id` (PK, e.g., `DSP-...` / `EVL-...`), `kind` (`"dispatch"` | `"evaluation"`), `status` (`"running"` | `"completed"` | `"stopped"` | `"failed"`), `dataset` (`None` | `"eval"` | `"held_out"` | `"harder"` | `"even_harder"`), `tiny_only`, `concurrency` (`N`), `model_name`, `reasoning_effort`, `started_at`, `finished_at`.
   - Deterministic outcome counts: `claim_count`, `completed_count`, `approved_count`, `declined_count`, `referred_count`, `waiting_sign_off_count`, `left_for_handler_count`, `in_progress_count`.
   - Aggregated tracking metrics (totals, averages, min, max, wall-clock vs. sum-of-claims):
     - `total_model_calls`, `total_input_tokens`, `total_output_tokens`, `total_reasoning_tokens`, `total_cached_tokens`, `total_tokens`
     - `total_cost_usd`, `avg_cost_per_claim_usd`, `min_cost_per_claim_usd`, `max_cost_per_claim_usd`
     - `wall_duration_seconds`, `sum_claim_duration_seconds`, `avg_claim_duration_seconds`, `min_claim_duration_seconds`, `max_claim_duration_seconds`
   - Evaluation scoreboard measures (nullable on dispatches): `decision_accuracy`, `accuracy`, `cost_of_mistakes`, `straight_through_rate`, `cohens_kappa`, `precision_approve`, `recall_approve`.
4. **`agent_run_claims`** — per-claim result & tracking snapshot within a specific run (unique composite index on `(run_id, claim_id)`):
   - `id` (PK), `run_id` (indexed), `claim_id` (indexed), `source_claim_id` (nullable, used internally for eval scoring and **never** returned by `get_claim`), `status`, `decision`, `payout`, `reason`, `attempts`, `model_calls_count`, `input_tokens`, `output_tokens`, `reasoning_tokens`, `cached_tokens`, `total_tokens`, `cost_usd`, `work_duration_seconds`, `started_at`, `finished_at`, plus backend-scored eval comparison columns (`handler_decision`, `handler_payout`, `handler_reason`, `decision_match`, `is_right`, `mistake_cost`, `mistake_type`).
5. **`eval_claim_templates`** & **`eval_answer_keys`** — completely separate tables seeded from `data/` and `data/evals/`:
   - `eval_claim_templates`: `(dataset, claim_id)` PK, stores full claim JSON for `eval`, `held_out`, `harder`, `even_harder` (held-out claims never enter operational `claims`).
   - `eval_answer_keys`: `(dataset, claim_id)` PK, stores `decision`, `payout`, `reason`, `tiny`, `difficulty`, `reference`. **No claim endpoint or agent tool ever reads `eval_answer_keys`.**

---

## 3. Implementation Phases

### Phase 1: Per-Claim & Aggregated Tracking Schema, Telemetry Endpoints & Model Instrumentation

#### What This Phase Builds
Adds the full tracking persistence layer (`claim_model_calls`, `claim_work_segments`, `agent_runs`, `agent_run_claims`, plus the per-claim tracking & aggregated columns on `claims`), exposes backend telemetry & aggregate summary endpoints, and instruments `agent/graph.py` and `agent/main.py` to record every model call's tokens & OpenRouter `usage.cost` and every active work segment (excluding human wait time).

#### Files Affected
- Modify: `backend/models.py` (add tracking & isolation columns to `ClaimRecord`; add `ClaimModelCallRecord`, `ClaimWorkSegmentRecord`, `AgentRunRecord`, `AgentRunClaimRecord` with composite & FK indexes)
- Modify: `backend/schemas.py` (add `ClaimTrackingSummary`, `ClaimModelCallDetail`, `RecordModelCallRequest`, `RecordWorkSegmentRequest`, `AggregateMetricsSummary`, `TierMetricsBreakdown`; extend `ClaimSummary` and `ClaimDetail` with `tracking` and `model_calls`)
- Modify: `backend/db.py` & `backend/queries.py` (schema upgrade detection for new columns/tables, atomic recording of model calls & work segments that recompute per-claim total/avg/max fields on `claims`, reset clearing of tracking records, and SQL aggregate query `get_metrics_summary`)
- Modify: `backend/main.py` (add `POST /api/claims/{claim_id}/model-calls`, `POST /api/claims/{claim_id}/work-segments`, `GET /api/claims/{claim_id}/model-calls`, `GET /api/metrics/summary` — each with `operation_id`, one-line docstring, `Annotated` deps, no optional inputs)
- Modify: `agent/tracing.py` (extract single-message usage including `input_tokens`, `output_tokens`, `reasoning_tokens`, `cached_tokens`, `total_tokens`, and OpenRouter `usage.cost`)
- Modify: `agent/graph.py` & `agent/main.py` (record every `agent` and `decide` LLM call via backend API with `run_id`, `attempt_number`, `model_name`, `reasoning_effort`, and call duration; record each active `claim_work_segment` excluding human `interrupt()` wait; pass `run_id` cleanly through `ClaimState` / `ClaimRunOptions`)
- Create/Modify: `backend/tests/test_telemetry.py`, `agent/tests/test_graph_durable.py`

#### Why This Approach
Recording each model call inside the claim graph's model nodes guarantees that even failed or interrupted attempts accurately record their tokens and OpenRouter cost against the claim and active run. Computing per-claim aggregates (`total_cost_usd`, `avg_call_cost_usd`, `max_call_cost_usd`, `work_duration_seconds`, `avg_call_duration_seconds`, `max_call_duration_seconds`, token totals) directly onto `claims` makes queue/detail queries instant (`O(1)` per claim without N+1 joins), while `claim_model_calls` and `claim_work_segments` preserve full per-call auditability and per-run attribution. Recording active work segments around each `graph.invoke(...)` call naturally excludes any wait time spent paused at `interrupt()` for a handler's sign-off or answer.

#### Success Criteria
- [x] `claims` table stores per-claim tracking & aggregated columns (`model_calls_count`, `tool_calls_count`, `input_tokens`, `output_tokens`, `reasoning_tokens`, `cached_tokens`, `total_tokens`, `total_cost_usd`, `avg_call_cost_usd`, `max_call_cost_usd`, `work_duration_seconds`, `avg_call_duration_seconds`, `max_call_duration_seconds`, `model_name`, `reasoning_effort`, `last_run_id`, `started_at`, `finished_at`).
- [x] `POST /api/claims/{claim_id}/model-calls` and `POST /api/claims/{claim_id}/work-segments` persist granular rows and atomically update the claim's aggregated tracking fields.
- [x] `GET /api/metrics/summary` returns operational totals, averages, mins, and maxes across all tracked claims plus per-tier breakdown.
- [x] Unit tests with a stub model verify:
  - Tokens, cached/reasoning tokens, and OpenRouter `usage.cost` are recorded on both `agent` and `decide` calls, including when a run later fails.
  - Active `work_duration_seconds` sums pre-pause + post-resume compute segments and leaves out an artificial sleep between `interrupt()` and `Command(resume=...)`.
  - Default model is `openai/gpt-6-luna` with `reasoning_effort="low"`, and overriding `MODEL_NAME` records `reasoning_effort="none"`.
  - Resetting a claim clears its tracking fields, model calls, and work segments.
- [x] `npm run check:python` passes (`ruff format --check`, `ruff check`, `pyright`, `pytest >= 80%`).

---

### Phase 2: Per-Claim `PostgresSaver`, LangGraph Swarm Dispatcher (`agent/dispatcher.py`) & Resilient Retries

#### What This Phase Builds
Eliminates the `PostgresSaver.lock` bottleneck by creating a fresh `PostgresSaver(pool)` per claim run on the shared 4-connection pool, introduces `agent/dispatcher.py` as a no-LLM LangGraph `StateGraph` built in the style of `labs/week2day4.ipynb` (`list_claims` -> `Send` fan-out -> `work_claim` with `max_concurrency=N`), implements LangGraph `RetryPolicy` + `error_handler` for `ModelRateLimitError` / `ModelTimeoutError`, supports in-dispatch single retry for non-transient errors, adds `run_id` Langfuse tagging (`langfuse_tags`), and supports `uv run -m agent CLM-1001`.

#### Files Affected
- Modify: `agent/checkpointer.py` (keep process-wide `ConnectionPool(max_size=4)` and one-time `setup()`; return a fresh `PostgresSaver(pool)` per claim run via `new_checkpointer()` while keeping shared `InMemorySaver` in offline tests)
- Modify: `agent/graph.py` (let `ModelRateLimitError` and `ModelTimeoutError` propagate cleanly out of model nodes instead of swallowing them in a generic retry loop)
- Modify: `agent/main.py` (add the single clean harness entry point `work_claim_for_run(claim_id, run_id=..., is_eval=..., llm=..., checkpointer=...)`; attach `run_id` to Langfuse `tags` and `invoke_config["metadata"]["langfuse_tags"]`; use `new_checkpointer()` per run)
- Create: `agent/dispatcher.py` (no-LLM LangGraph `StateGraph` with `DispatchState`, `list_claims`, `fan_out` via `Send`, `work_claim` with `RetryPolicy(retry_on=(ModelRateLimitError, ModelTimeoutError), max_attempts=3)` and `error_handler`, `max_concurrency=N`, second-pass retry for non-transient failures that returned to `waiting`, skipping claims currently being resumed by the service)
- Modify: `agent/__main__.py` (accept positional `claim_id` for `uv run -m agent CLM-1001` while keeping existing flags)
- Create: `agent/tests/test_dispatcher.py`

#### Why This Approach
Building `agent/dispatcher.py` as a LangGraph `StateGraph` with `Send` + `max_concurrency=N` matches `labs/week2day4.ipynb` and `docs/SWARM.md` cleanly. Funneling every worker through a single harness function (`work_claim_for_run`) establishes the exact abstraction boundary needed later for Week 3 AgentCore Runtime. Letting `ModelRateLimitError` and `ModelTimeoutError` propagate to LangGraph's `RetryPolicy` ensures a rate-limited claim resumes from its last saved Postgres checkpoint as the **same attempt** without losing prior tool/LLM work or duplicating decisions/payments; if retries still exhaust, `error_handler` leaves the claim `in_progress` without aborting the swarm.

#### Success Criteria
- [x] `agent/checkpointer.py` creates distinct `PostgresSaver` instances sharing one `ConnectionPool(max_size=4)` (verified in unit tests).
- [x] Unit tests in `agent/tests/test_dispatcher.py` on a stub model verify:
  - Peak concurrent claims running at once never exceeds `N` (tested for `N=1`, `N=3`, and `N=5` with overlapping timestamps).
  - A claim hitting `ModelRateLimitError` or `ModelTimeoutError` retries via `RetryPolicy` and carries on from its saved checkpoint as the **same attempt** with exactly one decision.
  - When rate-limit/timeout retries are exhausted, `error_handler` leaves the claim `in_progress` and the rest of the dispatch completes normally.
  - A claim raising a non-transient error calls `/fail`, goes back to `waiting`, and is tried **once more in the same dispatch**; a second failure leaves it in `left_for_handler`.
  - A claim currently being resumed by the service after handler sign-off is skipped by a dispatch.
  - Every claim invocation includes `run_id` in Langfuse `tags` and `metadata["langfuse_tags"]` while keeping its per-claim `session_id`.
- [x] `uv run -m agent CLM-1001` parses cleanly in CLI tests alongside `--claim` and `--concurrency`.
- [x] `npm run check:python` passes cleanly with `>= 80%` coverage.

---

### Phase 3: Agent Service Run Orchestration, Backend Dispatch Runs & Deterministic Summary

#### What This Phase Builds
Connects the new LangGraph dispatcher to the Backend REST API and standalone Agent Service with strict single-run mutual exclusion (`409 Conflict`), clean crash-recovery semantics on restart (marking stale `"running"` runs as `"stopped"` while auto-resuming offline-answered Inbox claims), persisted run-level aggregates (`agent_runs` + `agent_run_claims`), and deterministic dispatch summaries built purely from DB records (no LLM).

#### Files Affected
- Modify: `backend/schemas.py` (add `StartDispatchRequest`, `DispatchRunSummary`, `RunClaimDetail`, `AgentRunSummary`, `AgentRunDetail`, `FinishRunRequest`, `RegisterRunRequest`, `RegisterRunClaimsRequest`)
- Modify: `backend/db.py` & `backend/queries.py` (create/list/get/finish/stop runs in `agent_runs` and `agent_run_claims`; select dispatchable operational claims = `in_progress` + `waiting` ordered oldest `submitted_on` / `queue_order` first; aggregate total/avg/min/max cost, tokens, and wall/sum/avg/min/max duration from `claim_model_calls` & `claim_work_segments` scoped by `run_id`; build deterministic dispatch summary from DB records)
- Modify: `backend/agent_client.py` (add `start_dispatch(concurrency)`, `start_evaluation(dataset, tiny_only, concurrency)` returning typed status including `409` active-run conflict and `503` service-offline detection)
- Modify: `backend/main.py` (add `POST /api/dispatches/start`, `POST /api/runs`, `GET /api/runs`, `GET /api/runs/{run_id}`, `POST /api/runs/{run_id}/claims`, `POST /api/runs/{run_id}/finish`, `POST /api/runs/stop-running`; keep existing `run-selected`, `run-all`, `stop-all`, `reset`, and `inbox` routes working cleanly)
- Modify: `agent/runner.py` & `agent/service.py` (add `POST /dispatch` and `POST /evaluate` returning `202`/`200` immediately or `409 Conflict` if a dispatch/eval is already active; create the run via backend and execute `agent/dispatcher.py` in a background thread; track active `run_id` and `resuming_claims` set; on startup lifespan, call `POST /api/runs/stop-running` and auto-resume only claims with resolved Inbox items; support `Stop All` cancelling active dispatch cleanly and marking it `"stopped"`)
- Modify: `backend/tests/test_api.py`, `agent/tests/test_service_and_runner.py`

#### Why This Approach
Keeping the Agent Service as the single owner of active run mutual exclusion (`409`) and background execution matches `docs/SWARM.md` ("The backend asks it through `backend/agent_client.py`, passing N and the set in the call, and writes nothing the service needs before it"). When the Agent Service starts after a crash (`kill -9`), marking stale `"running"` runs as `"stopped"` ensures accurate UI state, while leaving mid-flight `in_progress` claims untouched lets the next Dispatch (`N=25`) seamlessly carry them on as the same attempts. Computing the dispatch summary and cost/time aggregates directly from Postgres/SQLite guarantees zero extra LLM spend and 100% factual accuracy.

#### Success Criteria
- [x] `POST /api/dispatches/start` with `{"concurrency": 3}` reaches the Agent Service with `concurrency=3`; returns `409` if a dispatch or evaluation is already running, and `503` with a clear message if the Agent Service is offline.
- [x] Starting a dispatch creates a row in `agent_runs` (`kind="dispatch"`, `status="running"`, `concurrency=N`, `model_name`, `reasoning_effort`) and records each worked claim in `agent_run_claims`.
- [x] When the dispatch finishes, `GET /api/runs/{run_id}` returns deterministic counts (`approved`, `declined`, `referred`), list of payouts waiting for sign-off, claims left for handler or still in progress, and aggregated cost/tokens/time (total, avg, min, max, wall-clock, sum-of-claims).
- [x] Restarting the Agent Service marks any `"running"` run as `"stopped"` and resumes only claims with resolved Handler Inbox responses (leaving mid-flight `in_progress` claims ready for the next dispatch).
- [x] `POST /api/claims/stop-all` cleanly stops an active dispatch and marks it `"stopped"`.
- [x] `npm run check:python` passes with `>= 80%` coverage.

---

### Phase 4: Isolated Evaluation Datasets, Answer-Key Protection & Scoring Engine

#### What This Phase Builds
Seeds UnderCover's labelled datasets (`eval`, `held_out`, `harder`, `even_harder`) into isolated `eval_claim_templates` and `eval_answer_keys` tables, implements backend provisioning of isolated claim copies for evaluations, enforces strict isolation (copies never show in queue/inbox/ledger, sign-off refused with `409`, `get_claim` never leaks answer keys), runs evaluations through the exact same LangGraph dispatcher & claim agent, clears copy checkpoints on completion, and scores every evaluation in the backend using all lab measures.

#### Files Affected
- Modify: `backend/models.py` (add `EvalClaimTemplateRecord` and `EvalAnswerKeyRecord`)
- Modify: `backend/seed.py` & `backend/seed_db.py` (seed `eval` [25 from `claims.json` + `evals/decisions.json`], `held_out` [25 from `evals/held_out_claims.json` + `evals/held_out_decisions.json`], `harder` [25], and `even_harder` [25] into `eval_claim_templates` and `eval_answer_keys`, keeping held-out claims out of operational `claims`; seeding rebuilds everything cleanly)
- Modify: `backend/queries.py` & `backend/db.py` (filter operational `list_claims`, `select_waiting_claim_ids`, `list_inbox_items`, `list_payments`, `get_metrics_summary`, and `reset_claims` to exclude `is_eval_copy=True`; refuse `sign_off_claim` and `upsert_inbox_item` on eval copies with `409`; skip operational `payments` insertion for eval copies; add `prepare_evaluation_run` creating unique-ID copies like `EVL-{short}-{source_id}` with `is_eval_copy=True`, `eval_run_id=run_id`, and `claim_id` rewritten inside the record; add `score_evaluation_run` computing `decision_accuracy`, `accuracy`, `cost_of_mistakes`, `straight_through_rate`, `cohens_kappa`, `precision_approve`, `recall_approve`, model cost per claim, avg/min/max time per claim, and wall-clock run time — counting undecided claims as `refer`)
- Modify: `backend/main.py` (add `POST /api/evaluations/start`, `POST /api/evaluations/prepare`, `POST /api/evaluations/{run_id}/score`, `GET /api/evaluations`, `GET /api/evaluations/{run_id}`)
- Modify: `agent/graph.py` & `agent/main.py` (when `is_eval=True`: do not queue Handler Inbox items, treat approvals `> $1,000` as finished without `interrupt()`, return a non-blocking message if `ask_handler` is called, and delete the copy's LangGraph checkpoint thread upon completion)
- Modify: `agent/service.py` & `agent/runner.py` (wire `POST /evaluate` to prepare eval copies, run `agent/dispatcher.py` at concurrency `N`, clear eval copy checkpoints, and call `POST /api/evaluations/{run_id}/score`)
- Create: `backend/tests/test_evaluations.py`

#### Why This Approach
Storing `eval_claim_templates` and `eval_answer_keys` in dedicated tables guarantees that operational claim endpoints and the agent never see ground-truth decisions. Running evaluations on newly created copies with unique IDs through the exact same `agent/dispatcher.py` and `agent/graph.py` tests the real production agent end-to-end without mutating the operational queue, Handler Inbox, or Payouts Ledger — and requires no reseed between evaluations. Supporting all four labelled datasets (`eval`, `held_out`, `harder`, `even_harder`, each with Full 25 and Tiny 5) covers `docs/SWARM.md` completely while giving the student full visibility across every difficulty tier in the repo.

#### Success Criteria
- [x] `npm run seed` populates `eval_claim_templates` and `eval_answer_keys` for `eval` (25, 5 tiny), `held_out` (25, 5 tiny), `harder` (25, 5 tiny), and `even_harder` (25, 5 tiny), while `GET /api/claims` still returns only the 75 operational claims (zero held-out or eval copies).
- [x] Unit/API tests verify:
  - Running an evaluation with a stub model leaves operational queue counts, statuses, Handler Inbox, and Payouts Ledger completely unchanged.
  - Held over-limit approvals (`> $1,000`) on eval copies count as finished (`waiting_for_sign_off` or `decided`), create no Inbox item, and have their checkpoints cleared.
  - `POST /api/claims/{copy_id}/sign-off` and `POST /api/claims/{copy_id}/inbox` return HTTP `409`.
  - `GET /api/claims/{copy_id}` returns the copy's full record with `is_eval_copy: true` and contains zero answer-key fields (`handler_decision`, `handler_payout`, `handler_reason`, etc.).
  - Hand-verified scoring test confirms exact `decision_accuracy`, `accuracy` (payout within `$1`), `cost_of_mistakes` (`$1,500` wrongful decline, full payout for wrongful approval even if unpaid, `$50` needless referral, `abs(diff)` on right approval), `straight_through_rate`, undecided claims counted as `refer`, model cost per claim, avg/min/max time per claim, and total run time.
- [x] `npm run check:python` passes with `>= 80%` coverage.

---

### Phase 5: Dashboard Telemetry, Dispatch Run Panel & Scoreboard UI

#### What This Phase Builds
Surfaces all per-claim and aggregated tracking parameters across the dashboard, upgrades the Claims Queue with the `N (1..25, default 3)` concurrency selector, `Start Dispatch`, and live **Dispatch Run Panel** (with deterministic summary + cost/time metrics), adds a dedicated **Execution & Cost Telemetry** section to Claim Detail (and read-only eval copy mode with no sign-off form), and adds the new **Scoreboard** tab for launching and inspecting evaluations.

#### Files Affected
- Modify: `dashboard/src/types.ts` & `dashboard/src/api.ts` (add strict TypeScript interfaces and API clients for tracking summaries, model calls, runs/dispatches, and evaluations/scoreboard; surface HTTP 409 / 503 error messages cleanly)
- Modify: `dashboard/src/components/Topbar.tsx` (add **Scoreboard** tab beside Claims Workspace, Handler Inbox, Payouts Ledger, and Agent Instructions)
- Modify: `dashboard/src/components/OverviewMetrics.tsx` (add compact aggregated operational telemetry KPIs: Total & Avg/Max LLM Cost, Total Tokens, and Avg/Max Active Claim Time)
- Create: `dashboard/src/components/DispatchPanel.tsx` (live/completed run status panel showing `N`, model/effort, active/completed claims list with live status, deterministic summary of approved/declined/referred/pending sign-offs/escalated/in-progress, and run cost/time aggregates: total, avg, max, wall-clock vs. sum-of-claims)
- Modify: `dashboard/src/components/ClaimsQueue.tsx` (add `N` concurrency selector `1..25` defaulting to `3` + `Start Dispatch` button alongside existing multi-select `Run Selected`, `Stop All`, `Reset`; show compact per-claim cost & work-time columns in `Geist Mono`)
- Modify: `dashboard/src/components/ClaimDetail.tsx` (add **Execution & Cost Telemetry** card displaying per-claim total cost, avg/max call cost, input/output/reasoning/cached/total tokens, active work time excluding human wait, avg/max call duration, model/effort, and per-call breakdown table; when `claim.is_eval_copy` is `true`, hide sign-off/inbox forms and Run/Reset buttons and show a `"Back to Scoreboard"` action)
- Create: `dashboard/src/components/ScoreboardView.tsx` (evaluation launcher with dataset picker [`Evaluation Set (25)`, `Held-Out Set (25)`, `Hard Set (25)`, `Complex Set (25)`], Full vs. Tiny (5) selector, `N (1..25)` concurrency picker, and `Start Evaluation` button; evaluations table newest-first with `decision_accuracy`, `accuracy`, `cost_of_mistakes`, `straight_through`, `model_cost/claim`, `time/claim`, `run_time`, `model`, `effort`, `N`, `status`; expandable claim-by-claim comparison table showing handler vs. agent decision & payout, misses clearly highlighted with semantic badges, and clickable claim IDs opening the read-only Claim Detail view)
- Modify: `dashboard/src/App.tsx`, `dashboard/src/styles.css` (wire new state, polling during running dispatches/evaluations, Scoreboard tab, and read-only eval copy inspection; adhere to `docs/BRAND.md` light & dark modes, zero emojis, no horizontal overflow)
- Modify/Create: `dashboard/src/testFixtures.ts`, `dashboard/src/App.test.tsx`, `dashboard/src/components/ScoreboardView.test.tsx`

#### Why This Approach
Modularizing `DispatchPanel.tsx` and `ScoreboardView.tsx` keeps every file under the 500-line / 200-line-per-function / complexity `<= 15` ESLint thresholds. Right-aligned `Geist Mono` tabular numerals keep cost, token, and timing metrics crisp and scannable without layout shift during live 1-second polling. Rendering evaluation copies directly inside `ClaimDetail` in read-only mode lets handlers inspect the full story, documents, steps, and telemetry of any missed evaluation claim with one click while guaranteeing no sign-off controls ever appear.

#### Success Criteria
- [ ] Component tests (`vitest`) verify:
  - Overview strip displays aggregated LLM cost, tokens, and avg/max claim work time.
  - Queue lets a handler select `N` (`1..25`, default `3`), click `Start Dispatch`, displays error feedback on `409` (run active) or `503` (service offline), and renders the live/finished `DispatchPanel` summary and cost/time totals.
  - Claim Detail displays the per-claim **Execution & Cost Telemetry** section (total/avg/max cost, tokens, active work time, model calls) and hides sign-off/run controls when `is_eval_copy` is `true`.
  - Scoreboard tab starts an evaluation with dataset, tiny/full, and `N`, lists evaluations newest-first with all required measures, expands to highlight misses beside handler decisions, and navigates to the read-only Claim Detail page when a copy is clicked.
- [ ] `npm run check:ts` passes (`prettier --check`, `eslint`, `tsc`, `vitest --coverage >= 80%`).

---

### Phase 6: E2E Tests, Live Swarm / Crash-Recovery / Eval / Langfuse Verification & Documentation

#### What This Phase Builds
Extends the offline Playwright E2E suite to cover dispatches with `N`, evaluations with `N`, the Scoreboard, and telemetry display; verifies the entire offline suite with `.env` moved out of the way; executes the live verification runs against Supabase, OpenRouter (`openai/gpt-6-luna`), and Langfuse; and updates all product docs (`docs/SPEC.md`, `docs/TECH_STACK.md`, `docs/PROCESS.md`, `docs/CODE_STANDARDS.md`, `docs/STATUS.md`).

#### Files Affected
- Modify: `e2e/stub_agent_service.py` (add `POST /dispatch` and `POST /evaluate` endpoints recording `concurrency`, `dataset`, and `tiny_only`, plus optional simulated `409` active-run conflict)
- Modify/Create: `e2e/health.spec.ts` (and/or `e2e/swarm.spec.ts`) covering:
  - Starting a dispatch with chosen `N` reaching stub `/dispatch` with `concurrency: N`
  - Starting an evaluation on Scoreboard reaching stub `/evaluate` with `dataset`, `tiny_only`, and `concurrency: N`
  - Playing out a full evaluation via backend API and verifying all Scoreboard measures, miss highlighting, per-claim telemetry, and read-only eval copy detail (no sign-off form)
- Modify: `docs/SPEC.md`, `docs/TECH_STACK.md`, `docs/PROCESS.md`, `docs/CODE_STANDARDS.md`, `docs/STATUS.md`

#### Why This Approach
Separating deterministic offline Playwright E2E checks (backed by SQLite + stub Agent Service) from live verification ensures `npm run check` stays fast, free, and 100% network-independent, while the single seeded live run proves real 25-way concurrency, crash recovery across `kill -9`, `<= 12` Supabase Postgres connections, accurate OpenRouter cost/time tracking, Scoreboard scoring, and Langfuse run-tag grouping.

#### Success Criteria
- [ ] Offline full check: `npm run check` (`check:python`, `check:ts`, `e2e`) passes completely with `.env` temporarily moved out of the way.
- [ ] Interactive browser check with `playwright-cli` confirms clean layout, light/dark contrast, zero horizontal overflow, and zero console/page errors across Claims Workspace, Dispatch Panel, Claim Detail telemetry, Handler Inbox, Payouts Ledger, Scoreboard, and Agent Instructions.
- [ ] Live verification (after one `npm run seed`, with `npm run dev` and default `openai/gpt-6-luna` / `low`):
  - Start a dispatch at `N=3`, kill all processes on port `8002` with `kill -9`, restart `npm run dev` -> stale run is marked `"stopped"`.
  - Start a dispatch at `N=25` -> carries on claims left `in_progress` as the same attempts and works the remaining waiting claims at up to 25 concurrent workers (verified by overlapping `started_at` timestamps and wall-clock time well below sum of claim durations; per-claim fresh duration comparable to `N=3`).
  - Claims held for sign-off wait cleanly, and signing off pays within 5 seconds without counting the human wait in `work_duration_seconds`.
  - Zero claims fail for database connections, and Supabase `pg_stat_activity` (via Supabase MCP) shows `<= 12` connections for user `postgres` during the `N=25` dispatch.
  - Run an evaluation of `eval` (Full 25, `N=25`) and `held_out` (`tiny` 5, `N=5`) -> both appear on Scoreboard with every measure, and operational queue counts are unchanged before and after.
  - Query Langfuse API by the `N=25` dispatch's `run_id` tag -> all claims from the dispatch are found together.
- [ ] `docs/SPEC.md`, `docs/TECH_STACK.md`, `docs/PROCESS.md`, `docs/CODE_STANDARDS.md`, and `docs/STATUS.md` accurately reflect the finished system.
