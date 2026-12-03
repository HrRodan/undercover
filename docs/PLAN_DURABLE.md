# Durable LangGraph Claim Agents, Supabase Persistence & Handler Inbox Plan

> SIDENOTE: For consistency with the course, please read `labs/week2day3.ipynb` and build the solution in the same style as the lab. Where the lab and this brief differ, follow the brief. Include this sidenote in your plan too.

## Goal

Evolve UnderCover from a sequential SQLite + master queue-agent pilot into a durable, parallel claims platform backed by **Supabase Postgres** and **LangGraph**:

1. **Remove the superhandler (queue agent) completely** — every claim is processed directly by the UnderCover Claim Agent without a master queue LLM or to-do list orchestrator.
2. **25-way parallelism** — run up to 25 claim agents concurrently via a dedicated synchronous Agent Service (`ThreadPoolExecutor(max_workers=25)`) while keeping Postgres connections strictly bounded for Supabase's session pooler.
3. **All 75 operational claims** — load all 75 claims (`data/claims.json` [25 Standard], `data/evals/harder/claims.json` [25 Hard], `data/evals/even_harder/claims.json` [25 Even Harder]) along with their 100 policies and 99 customers into Supabase, while strictly excluding all `decisions.json` ground-truth files and `data/security/`.
4. **LangGraph + Supabase + Handler Inbox (HITL)** — rebuild the Claim Agent as a hand-written LangGraph `StateGraph` persisted with `PostgresSaver` (`durability="sync"`) in Supabase's `undercover` schema. Handlers work from a dedicated **Handler Inbox** in the dashboard where they can:
   - Answer clarification questions asked by the Claim Agent (`ask_handler` tool -> `interrupt()`), returning their answer and optional note to resume the agent.
   - Review over-limit payout approvals (`> $1,000`, read from `company.json`), with optional handler notes and three actions: **Approve & Pay**, **Send Back to Agent** (with note so the agent re-evaluates), or **Decline Claim** (reject and close as `decline`, `$0.00`).
   - Survive any backend, agent service, or browser restart without losing state, progress, notes, or payouts.
5. **Flexible execution modes** — run claims individually, in checkbox-selected groups, or all waiting claims (with quick batch options) in parallel.
6. **Complete migration from SQLite to Supabase Postgres** — every table currently in SQLite plus `payments`, `handler_inbox_items`, `claim_notes`, and LangGraph checkpointer tables lives in the `undercover` Postgres schema when `DATABASE_URL` is configured, while `pytest` and `e2e` continue running offline on SQLite with zero network dependency.
7. **Granular & bulk reset** — reset either a single claim, checkbox-selected claims, or all 75 claims (clearing claim decisions, traces/steps, inbox items, handler notes, payouts, and LangGraph checkpointer threads) so any claim can be rerun cleanly from scratch.
8. **Database-enforced single payouts** — store every payment in a dedicated `payments` table keyed by `claim_id PRIMARY KEY` with idempotent insert (`ON CONFLICT (claim_id) DO NOTHING`), guaranteeing a claim can never be paid twice even across crashes or replays.
9. **Uniquely identified handlers** — seed uniquely identified handlers (`HND-01`..`HND-05`, keeping the existing 3 plus 2 additional named handlers) with a persistent Active Handler Switcher in the dashboard topbar (no authentication required yet) so every inbox action, note, and payout records the acting handler ID, name, and timestamp.
10. **Executive overview UI** — deliver a scannable, high-craft operational dashboard following `docs/BRAND.md` (Nordic Obsidian & Precision Daylight, light and dark mode, zero emojis, tabular numerals) with KPI cards, progress tracking, search/tier/status filters, multi-select batch controls, Handler Inbox, Claim Detail, Payouts Ledger, and read-only Claim Agent Instructions.

---

## Alignment & Intentional Adaptations vs. `docs/DURABLE.md`

We follow the core architecture of `labs/week2day3.ipynb` and `docs/DURABLE.md` while incorporating our already-built improvements and product-specific requirements:

| Topic | `docs/DURABLE.md` / Lab Baseline | Our Product Plan |
|---|---|---|
| Payout rules & Langfuse tracing | Bring in `week2day1_payout.py` and Langfuse tracing first | Already implemented (`backend/payout.py`, `agent/tracing.py`, `agent/memory.py` Qdrant MCP). Keep and refine Langfuse session grouping across pause/resume (`claim-{claim_id}-{thread_id}`). |
| Queue orchestration | Queue agent stays on `create_agent` | **Intentional adaptation (Req #1 & #2):** Remove the queue superhandler completely (`run_queue`, `todos`, `queue_runs`, `TodoListPanel`). Run Claim Agents directly in parallel (up to 25 concurrent workers) via a deterministic dispatcher. |
| Claim count | 25 claims in queue | **Intentional adaptation (Req #3):** Seed all 75 claims (`Standard` 25 + `Hard` 25 + `Even harder` 25) and their 100 policies / 99 customers; never seed or expose any `decisions.json` or `data/security/`. |
| Handler sign-off | Sign-off only (rejection later) | **Intentional adaptation (Req #4):** Full **Handler Inbox** supporting both over-limit approval (**Approve & Pay**, **Send Back to Agent**, **Decline Claim** with optional note) and agent clarification questions (`ask_handler`). |
| LangGraph graph & checkpointer | Hand-written `StateGraph`, `PostgresSaver`, `durability="sync"`, `interrupt()`, separate `pay` node, Agent Service on port 8002 | **Followed directly:** Hand-written `StateGraph` in `agent/graph.py`, synchronous `PostgresSaver` with bounded `ConnectionPool` (`max_size=4`) in `undercover` schema, `durability="sync"`, dedicated Agent Service (`agent/service.py`) on port `8002`, backend never pays synchronously on sign-off. |
| Database & connections | `DATABASE_URL` for Supabase (`undercover` schema), SQLite for tests, max 4 connections per process | **Followed directly:** SQLAlchemy 2.x with `pool_size=4, max_overflow=0` in backend and `ConnectionPool(min_size=1, max_size=4)` in agent service (max 8 total connections, well below Supabase's 15-connection limit). |

---

## Architecture Overview

```mermaid
flowchart LR
    UI["Dashboard (React 19, :5173)"] -->|REST API| BE["Backend API (FastAPI, :8000)"]
    BE -->|SQLAlchemy pool <= 4| DB[("Supabase Postgres\nschema: undercover\n(SQLite in tests)")]
    BE -->|Async run / resume / reset| AG["Agent Service (FastAPI, :8002)\nThreadPoolExecutor (max 25)"]
    AG -->|Context, steps, inbox, decide, pay| BE
    AG -->|PostgresSaver pool <= 4\ndurability='sync'| DB
    AG -->|Read-only facts| QD[("Local Qdrant MCP")]
    AG -->|LLM + Structured Output| OR["OpenRouter API"]
    AG -->|Unified session traces| LF["Langfuse"]
```

### Claim Agent LangGraph Topology (`agent/graph.py`)

```mermaid
flowchart TD
    S([START]) --> LC[load_context]
    LC --> A[agent]
    A -->|tool calls: payout / qdrant / docs| T[tools]
    T --> A
    A -->|tool call: ask_handler| Q["ask_human\n(upsert inbox + interrupt)"]
    Q -->|handler answers| A
    A -->|ready to decide or call cap reached| D["decide\n(structured ClaimDecision -> backend)"]
    D -->|decline or refer| E([END])
    D -->|approve <= limit| P["pay\n(idempotent backend /pay)"]
    D -->|approve > limit| AP["approval\n(upsert inbox + interrupt)"]
    AP -->|approve| P
    AP -->|send_back with note| A
    AP -->|reject_decline| E
    P --> E
```

### Database Schema (`undercover` Postgres schema / SQLite in tests)

- **Core operational tables (migrated from SQLite):**
  - `company`, `plans`, `add_ons`, `policies` (100 rows), `customers` (99 rows), `handlers` (5 rows), `policy_wording`, `claims_manual`, `instructions` (claim agent instructions only)
  - `claims` (75 rows) — adds `tier` (`standard` | `hard` | `even_harder`), `thread_id`, `signed_off_at`, `handler_note`, `updated_at`; indexed on `status`, `tier`, `queue_order`
  - `claim_steps` — step-by-step agent & handler audit log, indexed on `claim_id`
- **New durable workflow tables:**
  - `payments` — `claim_id TEXT PRIMARY KEY`, `amount FLOAT NOT NULL`, `approved_by TEXT`, `approved_by_name TEXT`, `handler_note TEXT`, `paid_at TEXT NOT NULL`
  - `handler_inbox_items` — `id INTEGER PRIMARY KEY`, `claim_id TEXT INDEX`, `kind TEXT` (`approval` | `question`), `status TEXT` (`pending` | `resolved`), `prompt_title TEXT`, `prompt_body TEXT`, `proposed_payout FLOAT`, `policy_section TEXT`, `resolution_action TEXT`, `handler_id TEXT`, `handler_name TEXT`, `handler_note TEXT`, `created_at TEXT`, `resolved_at TEXT`
  - `claim_notes` — `id INTEGER PRIMARY KEY`, `claim_id TEXT INDEX`, `handler_id TEXT`, `handler_name TEXT`, `action TEXT`, `note TEXT`, `created_at TEXT`
- **LangGraph checkpointer tables (managed by `PostgresSaver.setup()` in the same `undercover` schema):**
  - `checkpoints`, `checkpoint_blobs`, `checkpoint_writes`, `checkpoint_migrations`
- **Removed tables:** `todos`, `queue_runs`

### Claim Status Lifecycle

- `waiting` — not started or reset
- `in_progress` — actively running in a worker thread, or just resumed after a handler inbox response / before payment completes
- `waiting_for_sign_off` — paused at `approval` node awaiting handler decision on a payout over the approval limit
- `waiting_for_handler` — paused at `ask_human` node awaiting handler answer to an agent question
- `decided` — terminal state (`approve` + `paid`, `decline`, or `refer`)
- `left_for_handler` — failed twice with runtime/model errors

---

## Phase 1: Supabase Postgres Migration, 75-Claim Seed, Payments Ledger & Schema Cleanup

### What This Phase Builds

Migrates the backend persistence layer from SQLite-only to dual-dialect SQLAlchemy 2.x (Supabase Postgres when `DATABASE_URL` is set, local SQLite when unset for offline tests), creates the dedicated `undercover` Postgres schema, adds the `payments`, `handler_inbox_items`, and `claim_notes` tables, removes the obsolete `todos` and `queue_runs` tables, enriches `handlers`, and seeds all 75 claims (25 Standard + 25 Hard + 25 Even Harder) with their 100 policies and 99 customers without ever reading any `decisions.json` or `data/security/`.

### Files Affected

- Modify: `backend/config.py` (add `database_url`, `database_schema="undercover"`, `agent_service_url`, `max_concurrency=25`, and dataset source configuration supporting the 75-claim default plus `UNDERCOVER_CLAIMS_FILE` override for isolated tests/evals)
- Modify: `backend/models.py` (add `PaymentRecord`, `HandlerInboxItemRecord`, `ClaimNoteRecord`; extend `ClaimRecord` with `tier`, `thread_id`, `signed_off_at`, `handler_note`, `updated_at`, indexes; remove `TodoItemRecord`, `QueueRunRecord`, and `InstructionsRecord.queue_instructions`)
- Modify: `backend/db.py` (build SQLAlchemy engine supporting both `postgresql+psycopg://` with `options="-c search_path=undercover"`, `pool_size=4`, `max_overflow=0`, `pool_pre_ping=True`, `CREATE SCHEMA IF NOT EXISTS undercover` and local SQLite; add cross-dialect `clear_langgraph_checkpoints(engine, thread_ids)` helper; ensure `.env` is never auto-loaded inside `pytest`)
- Modify: `backend/seed.py` (seed all 75 claims + 100 policies + 99 customers from `claims.json`, `evals/harder/`, and `evals/even_harder/` while strictly ignoring all `decisions.json`; update `CLAIM_INSTRUCTIONS` to remove `pay_claim`/`decide_claim` tool references and document `ask_handler`; remove `QUEUE_INSTRUCTIONS`; seed 5 uniquely identified handlers)
- Modify: `data/handlers.json` (keep `HND-01` Dana Whitfield, `HND-02` Marcus Oyelaran, `HND-03` Priya Raman, and add `HND-04` Lukas Weber and `HND-05` Elena Kowalski)
- Create: `backend/seed_db.py` (CLI entry point for `npm run seed` / `uv run -m backend.seed_db` that initializes the `undercover` schema, creates ORM + LangGraph checkpointer tables, and reseeds idempotently on Supabase or SQLite)
- Modify: `package.json` (add `"seed"` script and update `"db:reset"` to run cross-platform seed/reset)
- Modify: `backend/tests/test_db.py` (verify 75 claims, 100 policies, 99 customers, 5 handlers, zero eval decisions loaded, new `payments`/`handler_inbox_items`/`claim_notes` tables, Postgres URL normalization + pool sizing config, and idempotent seeding)

### Why This Approach

Using SQLAlchemy 2.x with `postgresql+psycopg://` and `options="-c search_path=undercover"` keeps every query identical across Postgres and SQLite while isolating UnderCover's tables (and LangGraph's checkpointer tables) in their own schema. Setting `pool_size=4, max_overflow=0` in the backend ensures total connections across backend + agent service never approach Supabase's 15-connection session pooler cap. Keeping `UNDERCOVER_CLAIMS_FILE` override support ensures `agent/evals.py` and focused unit tests continue working without friction.

### Success Criteria

- [x] `backend/db.py` uses Postgres (`undercover` schema, `pool_size=4`, `max_overflow=0`) when `DATABASE_URL` is present in the environment and falls back to local SQLite when unset (tests never require network).
- [x] Unit tests in `backend/tests/test_db.py` verify seeding loads 75 claims (`CLM-1001`..`1025` standard, `CLM-1201`..`1225` hard, `CLM-1301`..`1325` even_harder), 100 policies, 99 customers, 3 plans, 3 add-ons, 5 handlers, company settings, policy wording, claims manual, and single-agent claim instructions.
- [x] Unit tests verify `decisions.json` files and `data/security/` are never read or stored in the database.
- [x] `PaymentRecord` enforces `claim_id` as primary key, and `TodoItemRecord` / `QueueRunRecord` are removed (completed in Phase 2/3 superhandler removal).
- [x] Command `uv run pytest backend/tests/test_db.py -q` passes with zero warnings or errors.
- [x] Command `npm run check:python` passes formatting, lint (`ruff`), type checking (`pyright`), and `>= 80%` coverage.

---

## Phase 2: Idempotent Backend REST API, Handler Inbox, Single-Payout Guard & Granular Reset

### What This Phase Builds

Updates the backend REST API (`backend/main.py`, `backend/schemas.py`, `backend/db.py`, `backend/queries.py`) to remove all superhandler routes, enforce idempotent decision and single-payout guarantees, expose the Handler Inbox and Payouts Ledger endpoints, trigger the Agent Service asynchronously for single/group/all runs and post-inbox resumes, and support single-claim, selected-claims, and full resets (including checkpointer threads and payouts).

### Files Affected

- Modify: `backend/schemas.py` (add `PaymentDetail`, `HandlerInboxItemDetail`, `ClaimNoteDetail`, `UpsertInboxItemRequest`, `InboxRespondRequest`, `RunSelectedClaimsRequest`, `RunAllClaimsRequest`, `RunAcceptedResponse`, `ResetSelectedClaimsRequest`, `ClaimDecisionResponse` with `needs_sign_off`; update `ClaimSummary`/`ClaimDetail` with `tier`, `thread_id`, `signed_off_at`, `handler_note`, `notes`, `pending_inbox_item`; remove `Todo*` and `QueueRun*` schemas)
- Modify: `backend/queries.py` (serialize `payments`, `handler_inbox_items`, `claim_notes`, and updated `ClaimSummary`/`ClaimDetail`; remove queue model fields from `ConfigResponse` and expose `max_concurrency` and `database_backend`)
- Modify: `backend/db.py` (implement:
  - Idempotent `record_decision`: identical repeat returns `200` with claim; conflicting decision on an already-decided claim raises `409`; returns `needs_sign_off` from `company.payout_approval_limit`
  - Idempotent `pay_claim_amount`: inserts into `payments` using `ON CONFLICT (claim_id) DO NOTHING`; repeat with same amount returns `200` without duplicate row; over-limit without handler approval or non-approved claim raises `409`; different amount on already-paid claim raises `409`
  - `upsert_inbox_item`: idempotently creates/updates a pending inbox item (`approval` or `question`) and transitions claim status to `waiting_for_sign_off` or `waiting_for_handler`
  - `respond_to_inbox_item`: atomically persists handler ID, name, timestamp, optional note, `ClaimNoteRecord`, and state update for all 4 actions (`approve`, `send_back`, `reject_decline`, `answer_question`) — never pays synchronously on `approve` (instead marks `signed_off_by`, `signed_off_at`, `status="in_progress"`, leaving payment to the resumed agent graph)
  - `reset_single_claim`, `reset_selected_claims`, `reset_all_claims`: deletes `claim_steps`, `payments`, `handler_inbox_items`, `claim_notes`, resets `claims` fields, and clears LangGraph checkpoint rows for the affected `thread_id`s)
- Create: `backend/agent_client.py` (lightweight HTTP client calling `UNDERCOVER_AGENT` `/runs`, `/claims/{claim_id}/resume`, `/claims/{claim_id}/reset`, `/reset` with clean error handling so saved inbox responses stand even if the agent service is offline)
- Modify: `backend/main.py` (register all routes with explicit `operation_id`, one-line docstring, `Annotated` deps, and zero optional inputs:
  - Remove `/api/todos`, `/api/todos/{claim_id}`, `/api/queue-run`, `/api/queue/run`
  - Add `GET /api/payments` (`list_payments`)
  - Add `GET /api/inbox` (`list_inbox_items`)
  - Add `POST /api/claims/{claim_id}/inbox` (`upsert_inbox_item`)
  - Add `POST /api/inbox/{item_id}/respond` (`respond_to_inbox_item`)
  - Update `POST /api/claims/{claim_id}/sign-off` (`sign_off_claim`) to delegate to the inbox approval flow and notify the agent service asynchronously without paying synchronously
  - Update `POST /api/claims/{claim_id}/run` (`run_claim_agent`), add `POST /api/claims/run-selected` (`run_selected_claims`), add `POST /api/claims/run-all` (`run_all_claims`)
  - Add `POST /api/claims/{claim_id}/reset` (`reset_single_claim`), `POST /api/claims/reset-selected` (`reset_selected_claims`), update `POST /api/claims/reset` (`reset_claims`))
- Modify: `backend/tests/test_api.py` (test every new/updated endpoint: idempotent decision & payment, conflicting 409s, over-limit payment block without sign-off, all 4 inbox actions, sign-off persisting even when agent service is unreachable, single/selected/all run dispatch, single/selected/all reset clearing payments/notes/steps/inbox)

### Why This Approach

Separating persistence (backend) from execution (agent service) satisfies `docs/DURABLE.md`: once a handler responds in the Inbox, the response is durably committed in Postgres before the backend notifies the Agent Service asynchronously. If the Agent Service is restarting or temporarily unreachable, the handler's response is never lost and the Agent Service picks it up automatically on startup recovery. Enforcing `claim_id PRIMARY KEY` on `payments` with `ON CONFLICT DO NOTHING` guarantees at the database level that duplicate payouts are structurally impossible.

### Success Criteria

- [x] Every FastAPI route defines an explicit `operation_id`, a one-line docstring, `Annotated` dependency injection, and no optional inputs.
- [x] `POST /api/claims/CLM-1001/decision` repeated with the same payload returns `200`; repeating with a different decision returns `409`.
- [x] `POST /api/claims/CLM-1001/pay` creates one row in `payments`; repeating it with the same amount returns `200` and keeps exactly one row in `payments`; paying `CLM-1003` (`$3,750.00`) before handler approval returns `409`.
- [x] `POST /api/inbox/{item_id}/respond` works for `approve` (sets `signed_off_by`, `signed_off_at`, `handler_note`, `status="in_progress"`, calls agent resume without paying synchronously), `send_back` (reopens claim with note and resumes agent), `reject_decline` (declines claim with `$0.00` and note), and `answer_question` (records answer and resumes agent).
- [x] `POST /api/claims/CLM-1001/reset` resets only `CLM-1001` (clearing its steps, payment, inbox items, and notes) while leaving other claims intact; `POST /api/claims/reset-selected` and `POST /api/claims/reset` work similarly.
- [x] `GET /api/payments` returns the persisted payment ledger rows.
- [x] Command `uv run pytest backend/tests/ -q` passes and `npm run check:python` passes with `>= 80%` coverage.

---

## Phase 3: Hand-Written LangGraph Claim Agent, Checkpointer & HITL Interrupts

### What This Phase Builds

Replaces `create_agent` and completely removes the superhandler (`run_queue`, `QUEUE_AGENT_TOOLS`, `work_claim`, `write_todos`, `get_waiting_claims`, `check_missed_claims`, `pay_claim` tool, `decide_claim` tool) with a hand-written **LangGraph `StateGraph`** in `agent/graph.py` styled after `labs/week2day3.ipynb`, backed by a synchronous checkpointer (`PostgresSaver` on Supabase in `undercover` schema with bounded `ConnectionPool(min_size=1, max_size=4)`, or `SqliteSaver`/`InMemorySaver` in offline tests) and unified Langfuse session tracing across pause/resume.

### Files Affected

- Create: `agent/checkpointer.py` (manage the synchronous LangGraph checkpointer lifecycle: `PostgresSaver` over `psycopg_pool.ConnectionPool(min_size=1, max_size=4, kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row, "options": "-c search_path=undercover"})` when `DATABASE_URL` is set, and local `SqliteSaver` / `InMemorySaver` when unset; expose `get_checkpointer()`, `setup_checkpointer()`, `delete_thread(thread_id)`, `close_checkpointer()`)
- Create: `agent/graph.py` (hand-written `StateGraph(ClaimState)` with:
  - `ClaimState(TypedDict)` (`messages`, `claim_id`, `decision`, `payout`, `policy_section`, `rationale`, `needs_sign_off`, `handler_action`, `handler_id`, `handler_name`, `handler_note`, `pending_question`, `model_calls`)
  - `ClaimDecision(BaseModel)` (`rationale`, `policy_section`, `decision`, `payout`)
  - Nodes: `load_context`, `agent` (model call with retries & 30-call cap), `tools` (error-bounded execution of `calculate_payout`, `qdrant-find`, `read_document_section`, `search_documents`, `list_document_sections`), `ask_human` (idempotently upserts `question` inbox item -> `interrupt(...)` -> appends handler answer `ToolMessage` -> loops back to `agent`), `decide` (structured output -> `POST /api/claims/{claim_id}/decision`), `approval` (idempotently upserts `approval` inbox item -> `interrupt(...)` -> routes via `Command(goto="pay" | "agent" | END)`), `pay` (`POST /api/claims/{claim_id}/pay`)
  - Conditional edges: `after_agent` (`tools` | `ask_human` | `decide`), `after_decide` (`approval` | `pay` | `END`)
  - Compiled with `checkpointer` and invoked with `durability="sync"`)
- Modify: `agent/tools.py` (keep `calculate_payout`, `qdrant_find`, `read_document_section`, `search_documents`, `list_document_sections`, `get_claim`, `get_policy`, `get_customer`, `get_policy_wording`; add `ask_handler(question: str)` tool; remove `pay_claim`, `decide_claim`, `get_waiting_claims`, `write_todos`, `check_missed_claims`, `sync_todo_item`, `resolve_target_claims`, and `create_agent` middleware)
- Modify: `agent/config.py` (remove `queue_model_name` / `queue_reasoning_effort`; add `agent_service_url`, `max_concurrency=25`, `max_model_calls=30`, `database_url`, `database_schema="undercover"`; guard `load_dotenv` so `pytest` never pulls `DATABASE_URL` or live keys)
- Modify: `agent/tracing.py` (ensure a claim's initial run and any post-interrupt resume share the exact same Langfuse `session_id = f"claim-{claim_id}-{thread_id}"`)
- Modify: `agent/main.py` (expose `run_claim(claim_id, thread_id=None, llm=None, checkpointer=None)`, `resume_claim(claim_id, resume_payload, thread_id=None, llm=None, checkpointer=None)`, `recover_claim(claim_id, thread_id=None, llm=None, checkpointer=None)`, and `run_claim_with_metrics(...)`; remove `run_queue`, `work_claim`, `QUEUE_AGENT_TOOLS`)
- Remove: `agent/tests/test_queue_harness.py` (replaced by durable LangGraph + parallel tests)
- Create: `agent/tests/test_graph_durable.py` (stub-model tests covering:
  - Approve `<= $1,000` -> `decide` -> `pay` -> `END` (single payment recorded)
  - Decline / Refer -> `decide` -> `END` (no payment)
  - Approve `> $1,000` -> pauses at `approval` (`interrupt()`) -> resume with `approve` + note -> `pay` once -> `END`
  - Approve `> $1,000` -> pauses at `approval` -> resume with `send_back` + note -> loops back to `agent` with handler note -> revised decision
  - Approve `> $1,000` -> pauses at `approval` -> resume with `reject_decline` + note -> ends declined with `$0.00`
  - Agent invokes `ask_handler(question)` -> pauses at `ask_human` -> resume with `answer_question` -> agent receives answer and completes decision
  - Crash mid-flight (simulated exception/stop after `tools` or `decide`) -> next `recover_claim` resumes from saved checkpoint with same thread, same attempt count, one decision, one payment
  - Genuine error failure -> increments `attempts`, returns to `waiting` on attempt 1, marks `left_for_handler` on attempt 2
  - Max 30 model calls guard forces transition to `decide`)
- Modify: `agent/tests/test_agent.py` & `agent/tests/test_tracing_and_evals.py` (update for the new LangGraph claim agent and unified Langfuse session IDs)

### Why This Approach

Hand-writing the `StateGraph` mirrors `labs/week2day3.ipynb` and gives deterministic control over every boundary: the LLM cannot call `pay_claim` directly, cannot bypass the backend's `$1,000` approval limit, and cannot pay twice. Placing `interrupt()` in dedicated `ask_human` and `approval` nodes with idempotent backend upserts before `interrupt()` prevents duplicate side effects when LangGraph re-executes the interrupted node on resume. Using `Command(goto="agent")` on `send_back` lets the agent naturally incorporate the handler's feedback into its existing message thread without losing prior context or tool outputs.

### Success Criteria

- [x] Superhandler code (`run_queue`, `work_claim`, `QUEUE_AGENT_TOOLS`, `write_todos`, `get_waiting_claims`, `check_missed_claims`) is completely removed.
- [x] `agent/graph.py` builds a compiled LangGraph `StateGraph` with `load_context`, `agent`, `tools`, `ask_human`, `decide`, `approval`, and `pay` nodes, invoked with `durability="sync"`.
- [x] All stub-model tests in `agent/tests/test_graph_durable.py` pass offline with zero network calls, verifying pause/resume for all 4 handler actions, mid-flight crash recovery, attempt counting on errors, max-30-call enforcement, and single-payout idempotency.
- [x] Langfuse tracing tests verify initial execution and post-resume execution use the same session ID `claim-{claim_id}-{thread_id}`.
- [x] Command `npm run check:python` passes `ruff format --check`, `ruff check`, `pyright`, and `pytest` with `>= 80%` coverage.

---

## Phase 4: Parallel Agent Service (25 Workers), Crash Recovery & CLI

### What This Phase Builds

Creates the standalone **Agent Service** (`agent/service.py`, port `8002`) and parallel execution engine (`agent/runner.py`) capable of running up to 25 claim agents concurrently via `ThreadPoolExecutor(max_workers=25)`, with per-claim concurrency locking, automatic startup/CLI crash recovery, checkpoint thread deletion on reset, updated CLI (`uv run -m agent`), updated `agent/evals.py`, and cross-platform `npm run dev` startup.

### Files Affected

- Create: `agent/runner.py` (manages a shared `ThreadPoolExecutor(max_workers=25)`, active-claim lock/registry preventing duplicate concurrent execution of the same `claim_id`, `submit_claims(claim_ids)`, `submit_resume(claim_id, resume_payload)`, `recover_pending_claims()`, `reset_threads(claim_ids)`, and `get_runtime_status()` reporting active worker count and active claim IDs)
- Create: `agent/service.py` (FastAPI app on port `8002` with explicit `operation_id`, one-line docstrings, lifespan initializing checkpointer + scheduling startup recovery, and routes:
  - `GET /health` (`agent_health`) — returns status, active workers, max concurrency
  - `POST /runs` (`start_claim_runs`) — accepts `{ "claim_ids": list[str] }` and dispatches up to 25 concurrently
  - `POST /claims/{claim_id}/resume` (`resume_claim_run`) — accepts handler inbox resume payload and dispatches resume in the worker pool
  - `POST /claims/{claim_id}/reset` (`reset_claim_thread`) — deletes checkpoint thread for `claim_id`
  - `POST /reset` (`reset_all_threads`) — deletes checkpoint threads for provided `claim_ids`
  - `POST /recover` (`recover_claims`) — scans backend for interrupted `in_progress` claims or resolved-but-unpaid approvals and resumes them)
- Modify: `agent/__main__.py` (CLI supporting `--claim CLM-1001`, `--claims CLM-1001,CLM-1002`, `--cap 5`, `--all`, `--concurrency 25`, `--recover`, always running recovery first before picking up waiting claims)
- Modify: `agent/evals.py` (update `run_claim_with_metrics` call to use the new LangGraph Claim Agent with `InMemorySaver` during isolated eval runs, preserving 25-way parallel evaluation)
- Modify: `package.json` (update `npm run dev` to start `backend` on `:8000`, `agent` on `:8002`, and `dashboard` on `:5173` concurrently, passing `.env` cleanly across Linux/macOS/Windows via a small cross-platform runner or `uvicorn --env-file .env`)
- Create: `agent/tests/test_service_and_runner.py` (verify 25-way parallel execution of stub claim agents, per-claim deduplication lock, `/runs`, `/claims/{claim_id}/resume`, `/claims/{claim_id}/reset`, `/recover` resuming a stopped `in_progress` claim and an already-approved claim)

### Why This Approach

Running the Agent Service as a separate FastAPI process on port `8002` matches `docs/DURABLE.md` and decouples long-running LLM work from the backend API. Using `ThreadPoolExecutor(max_workers=25)` with a per-claim active set lets up to 25 claims execute simultaneously (matching the user's requirement and proven on our 75-claim eval harness) while sharing a single bounded `psycopg_pool.ConnectionPool(max_size=4)` for checkpoint writes. Starting `backend`, `agent`, and `dashboard` together via `npm run dev` keeps local development one-command simple and Windows-safe.

### Success Criteria

- [x] `agent/runner.py` executes 25 stub claim agents concurrently in a `ThreadPoolExecutor(max_workers=25)` without race conditions or duplicate runs on the same `claim_id`.
- [x] `POST http://127.0.0.1:8002/health` returns `200` with `{ "status": "ok", "active_workers": 0, "max_concurrency": 25 }`.
- [x] `POST /runs`, `POST /claims/{claim_id}/resume`, `POST /claims/{claim_id}/reset`, and `POST /recover` are covered by unit/API tests in `agent/tests/test_service_and_runner.py`.
- [x] `uv run -m agent --help` and `uv run -m agent --cap 5` work cleanly via CLI and recover interrupted/signed-off claims first.
- [x] `agent/evals.py` tests in `agent/tests/test_tracing_and_evals.py` pass with the new LangGraph agent.
- [x] Command `npm run check:python` passes cleanly with `>= 80%` coverage.

---

## Phase 5: Dashboard Overhaul — Executive Overview, Handler Switcher, Multi-Select Queue & Handler Inbox

### What This Phase Builds

Redesigns the React 19 + TypeScript dashboard (`dashboard/`) following `docs/BRAND.md` (Nordic Obsidian & Precision Daylight, Space Grotesk / Plus Jakarta Sans / Fraunces / Geist Mono, light & dark mode, zero emojis) to provide:
1. **Topbar with Active Handler Switcher** (`Acting as: Dana Whitfield (HND-01)`, persisted in `localStorage`) and navigation tabs: **Overview & Queue**, **Handler Inbox** (with live pending count pill), **Payouts Ledger**, and **Agent Instructions**.
2. **Executive KPI Overview Strip** showing total claims (`75`), completion progress bar, Waiting / In Progress (with active parallel workers count), Pending Inbox Items (clickable jump to Inbox), Decisions breakdown (`Approved` / `Declined` / `Referred`), and Total Paid USD (`Geist Mono`).
3. **Enhanced Multi-Select Claims Queue (`ClaimsQueue.tsx`)** with search input, status filters (`All`, `Waiting`, `In progress`, `Waiting for sign-off`, `Waiting for handler`, `Decided`, `Left for handler`), tier filter (`All`, `Standard`, `Hard`, `Even harder`), row checkboxes + Select All Visible, and batch toolbar (`Run Selected (N)`, `Run Batch` selector `5` / `25` / `All 75`, `Reset Selected (N)`, `Reset All`). Removes `TodoListPanel.tsx` completely.
4. **Handler Inbox (`HandlerInbox.tsx`)** showing all pending and resolved human-in-the-loop items:
   - **Over-Limit Payout Approvals**: displays proposed payout, agent rationale, policy section, customer summary, optional **Handler Note** textarea, and action buttons: **Approve & Pay**, **Send Back to Agent**, and **Decline Claim**.
   - **Agent Questions**: displays the agent's clarification question, claim context, **Handler Answer / Note** textarea, and **Send Answer to Agent** button.
   - Quick link from any inbox item to open the full Claim Detail.
5. **Upgraded Claim Detail (`ClaimDetail.tsx`)** with inline Handler Inbox panel (when this claim has a pending item), **Run / Rerun Agent** and **Reset Claim** buttons, `Paid at` timestamp, `Signed off by`, **Handler Notes & Audit Log**, consulted wording/manual sections, live step-by-step trace, customer story, items, documents, policy, and customer history.
6. **Payouts Ledger (`PayoutsView.tsx`)** showing all single-payment records from `GET /api/payments` (`claim_id`, `amount`, `approved_by_name`, `handler_note`, `paid_at`).
7. **Updated Read-Only Instructions (`InstructionsView.tsx`)** showing only the Claim Agent Instructions (removing Queue Agent Instructions), Policy Wording, and Claims Handling Manual.

### Files Affected

- Remove: `dashboard/src/components/TodoListPanel.tsx`
- Modify: `dashboard/src/types.ts` (update `ClaimStatus` to include `waiting_for_handler`, add `ClaimTier`, `PaymentDetail`, `HandlerInboxItem`, `ClaimNote`, `InboxAction`, `RunAcceptedResponse`; remove `Todo*` and `QueueRunState`)
- Modify: `dashboard/src/api.ts` (add `fetchPayments`, `fetchInboxItems`, `respondToInboxItem`, `triggerSelectedClaims`, `triggerAllClaims`, `resetSingleClaim`, `resetSelectedClaims`; remove `fetchQueueRun` and `triggerQueueRun`)
- Create: `dashboard/src/components/OverviewMetrics.tsx` (KPI overview cards, 75-claim completion progress bar, active worker badge, clickable Inbox alert card, Total Paid USD)
- Create: `dashboard/src/components/HandlerInbox.tsx` (Pending/Resolved tabs, Over-Limit Approval cards with Approve / Send Back / Decline + optional note, Agent Question cards with Answer input, jump-to-claim button)
- Create: `dashboard/src/components/PayoutsView.tsx` (tabular `Geist Mono` payouts ledger with totals and approval metadata)
- Modify: `dashboard/src/components/StatusBadge.tsx` (add `waiting_for_handler`, `tier` badges, inbox kind badges; remove `TodoStatusBadge`)
- Modify: `dashboard/src/components/ClaimsQueue.tsx` (add checkboxes, select-all, search box, tier filter, batch run/reset controls; remove `TodoListPanel`)
- Modify: `dashboard/src/components/ClaimDetail.tsx` (add inline inbox action card, `Reset Claim` button, `Signed off at`, `Handler Notes` audit log)
- Modify: `dashboard/src/components/InstructionsView.tsx` (show Claim Agent Instructions only + Policy Wording + Claims Manual)
- Modify: `dashboard/src/App.tsx` (integrate Topbar handler switcher, 4 navigation tabs, Overview strip, live polling when any claim is `in_progress`, and all handlers)
- Modify: `dashboard/src/styles.css` (add clean Nordic Obsidian & Precision Daylight styles for Overview KPI cards, progress bar, checkboxes, batch action bar, Handler Inbox cards, handler switcher, and Payouts Ledger; keep zero emojis and full light/dark contrast)
- Modify: `dashboard/src/App.test.tsx` (comprehensive Vitest tests covering Overview KPIs, handler switcher, search/tier/status filtering, checkbox multi-select run & reset, single claim reset, Handler Inbox approve / send-back / decline / question-answer flows, Payouts Ledger, and read-only Claim Agent Instructions)

### Why This Approach

Breaking the new UI into focused components (`OverviewMetrics`, `HandlerInbox`, `PayoutsView`, `ClaimsQueue`, `ClaimDetail`) keeps every file well under ESLint's 500-line and complexity-15 limits while giving handlers a clear separation between high-throughput parallel queue monitoring and focused human-in-the-loop Inbox decisions. Persisting the active handler in `localStorage` satisfies unique handler identification without adding premature authentication complexity.

### Success Criteria

- [x] Component tests in `dashboard/src/App.test.tsx` verify:
  - Executive overview renders total claims, progress bar, status counts, pending inbox count, and total paid USD in tabular monospace.
  - Active Handler Switcher updates the acting handler and passes their `handler_id` when responding to Inbox items.
  - Checkbox selection enables `Run Selected (N)` and `Reset Selected (N)`; `Run Batch` dispatches batch runs; `Reset Claim` resets an individual claim.
  - Handler Inbox renders both pending Approval items (Approve & Pay, Send Back to Agent, Decline Claim + optional note) and pending Agent Question items (Answer + Send to Agent), calling `POST /api/inbox/{item_id}/respond`.
  - Payouts Ledger renders payment records from `GET /api/payments`.
  - Agent Instructions tab shows Claim Agent Instructions (no Queue Agent Instructions), Policy Wording, and Claims Handling Manual.
- [x] Zero emojis appear in any source file or rendered DOM, and all interactive controls pass `jsx-a11y-x`.
- [x] Command `npm run check:ts` passes `prettier --check`, `eslint`, `tsc`, and `vitest run --coverage` with `>= 80%` coverage.

---

## Phase 6: End-to-End Verification, Live Supabase & Langfuse Validation, and Documentation

### What This Phase Builds

Updates the Playwright E2E suite to verify the complete 75-claim, multi-select, Handler Inbox, single-payout, and granular reset workflows offline (using SQLite + a lightweight stub Agent Service on port `8003` so tests never touch port `8002` or live LLMs), verifies visual polish in both light and dark modes with `playwright-cli`, runs a capped live validation against Supabase + Langfuse, and updates all product documentation.

### Files Affected

- Create: `e2e/stub_agent_service.mjs` (or Python stub server started by Playwright on port `8003` receiving `/runs`, `/claims/{id}/resume`, `/claims/{id}/reset`, `/reset` and recording received calls so E2E asserts that dashboard Inbox approvals and batch runs reach the Agent Service without calling an LLM or port `8002`)
- Modify: `playwright.config.ts` (configure backend with `UNDERCOVER_AGENT=http://127.0.0.1:8003` and isolated offline SQLite DB + stub agent service on `8003` + dashboard on `5173`)
- Modify: `e2e/health.spec.ts` (verify:
  - Dashboard loads all 75 claims, KPI overview strip, tier filters, and search
  - Checkbox multi-select dispatches `POST /api/claims/run-selected` to the stub Agent Service
  - Single claim reset (`Reset Claim`) and full reset clear steps, notes, inbox items, and payments
  - Over-limit claim (`CLM-1003`, `$3,750.00`) blocks unapproved `POST /api/claims/CLM-1003/pay` (`409`), appears in the Handler Inbox, and switching active handler + approving with a note persists the handler/note and notifies the stub Agent Service on port `8003`
  - Handler Inbox `Send Back to Agent`, `Decline Claim`, and `Answer Question` workflows update status and reach the stub Agent Service
  - Repeat payment with same amount returns `200` with a single row in `GET /api/payments` and Payouts Ledger
  - Read-only Agent Instructions tab shows Claim Agent Instructions only, Policy Wording, and Claims Manual)
- Modify: `docs/SPEC.md`, `docs/TECH_STACK.md`, `docs/PROCESS.md`, `docs/STATUS.md` (update to accurately describe the direct LangGraph Claim Agent, 25-way parallel Agent Service, 75 claims, Supabase Postgres persistence, Handler Inbox, Payouts Ledger, and run/seed/reset commands)

### Why This Approach

Running Playwright against an isolated SQLite backend and a stub Agent Service on port `8003` matches `docs/DURABLE.md` and keeps `npm run check` fast, deterministic, and 100% offline (even with `.env` moved out of the way). A separate capped live verification (5 claims after reseeding Supabase) confirms real Supabase Postgres persistence, connection count limits via the Supabase MCP server, crash-and-resume durability, and unified Langfuse session traces before completing the build.

### Success Criteria

- [x] `npm run check` (`npm run check:python && npm run check:ts && npm run e2e`) passes completely offline (zero Supabase, Langfuse, or OpenRouter network calls).
- [x] Interactive browser verification confirms visual hierarchy, zero table overflow, light and dark mode contrast, active handler switcher, Handler Inbox workflow, and zero browser console or page errors.
- [x] Live Supabase validation (after `npm run seed` and a parallel live run on the default model):
  - Supabase MCP server confirms all tables (including `claims` with 75 rows, `payments`, `handler_inbox_items`, `claim_notes`, `checkpoints`) reside in the `undercover` schema.
  - A claim over `$1,000` (`CLM-1003`, `$3,750.00`) pauses in the Handler Inbox; after approving it as `HND-01`, it transitions through `in_progress` to `decided` / `paid`, recording handler ID, name, note, and timestamp in `payments`.
  - Restarting the Agent Service while a claim is paused in the Inbox preserves state and resumes on the same thread with unchanged attempts and a single decision/payment.
  - `pg_stat_activity` (via Supabase MCP) shows 6 connections (well within the 12-connection target and Supabase's 15-connection limit).
  - Langfuse session grouping uses `claim-{claim_id}-{thread_id}` across pause and resume.
- [x] `docs/SPEC.md`, `docs/TECH_STACK.md`, `docs/PROCESS.md`, and `docs/STATUS.md` are updated and accurate.
