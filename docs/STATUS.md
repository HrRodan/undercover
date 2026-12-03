# Status

## What's built

UnderCover Travel Insurance now runs as a **durable, 25-way parallel LangGraph + Supabase Postgres claims platform** (completing `docs/PLAN_DURABLE.md`):

- **Backend (`backend/`)**:
  - FastAPI application backed by SQLAlchemy 2.x ORM (`backend/config.py`, `backend/models.py`, `backend/schemas.py`, `backend/seed.py`, `backend/seed_db.py`, `backend/documents.py`, `backend/payout.py`, `backend/prechecks.py`, `backend/queries.py`, `backend/db.py`, `backend/agent_client.py`, `backend/main.py`).
  - Uses **Supabase Postgres** (`psycopg` v3, schema `undercover`, `pool_size=4, max_overflow=0`) when `DATABASE_URL` is set (`npm run dev`, `npm run seed`), and local SQLite when unset (`pytest`, `npm run e2e`) so tests need zero network access.
  - Idempotently seeds all **75 operational claims** (`claims.json` [25 Standard], `evals/harder/claims.json` [25 Hard], `evals/even_harder/claims.json` [25 Even Harder]), **100 policies**, **99 customers**, **3 plans & 3 add-ons**, **5 named handlers** (`HND-01`..`HND-05`), company settings, policy wording (`policy_wording.md`), claims manual (`claims_manual.md`), and read-only Claim Agent instructions. Never reads any `decisions.json` file or `data/security/`.
  - Persistent single-payout ledger (`payments` with `claim_id PRIMARY KEY` and `ON CONFLICT DO NOTHING`), persistent Handler Inbox (`handler_inbox_items`), and handler notes audit history (`claim_notes`).
  - Routes (every route has an explicit `operation_id`, one-line docstring, `Annotated` deps, and no optional inputs):
    - `GET /api/health` (`health`)
    - `GET /api/config` (`get_config`)
    - `GET /api/agent/status` (`get_agent_status`)
    - `GET /api/claims` (`list_claims`)
    - `GET /api/claims/{claim_id}` (`get_claim`)
    - `GET /api/claims/{claim_id}/context` (`get_claim_context`)
    - `GET /api/policies/{policy_id}` (`get_policy`)
    - `GET /api/customers/{customer_id}` (`get_customer`)
    - `GET /api/handlers` (`list_handlers`)
    - `GET /api/payments` (`list_payments`)
    - `GET /api/inbox` (`list_inbox_items`)
    - `POST /api/claims/{claim_id}/inbox` (`upsert_inbox_item`)
    - `POST /api/inbox/{item_id}/respond` (`respond_to_inbox_item`) — handles `approve`, `send_back`, `reject_decline`, and `answer_question`, persists handler ID/name/timestamp/note, and notifies the Agent Service asynchronously
    - `GET /api/policy-wording` (`get_policy_wording`), `GET /api/claims-manual` (`get_claims_manual`)
    - `GET /api/documents/{doc_name}/sections` (`list_document_sections`), `GET /api/documents/{doc_name}/sections/{section_id}` (`get_document_section`), `POST /api/documents/search` (`search_document_sections`)
    - `POST /api/claims/{claim_id}/sections-read` (`record_claim_section_read`)
    - `GET /api/instructions` (`get_instructions`)
    - `POST /api/claims/{claim_id}/steps` (`record_claim_step`)
    - `POST /api/payout/calculate` (`calculate_payout`)
    - `POST /api/claims/{claim_id}/decision` (`decide_claim`) — idempotent on identical repeat, `409` on conflicting decision, returns `needs_sign_off` from `company.json`
    - `POST /api/claims/{claim_id}/pay` (`pay_claim`) — idempotent single payout backed by `payments` table, blocks unapproved over-limit payouts (`409`)
    - `POST /api/claims/{claim_id}/fail` (`fail_claim`) — 1st failure resets to `waiting`, 2nd escalates to `left_for_handler`
    - `POST /api/claims/{claim_id}/sign-off` (`sign_off_claim`)
    - `POST /api/claims/{claim_id}/run` (`run_claim_agent`), `POST /api/claims/run-selected` (`run_selected_claims`), `POST /api/claims/run-all` (`run_all_claims`)
    - `POST /api/claims/{claim_id}/reset` (`reset_single_claim`), `POST /api/claims/reset-selected` (`reset_selected_claims`), `POST /api/claims/reset` (`reset_claims`) — clears steps, notes, inbox items, payments, and LangGraph checkpoints
- **Durable LangGraph Claim Agent & Parallel Agent Service (`agent/`)**:
  - Superhandler (`run_queue` / queue LLM) completely removed. Every claim runs directly in a hand-written **LangGraph `StateGraph`** (`agent/graph.py`): `load_context -> agent <-> (tools | queue_question -> ask_human) -> decide -> (approval | pay | END)`.
  - Synchronous `PostgresSaver` (`agent/checkpointer.py`) over a bounded `psycopg_pool.ConnectionPool` (`max_size=4`, schema `undercover`) with `durability="sync"`, falling back to `InMemorySaver` in offline tests.
  - Tools: `calculate_payout`, read-only `qdrant-find` (`agent/memory.py`), document section lookup/search, and `ask_handler` (pauses in the Handler Inbox via `interrupt()`). No `pay_claim` LLM tool — payment is strictly controlled by the graph's `pay` node and backend guardrails.
  - Standalone FastAPI **Agent Service** (`agent/service.py`, default `http://127.0.0.1:8002`) backed by `ClaimAgentRunner` (`agent/runner.py`) with `ThreadPoolExecutor(max_workers=25)`, per-claim concurrency locks, checkpoint thread reset, and automatic startup/CLI recovery of crashed or offline-answered claims.
  - Unified Langfuse session tracing (`agent/tracing.py`, session `claim-{claim_id}-{thread_id}`) linking pre-pause and post-resume traces, plus the 75-claim Langfuse evaluation harness (`agent/evals.py`).
- **Dashboard (`dashboard/`)**:
  - React 19, Vite, TypeScript, and vanilla CSS following `docs/BRAND.md` (Nordic Obsidian & Precision Daylight, light & dark mode, zero emojis).
  - Topbar with persistent **Active Handler Switcher** (`localStorage`) and 4 tabs: **Claims Workspace**, **Handler Inbox** (with live pending badge), **Payouts Ledger**, and **Agent Instructions**.
  - **Executive Overview Strip** showing 75-claim progress bar, active parallel workers (`N / 25`), clickable Handler Inbox alert, decision mix, and Total Paid USD.
  - **Multi-Select Claims Queue** with search, tier & status filters, row checkboxes, `Run Selected`, `Run Batch` (`5` / `10` / `25` / `All 75`), `Reset Selected`, and `Reset All`.
  - **Handler Inbox** & inline **Claim Detail** controls supporting **Approve & Pay**, **Send Back to Agent**, **Decline Claim** (with optional note), and **Send Answer to Agent**, plus individual **Reset Claim**, handler audit history, and read-only Claim Agent Instructions.
- **End-to-End Tests (`e2e/`)**:
  - Playwright E2E suite (`e2e/health.spec.ts`) running offline against SQLite and a stub Agent Service on port `8003` (`e2e/stub_agent_service.py`).

## How to run it

- Install dependencies: `uv sync` and `npm install`
- Initialize and seed Supabase Postgres (or local SQLite if `DATABASE_URL` is unset): `npm run seed`
- Start backend (`:8000`), parallel Agent Service (`:8002`), and dashboard (`:5173`): `npm run dev`
- Run claims directly from CLI (with automatic recovery first):
  - Single claim: `uv run --env-file .env -m agent --claim CLM-1001`
  - Specific group: `uv run --env-file .env -m agent --claims CLM-1001,CLM-1003`
  - Parallel batch capped at 5: `uv run --env-file .env -m agent --cap 5 --concurrency 25`
  - Recover only: `uv run --env-file .env -m agent --recover-only`
- Reset database from scratch: `npm run db:reset` (or reset individual / selected / all claims in the dashboard)
- Seed persistent local Qdrant memory once: `uv run -m agent.memory`
- Run full offline verification suite: `npm run check` (`npm run check:python && npm run check:ts && npm run e2e`)
