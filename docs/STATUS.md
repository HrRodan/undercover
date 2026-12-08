# Status

## What's built

UnderCover Travel Insurance now runs as a **durable, 25-way parallel LangGraph Swarm + Telemetry + Evaluation Scoreboard platform** on Supabase Postgres (completing `docs/PLAN_SWARM.md`):

- **Backend (`backend/`)**:
  - FastAPI application backed by SQLAlchemy 2.x ORM (`backend/config.py`, `backend/models.py`, `backend/schemas.py`, `backend/seed.py`, `backend/seed_db.py`, `backend/documents.py`, `backend/payout.py`, `backend/prechecks.py`, `backend/queries.py`, `backend/telemetry.py`, `backend/runs.py`, `backend/evaluations.py`, `backend/db.py`, `backend/agent_client.py`, `backend/main.py`).
  - Uses **Supabase Postgres** (`psycopg` v3, schema `undercover`, `pool_size=4, max_overflow=0`) when `DATABASE_URL` is set (`npm run dev`, `npm run seed`), and local SQLite when unset (`pytest`, `npm run e2e`) so tests need zero network access.
  - Idempotently seeds all **75 operational claims** (`claims.json` [25 Standard], `evals/harder/claims.json` [25 Hard], `evals/even_harder/claims.json` [25 Even Harder]), **100 policies**, **99 customers**, **3 plans & 3 add-ons**, **5 named handlers** (`HND-01`..`HND-05`), company settings, policy wording (`policy_wording.md`), claims manual (`claims_manual.md`), and read-only Claim Agent instructions. Also seeds isolated evaluation templates (`eval_claim_templates`) and handler answer keys (`eval_answer_keys`) for `eval`, `held_out`, `harder`, and `even_harder` (25 each, 5 `tiny` each) that no claim endpoint or agent tool can ever read. Never reads `data/security/`.
  - Persists comprehensive **per-claim and aggregated tracking parameters** across `claims` summary columns, `claim_model_calls`, `claim_work_segments`, `agent_runs`, and `agent_run_claims`: total/avg/min/max cost (`usage.cost`), input/output/reasoning/cached/total tokens, active work duration (excluding handler sign-off waits), wall-clock vs. sum-of-claims run duration, and per-tier breakdowns.
  - Persistent single-payout ledger (`payments` with `claim_id PRIMARY KEY` and `ON CONFLICT DO NOTHING`), persistent Handler Inbox (`handler_inbox_items`), and handler notes audit history (`claim_notes`).
  - Routes (every route has an explicit `operation_id`, one-line docstring, `Annotated` deps, and no optional inputs):
    - Core & Status: `GET /api/health`, `GET /api/config`, `GET /api/agent/status`, `GET /api/metrics/summary`, `GET /api/handlers`, `GET /api/payments`, `GET /api/instructions`
    - Claims & Context: `GET /api/claims`, `GET /api/claims/{claim_id}`, `GET /api/claims/{claim_id}/context`, `GET /api/policies/{policy_id}`, `GET /api/customers/{customer_id}`
    - Telemetry: `POST /api/claims/{claim_id}/model-calls`, `POST /api/claims/{claim_id}/work-segments`
    - Documents: `GET /api/policy-wording`, `GET /api/claims-manual`, `GET /api/documents/{doc_name}/sections`, `GET /api/documents/{doc_name}/sections/{section_id}`, `POST /api/documents/search`, `POST /api/claims/{claim_id}/sections-read`
    - Claim Lifecycle & Inbox: `POST /api/claims/{claim_id}/steps`, `POST /api/payout/calculate`, `POST /api/claims/{claim_id}/decision`, `POST /api/claims/{claim_id}/pay`, `POST /api/claims/{claim_id}/fail`, `POST /api/claims/{claim_id}/sign-off`, `GET /api/inbox`, `POST /api/claims/{claim_id}/inbox`, `POST /api/inbox/{item_id}/respond` (rejects eval copies with `409`)
    - Runs & Swarm Dispatches: `POST /api/dispatches/start`, `POST /api/runs`, `GET /api/runs`, `GET /api/runs/{run_id}`, `POST /api/runs/{run_id}/claims`, `POST /api/runs/{run_id}/finish`, `POST /api/runs/stop-running`
    - Evaluations & Scoreboard: `POST /api/evaluations/start`, `POST /api/evaluations/prepare`, `POST /api/evaluations/{run_id}/score`, `GET /api/evaluations`, `GET /api/evaluations/{run_id}`
    - Direct Claim Controls & Reset: `POST /api/claims/{claim_id}/run`, `POST /api/claims/run-selected`, `POST /api/claims/run-all`, `POST /api/claims/stop-all`, `POST /api/claims/{claim_id}/reset`, `POST /api/claims/reset-selected`, `POST /api/claims/reset`
- **Swarm Dispatcher, Durable LangGraph Claim Agent & Agent Service (`agent/`)**:
  - Five-part layout: `agent/graph.py` (Claim Agent `StateGraph`: `load_context -> agent <-> (tools | queue_question -> ask_human) -> decide -> (approval | pay | END)`), `agent/tools.py`, `agent/checkpointer.py`, `agent/main.py` (single harness seam `work_claim_for_run`), and `agent/dispatcher.py` (model-free LangGraph swarm dispatcher using `Send` fan-out, `max_concurrency=N`, `RetryPolicy(retry_on=(ModelRateLimitError, ModelTimeoutError))`, and `error_handler`).
  - Default model: `openai/gpt-6-luna` with `reasoning_effort="low"` (`MODEL_NAME` overrides the model with `reasoning_effort="none"`). Captures OpenRouter `usage.cost` and tokens on both `agent` and `decide` structured-output (`include_raw=True`) calls, and records active execution segments excluding human sign-off waits.
  - Per-claim synchronous `PostgresSaver` (`agent/checkpointer.py`, `durability="sync"`) sharing a bounded `psycopg_pool.ConnectionPool` (`max_size=4`, schema `undercover`) to eliminate lock contention across 25 parallel workers, falling back to `InMemorySaver` in offline tests.
  - Standalone FastAPI **Agent Service** (`agent/service.py`, default `http://127.0.0.1:8002`) backed by `ClaimAgentRunner` (`agent/runner.py`): exposes `/dispatch` and `/evaluate` with exclusive active-run guard (`409`), startup cleanup marking stale `"running"` runs as `"stopped"`, offline inbox auto-resume, and unified Langfuse tracing (`agent/tracing.py`, session `claim-{claim_id}-{thread_id}` + `run_id` tag via `langfuse_tags`).
  - Tools: `calculate_payout`, read-only `qdrant-find` (`agent/memory.py`), document section lookup/search, and `ask_handler` (pauses in Handler Inbox via `interrupt()`). No `pay_claim` LLM tool and no tool to start runs.
- **Dashboard (`dashboard/`)**:
  - React 19, Vite, TypeScript, and vanilla CSS following `docs/BRAND.md` (Nordic Obsidian & Precision Daylight, light & dark mode, zero emojis).
  - Topbar with persistent **Acting as** handler switcher (`localStorage`) and 5 tabs: **Claims Workspace**, **Handler Inbox** (with live pending badge), **Payouts Ledger**, **Scoreboard**, and **Agent Instructions**.
  - **Workspace-only 4-card Overview Strip** showing Queue Progress & decision breakdown, Agent Service worker slots (`active / 25`), Total Paid USD shortcut, and aggregated **Queue Model Usage** (total/avg cost, tokens, avg active work time).
  - **Claims Queue & Dispatch Panel**: dedicated dispatch bar clearly separating **Claims to process** (`5`, `10`, `25`, `All open (75)`) from **Parallel agents (1–25, default 3)** + `Start Dispatch`, yellow row highlighting for `in_progress` claims, `Stop All`, `Reset All`, multi-select `Run Selected` / `Reset Selected`, and a compact `DispatchPanel` (omitting redundant sign-off and in-progress summaries) with collapsible per-claim run rows.
  - **Claim Detail** with deduplicated Decision & Payout summary, concise **Execution & Cost Telemetry** card (with collapsible per-call breakdown), and automatic **Evaluation Copy (Read-Only)** mode hiding all sign-off/run/reset controls.
  - **Evaluation Scoreboard (`ScoreboardView`)**: launch isolated evaluations with clear **Dataset**, **Claims to evaluate** (`All 25 claims` / `Tiny sample (5 claims)`), and **Parallel agents (1–25)** controls, compare runs newest-first across all metrics, expand runs to spot misses beside handler decisions, and click any copy ID to inspect it read-only.
- **End-to-End Tests (`e2e/`)**:
  - Playwright E2E suite (`e2e/health.spec.ts` and `e2e/swarm.spec.ts`) running offline against SQLite and a stub Agent Service on port `8003` (`e2e/stub_agent_service.py`).

## How to run it

- Install dependencies: `uv sync` and `npm install`
- Initialize and seed Supabase Postgres (or local SQLite if `DATABASE_URL` is unset): `npm run seed`
- Start backend (`:8000`), parallel Agent Service (`:8002`), and dashboard (`:5173`): `npm run dev`
- Run a single claim directly from CLI: `uv run --env-file .env -m agent CLM-1001` (or `--claim CLM-1001`, `--claims CLM-1001,CLM-1003`, `--cap 5 --concurrency 25`, `--recover-only`)
- Reset database from scratch: `npm run db:reset` (or reset individual / selected / all claims in the dashboard)
- Seed persistent local Qdrant memory once: `uv run -m agent.memory`
- Run full offline verification suite (zero `.env` or network required): `npm run check` (`npm run check:python && npm run check:ts && npm run e2e`)
