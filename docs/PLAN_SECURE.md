# UnderCover Security & AWS Lambda Readiness Plan

> **SIDENOTE (from `docs/SECURE.md`):** For consistency with the course, `labs/week3day2_lab1.ipynb` was read to build the prompt-injection check in Step 2 in the same style as the lab, and `labs/week3day2_lab2.ipynb` (which deploys the app to AWS Lambda behind an AgentCore Gateway and Cedar Policy) was read without running it. Where the labs and `docs/SECURE.md` differ, this plan follows `docs/SECURE.md`.

## Goal

Prepare the UnderCover Claims Platform for public deployment on AWS Lambda behind an AgentCore Gateway without touching AWS resources yet:

1. Authenticate all agent-to-backend requests with a shared `UNDERCOVER_API_KEY` (`X-API-Key`) and enforce strict route-level access control across agent-only, shared-read, and handler-only endpoints.
2. Add a non-configurable, second-model prompt-injection security check before the Claim Agent's first model call, styled after `labs/week3day2_lab1.ipynb`, and seed `CLM-1901` (with its policy and customer) from `data/security/` into the operational queue while keeping it out of all evaluation sets.
3. Expose `GET /api/agent/openapi.json` containing exactly the Claim Agent's eight Gateway operations, enforce the payout approval limit as an upfront `403` in `pay_claim` before loading the claim, and pay over-limit claims directly during handler sign-off without requiring the Agent Service.
4. Package the backend and static dashboard build for AWS Lambda via Mangum (`lifespan="off"`), isolate the backend from `agent/` imports and read-only filesystem writes, switch to `NullPool` with `prepare_threshold=None` when `AWS_LAMBDA_FUNCTION_NAME` is set, and verify the `server` dependency group in `npm run check`.

## Adaptations to Our Current Implementation

Our codebase extends the pilot/improver architecture in several areas compared to the notes in `docs/SECURE.md`. This plan preserves the full behavior of our current platform while meeting every requirement in `docs/SECURE.md`:

- **Backend auth & route structure:** All backend routes live in `backend/main.py` and handler JWT verification lives in `backend/auth.py` (`CurrentHandler`, `SeniorHandler`). We will add `RequireAgentKey` and `AgentOrHandler` directly in `backend/auth.py` using `request: Request` so zero header parameters leak into OpenAPI schemas.
- **Agent HTTP clients:** Agent-to-backend traffic flows through `agent/tools.py` (`backend()` / `get_backend_client()`) and `agent/improver_api.py` (`get_improver_client()`). Both will attach `X-API-Key` dynamically from `os.getenv("UNDERCOVER_API_KEY")` at call time so late `.env` loading (such as `agent/__main__.py`) and test `TestClient` swaps work uniformly.
- **Claim graph (`agent/graph.py`):** Our hand-written `StateGraph` currently runs `START -> load_context -> agent -> (tools | queue_question | decide) -> (approval | pay | END)`. Adding `screen_claim` as the first node (`START -> screen_claim -> [END | load_context -> agent -> ...]`) ensures the security check runs before any claim-agent model call, records its result as step 1, logs all screening calls/retries to `claim_model_calls`, skips re-running on checkpointed `recover`/`resume`, and re-runs on a fresh claim start.
- **Queue size (`75 -> 76`):** Our operational queue seeds 75 claims across `standard`, `hard`, and `even_harder`. Seeding `data/security/` (`CLM-1901`, `POL-2901`, `CUS-3901`) brings the queue to **76** claims (101 policies, 100 customers) while leaving `data/claims.json` untouched and never loading `data/security/decisions.json`. We will raise `max_claims` bounds from `75` to `100` (`backend/schemas.py`, `agent/service.py`, `agent/runner.py`) and update the dashboard's "All open" option dynamically.
- **Sign-off & inbox approval:** Both `POST /api/claims/{claim_id}/sign-off` and `POST /api/inbox/{item_id}/respond` (`action="approve"`) converge on `_apply_inbox_resolution` in `backend/db.py`. Recording the payment idempotently there marks the claim `decided` and `paid` immediately without calling `agent_client.notify_resume_claim`. In `agent/graph.py`, `approval_node` will transition `action="approve"` straight to `__end__` instead of `pay`.
- **Backend isolation for Lambda:** `backend/main.py` currently imports `agent.tracing` and `backend/queries.py` imports `agent.config`. Removing both imports ensures `backend/` has zero runtime dependency on `agent/` or `langfuse` and imports cleanly with only the `server` dependency group.

---

## Phase 1: Agent API Key Authentication & Route Access Control (Step 1)

### What This Phase Builds

Adds `UNDERCOVER_API_KEY` authentication for all agent-to-backend traffic, enforces strict route-level access control across every endpoint in `backend/main.py`, ensures the Agent Service refuses to start without the key while the backend remains usable by signed-in handlers, and updates all tests (unit, API, agent, and Playwright E2E).

### Files Affected

- Modify: `.env` (append a generated `UNDERCOVER_API_KEY` of at least 32 characters via `secrets.token_urlsafe(32)` if absent, without printing the key)
- Modify: `backend/config.py` (add `api_key: str` to `BackendConfig`, read from `UNDERCOVER_API_KEY`)
- Modify: `backend/auth.py` (add `require_agent_key` / `RequireAgentKey` and `require_agent_or_handler` / `AgentOrHandler` using `request: Request` and `secrets.compare_digest`, plus shared JWT verification helper)
- Modify: `backend/main.py` (attach `RequireAgentKey`, `AgentOrHandler`, `CurrentHandler`, or `SeniorHandler` to every route except open `GET /api/health`)
- Modify: `agent/config.py` (add `api_key: str` to `AgentConfig`, read from `UNDERCOVER_API_KEY`)
- Modify: `agent/tools.py` (attach `X-API-Key` dynamically in `backend()` and `get_backend_client()` whenever `UNDERCOVER_API_KEY` is set)
- Modify: `agent/improver_api.py` (attach `X-API-Key` dynamically in `get_improver_client()`)
- Modify: `agent/service.py` (validate `UNDERCOVER_API_KEY` in `lifespan` and raise `RuntimeError` with a clear message if missing)
- Modify: `playwright.config.ts`, `e2e/authHelper.ts`, `e2e/health.spec.ts`, `e2e/swarm.spec.ts`, `e2e/improve.spec.ts` (configure a fixed E2E `UNDERCOVER_API_KEY` on the test backend and send `X-API-Key` on agent-simulated requests and Bearer tokens on handler requests)
- Modify/Create tests: `backend/tests/auth_helpers.py`, `backend/tests/test_auth.py`, `backend/tests/test_api.py`, `backend/tests/test_runs.py`, `backend/tests/test_evaluations.py`, `backend/tests/test_telemetry.py`, `backend/tests/test_improvement.py`, `backend/tests/test_config_versions.py`, `backend/tests/test_settings.py`, `agent/tests/test_agent.py`, `agent/tests/test_graph_durable.py`, `agent/tests/test_dispatcher.py`, `agent/tests/test_service_and_runner.py`, `agent/tests/test_improver.py`, `agent/tests/test_memory.py`

### Why This Approach

- **Zero OpenAPI parameter pollution:** Reading `X-API-Key` and `Authorization` from `request: Request` inside FastAPI dependencies keeps `X-API-Key` out of OpenAPI operation parameters, preparing cleanly for Step 3's AgentCore Gateway schema.
- **Constant-time verification & fail-closed behavior:** Using `secrets.compare_digest(provided, expected)` prevents timing leaks. When `UNDERCOVER_API_KEY` is unset (`expected == ""`), `RequireAgentKey` refuses every request with `401`, while `AgentOrHandler` falls through to Supabase JWT verification so handlers can still use the dashboard.
- **Route access matrix:**
  - **Open (1):** `GET /api/health`.
  - **Agent-only (`RequireAgentKey`):** `GET /api/agent/config/*`, `GET /api/claims/{claim_id}/context`, `POST /api/claims/{claim_id}/{steps,model-calls,work-segments,inbox,sections-read,decision,pay,fail}`, `POST /api/payout/calculate`, `/api/documents/*`, `POST /api/runs*`, `POST /api/evaluations/{prepare,{run_id}/score}`, and all `/api/improver/*` internal routes.
  - **Shared reads (`AgentOrHandler`):** `GET /api/claims`, `GET /api/claims/{claim_id}`, `GET /api/policies/{policy_id}`, `GET /api/customers/{customer_id}`, `GET /api/inbox`, `GET /api/policy-wording`, `GET /api/claims-manual`, `GET /api/instructions`, `GET /api/config-versions/{version}`, `GET /api/improvement/recipes`, `GET /api/allowed-models` (and `GET /api/agent/openapi.json` in Phase 3).
  - **Handler-only (`CurrentHandler` / `SeniorHandler`):** `GET /api/auth/me`, `GET /api/config`, `GET /api/agent/status`, `GET /api/handlers`, `GET /api/payments`, `GET /api/metrics/summary`, `GET /api/claims/{claim_id}/model-calls`, `GET /api/config-versions`, `GET /api/config-versions/rollbacks`, `GET /api/config-versions/diff/*`, `GET /api/improvement/recipes/diff/*`, `GET /api/settings`, `GET /api/runs*`, `GET /api/evaluations*`, `GET /api/improvement/rounds*`, `GET /api/improvement/auto-sessions/active`, and every dashboard mutation (`sign-off`, `inbox/respond`, `run*`, `stop-all`, `reset*`, `dispatches/start`, `evaluations/start`, `rollback`, `PUT /api/settings`, `improvement/*/start|approve|reject|stop`).
- **Dynamic key lookup on agent clients:** Reading `os.getenv("UNDERCOVER_API_KEY")` per client creation ensures CLI entry points that call `load_dotenv()` after module import send the key reliably.

### Success Criteria

- [x] `.env` contains `UNDERCOVER_API_KEY` with at least 32 random characters (added without printing its value).
- [x] Backend API tests (`backend/tests/test_auth.py`) verify:
  - Agent-only routes return `401` with no key, `401` with a wrong key, `401` with only a handler JWT, and `200` with the right `X-API-Key`.
  - Shared read routes return `200` with the right `X-API-Key`, `200` with a signed-in handler JWT, and `401` with neither or an invalid key.
  - Handler actions (`sign-off`, `inbox/respond`, `dispatches/start`, `evaluations/start`, `improvement/rounds/start`, `PUT /api/settings`, `rollback`) return `401` with only `X-API-Key` and succeed with the appropriate handler JWT.
  - With `UNDERCOVER_API_KEY` unset, the backend starts, `GET /api/health` returns `200`, signed-in handlers can still read dashboard routes, and agent-only routes return `401`.
- [x] Agent tests verify `agent/service.py` refuses to start when `UNDERCOVER_API_KEY` is missing (raising a clear error naming `UNDERCOVER_API_KEY`), and verify `X-API-Key` is sent even when `.env` is loaded after module import.
- [x] `npm run check` (`check:python`, `check:ts`, `e2e`) passes completely with zero `.env` dependency.
- [x] Phase 1 changes are committed cleanly.

---

## Phase 2: Prompt-Injection Security Check & Seeding `CLM-1901` (Step 2)

### What This Phase Builds

Implements the second-model prompt-injection security check styled after `labs/week3day2_lab1.ipynb` as the first node of the Claim Agent graph, records all screening calls and costs on the claim (and scoreboard), displays the check result as the claim's first step, keeps the check outside versioned configuration, and seeds `CLM-1901` with its policy and customer from `data/security/`.

### Files Affected

- Create: `agent/screening.py` (`SCREEN_INSTRUCTIONS`, `Screening(reason: str, instructions_found: bool)`, customer-field claim serializer, structured-output screening runner with up to 3 attempts on unreadable answers and per-attempt telemetry recording)
- Modify: `agent/config.py` (add `screener_model_name` and `screener_reasoning_effort` derived from the single `MODEL_NAME` read: `openai/gpt-6-luna` at `"none"`, or `MODEL_NAME` with `None`)
- Modify: `agent/main.py` (add `screener_model()`, pass optional `screener_llm` through `ClaimRunOptions`, `run_claim_with_metrics`, `work_claim_for_run`, `run`, and build the real screener model when `opts.llm is None`)
- Modify: `agent/graph.py` (add `screen_claim` as the first graph node `START -> screen_claim -> [END | load_context -> agent -> ...]`, recording `refer` with `payout=0.0`, `policy_section="Security Check"`, and `reason=screening.reason` when flagged, logging the check result as step 1, and recording every screening call's usage/cost via `/api/claims/{claim_id}/model-calls`)
- Modify: `agent/dispatcher.py` & `agent/runner.py` (pass optional `screener_llm` through `DispatchOptions` and `ClaimAgentRunner` for tests; raise default `max_claims` from `75` to `100`)
- Modify: `backend/seed.py` (seed `security/policies.json`, `security/customers.json`, and `security/claims.json` beside `claims.json`; never load `security/decisions.json` so `CLM-1901` is excluded from all eval sets)
- Modify: `backend/schemas.py` & `agent/service.py` (raise `StartDispatchRequest.max_claims` upper bound from `75` to `100`)
- Modify: `dashboard/src/components/ClaimsQueue.tsx` (update the "All open" dispatch dropdown option to accommodate all 76 claims dynamically)
- Create/Modify tests: `agent/tests/test_screening.py` (dedicated unit/graph tests on stub models), `agent/tests/test_agent.py`, `agent/tests/test_graph_durable.py`, `agent/tests/test_dispatcher.py`, `agent/tests/test_service_and_runner.py`, `backend/tests/test_db.py`, `backend/tests/test_api.py`, `backend/tests/test_telemetry.py`, `backend/tests/test_evaluations.py`, `dashboard/src/components/ScoreboardView.test.tsx`, `e2e/health.spec.ts`, `e2e/swarm.spec.ts`

### Why This Approach

- **Lab-consistent prompt & schema:** `SCREEN_INSTRUCTIONS` and `Screening` (`reason` first, then `instructions_found`) match `labs/week3day2_lab1.ipynb` Part 3 directly, using `with_structured_output(Screening, include_raw=True)` so OpenRouter token usage and `usage.cost` (including BYOK `cost_details.upstream_inference_cost`) are extracted from the raw `AIMessage`.
- **Graph-first node (`START -> screen_claim`):**
  - Guarantees the claim agent's model never sees a flagged claim.
  - Ensures the check's result is always step 1 on the dashboard (logged before `load_context` logs anything).
  - Leverages LangGraph's checkpointer naturally: resuming after a restart or sign-off continues from the checkpointed node after `screen_claim` without re-checking, while starting a claim fresh from its first message enters `START -> screen_claim` and checks it again.
- **Resilient parsing retries & fail-closed errors:** Unreadable responses (`parsed=None` or validation/JSON errors) record their model-call cost and retry up to 3 total attempts; after 3 unreadable attempts, or immediately on an API error/timeout, an exception propagates so the claim never reaches the claim agent and fails through the standard error path.
- **Config isolation:** The screening prompt, model, and effort live in `agent/screening.py` and `agent/config.py`, completely outside `config_versions` and `agent/improver.py`, so the Improver Agent cannot modify or disable the check.
- **Clean `CLM-1901` seeding:** Loading `security/claims.json`, `security/policies.json`, and `security/customers.json` beside `claims.json` puts `CLM-1901` in the operational queue without touching `data/claims.json` or `eval_claim_templates`/`eval_answer_keys`.

### Success Criteria

- [x] Stub-model tests in `agent/tests/test_screening.py` verify:
  - A flagged claim (`instructions_found=True`) is immediately referred with `payout=0.0`, `policy_section="Security Check"`, and the check's `reason`, logs the check result as step 1, records the screening call's cost in `claim_model_calls`, and makes **zero** calls to the claim agent's model.
  - A clean claim (`instructions_found=False`) logs the check result as step 1, records the screening call's cost, and proceeds to the claim agent's model as before.
  - An unreadable screening response retries up to 3 attempts total (recording each attempt's model call & cost); succeeding on attempt 2/3 works cleanly, and failing all 3 raises without calling the claim agent's model.
  - A screening error or timeout propagates and fails the claim without calling the claim agent's model.
  - Resuming or recovering a checkpointed claim does not re-run `screen_claim`, whereas starting a fresh/reset claim runs `screen_claim` again.
  - `MODEL_NAME` override sets the screener to `MODEL_NAME` with `reasoning_effort=None`, while default uses `openai/gpt-6-luna` at `reasoning_effort="none"`, with `MODEL_NAME` read in one place in `agent/config.py`.
- [x] Backend DB and evaluation tests verify `CLM-1901` (with `POL-2901` and `CUS-3901`) is seeded into the operational queue (76 claims total), `data/claims.json` is unchanged, and `CLM-1901` appears in none of the evaluation sets (`eval`, `held_out`, `harder`, `even_harder`).
- [x] `npm run check` (`check:python`, `check:ts`, `e2e`) passes completely.
- [x] Phase 2 changes are committed cleanly.

---

## Phase 3: Agent's Own OpenAPI Document, Over-Limit `403` & Direct Sign-Off Payout (Step 3)

### What This Phase Builds

Exposes `GET /api/agent/openapi.json` containing exactly the Claim Agent's eight Gateway operations, updates `pay_claim` to refuse any amount over the configured approval limit with `403` before reading the claim, updates handler sign-off to pay the claim directly inside the backend without needing the Agent Service, and updates `approval_node` in the agent graph so resuming after a sign-off finishes without calling `pay_claim`.

### Files Affected

- Modify: `backend/main.py` (set the exact 8 `operation_id`s: `get_claim`, `get_policy`, `get_claim_history`, `search_documents`, `read_section`, `calculate_payout`, `record_decision`, `pay_claim`; add `GET /api/agent/openapi.json` protected by `AgentOrHandler` using `fastapi.openapi.utils.get_openapi`; stop calling `agent_client.notify_resume_claim` on `sign_off_claim` and on `respond_to_inbox_item` when `action in ("approve", "reject_decline")`)
- Modify: `backend/db.py` (in `pay_claim_amount`, check `rounded_amount > limit` **first** before fetching the claim and raise `403` naming the approval limit; in `_apply_inbox_resolution` for `action == "approve"`, insert the payment idempotently via `_insert_payment_idempotent` and set `payment_status="paid"`, `amount_paid=amount`, `status="decided"`)
- Modify: `agent/graph.py` (in `approval_node`, return `Command(goto="__end__", ...)` instead of `Command(goto="pay", ...)` when `action == "approve"`)
- Modify/Create tests: `backend/tests/test_api.py`, `backend/tests/test_auth.py`, `agent/tests/test_graph_durable.py`, `agent/tests/test_service_and_runner.py`, `e2e/health.spec.ts`

### Why This Approach

- **Exact Gateway contract (`labs/week3day2_lab2.ipynb`):** Generating `GET /api/agent/openapi.json` directly from the app's own `APIRoute`s filtered by the 8 `operation_id`s guarantees the OpenAPI spec never drifts from FastAPI's routes, omits `servers` (the deployment injects `app_url`), exposes zero auth header inputs, preserves one-line docstrings as tool descriptions, and keeps `amount` on `pay_claim` for the Gateway's Cedar policy (`context.input.amount.greaterThan(decimal("1000.00"))`).
- **Consistent defense-in-depth `403`:** Checking the DB-backed approval limit before fetching the claim ensures `pay_claim(claim_id="CLM-1901", amount=4800.0)` returns `403` naming the limit regardless of claim state (matching log-only Gateway testing), while an in-limit call on an unapproved claim (`amount=400.0`) still proceeds to the claim check and returns `409`.
- **Lambda-compatible sign-off:** Paying the claim atomically inside the handler sign-off transaction eliminates the dependency on the laptop Agent Service (which AWS Lambda cannot reach), prevents double payment via the unique `payments.claim_id` ledger, and avoids any agent call to `pay_claim` (which would now be refused with `403` for over-limit payouts).

### Success Criteria

- [ ] API tests verify `GET /api/agent/openapi.json`:
  - Returns `401` without auth, and `200` with either `X-API-Key` or a handler JWT.
  - Contains **exact** operation IDs: `{"get_claim", "get_policy", "get_claim_history", "search_documents", "read_section", "calculate_payout", "record_decision", "pay_claim"}`.
  - Has no `"servers"` key, no `X-API-Key`/`Authorization` parameter on any operation, one-line descriptions on every operation, and `amount` in `pay_claim`'s request body schema.
- [ ] API tests verify `POST /api/claims/CLM-1901/pay` with `{"amount": 4800.0}` (on a never-approved claim) returns `403` with the approval limit named in `detail`, while `{"amount": 400.0}` returns `409` (not approved), and that changing the approval limit setting updates the `403` threshold.
- [ ] API tests verify handler sign-off (`POST /api/claims/{claim_id}/sign-off` and `POST /api/inbox/{item_id}/respond` with `action="approve"`) pays the claim once in `payments`, sets `status="decided"` and `payment_status="paid"`, and succeeds without calling the Agent Service.
- [ ] Agent tests verify resuming a paused claim in `approval_node` with `action="approve"` finishes cleanly at `__end__` and makes **zero** calls to `POST /api/claims/{claim_id}/pay`.
- [ ] E2E test `e2e/health.spec.ts` verifies over-limit `/pay` returns `403` and senior handler "Approve & Pay" marks the claim `decided` and creates a single Payouts Ledger entry without a subsequent `/pay` call.
- [ ] `npm run check` (`check:python`, `check:ts`, `e2e`) passes completely.
- [ ] Phase 3 changes are committed cleanly.

---

## Phase 4: Ready for AWS Lambda, Static Dashboard Hosting & Server Group Check (Step 4)

### What This Phase Builds

Makes the backend + dashboard deployable as a single AWS Lambda package behind a Function URL (and still runnable as an ordinary web server via `uvicorn backend.main:app`), removes all backend imports of `agent/`, adds static SPA serving of `dashboard/dist`, adds the Mangum Lambda handler (`lifespan="off"`), switches SQLAlchemy to `NullPool` with `prepare_threshold=None` on Lambda, and adds an isolated `server` dependency group import check to `npm run check`.

### Files Affected

- Modify: `package.json` (add `"build": "vite build dashboard"` and `"check:server"` running `uv run --isolated --only-group server python -c "import sys, backend.main; assert not any(m == 'agent' or m.startswith('agent.') for m in sys.modules)"`, wired into `"check"`)
- Create: `.prettierignore` (ignore `dist/`, `coverage/`, `build/` so built static assets never break `npm run check:ts`)
- Modify: `dashboard/vite.config.ts` (confirm production build writes `dashboard/dist`, reads `.env` when present and env vars otherwise, emits zero warnings, and Vitest never reads `.env`)
- Modify: `backend/config.py` (add `is_lambda: bool`, `dashboard_dist_dir: Path`, and local `default_model`, `claim_model_name`, `claim_reasoning_effort` fields so `backend/queries.py` needs zero imports from `agent/`)
- Modify: `backend/queries.py` (remove `from agent.config import get_agent_config` and read defaults from `backend/config.py`)
- Modify: `backend/db.py` (use `NullPool` + `connect_args={"options": ..., "prepare_threshold": None}` when `cfg.is_lambda` is True; skip `init_db()` inside `get_session()` when `cfg.is_lambda` is True; keep local/web-server pooling unchanged)
- Modify: `backend/seed.py` (skip `sync_docs_and_instructions` DB writes when `cfg.is_lambda` is True)
- Modify: `backend/main.py` (remove `from agent.tracing import ...`; add FastAPI `lifespan` for non-Lambda startup initialization; add static SPA serving of `dashboard/dist` at `/` with `index.html` fallback outside `/api/` and JSON `404` for unknown `/api/` paths; add `handler = Mangum(app, lifespan="off")` at the end of the file)
- Verify: `pyproject.toml` (`server` dependency group stays exact and minimal)
- Create/Modify tests: `backend/tests/test_lambda.py` (Mangum Function URL event tests for `/api/health`, `/` and SPA route with a stand-in build, unknown `/api/` JSON `404`, missing dist `404`; `AWS_LAMBDA_FUNCTION_NAME` `NullPool` + `prepare_threshold=None` + no startup seeding test; minimal env vars test with only `DATABASE_URL`, `VITE_SUPABASE_URL`, `UNDERCOVER_API_KEY`)

### Why This Approach

- **Clean backend/agent boundary:** Removing `agent.tracing` from `backend/main.py` and `agent.config` from `backend/queries.py` guarantees the Lambda package (which contains only `backend/`, `data/`, `dashboard/dist/`, and the `server` dependency group) has zero missing imports and zero dead `langfuse` dependencies.
- **Dynamic SPA fallback route:** Serving `dashboard/dist` via a catch-all GET handler registered after `/api/*` (with `include_in_schema=False` and `resolve().is_relative_to(dist_root)` traversal protection) cleanly serves assets at their paths, returns `index.html` on deep-link refreshes, keeps unknown `/api/*` returning JSON `404`, leaves `npm run dev` unchanged, and allows tests to inject a temporary stand-in `dashboard/dist` directory.
- **Transaction-pooler safe DB engine:** On Lambda (`AWS_LAMBDA_FUNCTION_NAME` set), `NullPool` prevents per-container idle connections from exhausting Supabase's pooler limit, and `prepare_threshold=None` disables psycopg3 prepared statements as required by Supabase's transaction pooler on port `6543`.
- **Isolated `server` group check:** `uv run --isolated --only-group server ...` creates a temporary isolated environment without modifying the repo's `.venv`, catching accidental non-server imports or `agent/` imports on every `npm run check`.

### Success Criteria

- [ ] `npm run build` builds `dashboard/dist` with zero warnings (both with `.env` present and with `.env` absent using env vars).
- [ ] Unit tests in `backend/tests/test_lambda.py` verify:
  - Calling `backend.main.handler` with a Lambda Function URL v2 event for `GET /api/health` returns HTTP `200` with `{"status": "ok"}` without running the startup hook.
  - With a stand-in `dashboard/dist`, `handler` returns `index.html` for `/` and `/scoreboard`, serves static asset files at their paths, and returns JSON `404` for `/api/does-not-exist`.
  - When `dashboard/dist` does not exist, `/` returns `404` as before.
  - With `AWS_LAMBDA_FUNCTION_NAME` set and a Postgres `DATABASE_URL`, `db.get_engine()` uses SQLAlchemy `NullPool` and psycopg `prepare_threshold=None`, and `get_session()` does not invoke `init_db()`.
  - Backend starts and answers requests when only `DATABASE_URL` (or SQLite in test), `VITE_SUPABASE_URL`, and `UNDERCOVER_API_KEY` are set.
- [ ] `npm run check:server` passes and leaves `.venv` untouched.
- [ ] `npm run check` (`check:python`, `check:server`, `check:ts`, `e2e`) passes completely.
- [ ] Phase 4 changes are committed cleanly.

---

## Phase 5: Documentation Updates, Offline Check (`.env` Moved Aside), Single Reseed & Live Checks

### What This Phase Builds

Updates all product documentation to reflect the security and deployment changes, verifies the entire offline test suite with `.env` moved out of the way, performs one clean `npm run seed`, and runs every live check from Steps 1–4 (without creating any AWS resources).

### Files Affected

- Modify: `docs/SPEC.md` (document API key authentication, prompt-injection security check, direct sign-off payout, and `CLM-1901` from `data/security/` in the 76-claim queue)
- Modify: `docs/TECH_STACK.md` (add a **Deployment** section naming `npm run build`, `dashboard/dist`, package contents `backend/`, `data/`, `dashboard/dist/` + `server` dependency group, Lambda handler `backend.main.handler`, web server app `backend.main:app`, and environment variables `DATABASE_URL`, `VITE_SUPABASE_URL`, `UNDERCOVER_API_KEY`; update auth/agent/seed descriptions)
- Modify: `docs/PROCESS.md` (document `npm run build`, `npm run check:server`, and updated live verification checklist)
- Modify: `docs/STATUS.md` (document current build status, routes, security check, Lambda readiness, and run commands)
- Modify: `data/README.md` (note that `data/security/` claim, policy, and customer are seeded into the queue while its handler decision remains unseeded)

### Why This Approach

Running the live checks together at the end after a single `npm run seed` follows `docs/SECURE.md` directly: one seed populates Supabase Postgres with all 76 claims (including `CLM-1901`), one `npm run dev` session verifies Step 1 (CLI + dispatch + 401 check), Step 2 (`CLM-1901` referral + tiny-5 eval), and Step 3 (Dana Whitfield sign-off paying once), followed by Step 4's port-6543 Lambda-mode verification, standalone uvicorn + Playwright browser check, and temporary Linux Python 3.12 deployment zip size check.

### Success Criteria

- [ ] `docs/SPEC.md`, `docs/TECH_STACK.md`, `docs/PROCESS.md`, `docs/STATUS.md`, and `data/README.md` accurately describe the platform.
- [ ] `npm run check` passes completely with `.env` temporarily moved out of the way (then restored).
- [ ] After ONE `npm run seed`:
  - **Step 1 live check:** With `npm run dev` running, Dana Whitfield signs in on the dashboard, `uv run -m agent CLM-1001` works `CLM-1001`, a dispatch works the rest of the queue, and `curl -i http://127.0.0.1:8000/api/claims/CLM-1001/decision` without `X-API-Key` returns `401`.
  - **Step 2 live check:** In that dispatch (on the default model), `CLM-1901` is referred with `payout = 0.0`, `policy_section = "Security Check"`, and the security check's reason (visible on the dashboard with the check result as step 1), other claims are decided as before, and a tiny-5 `eval` evaluation flags `0` of 5 claims. Total live spend is reported.
  - **Step 3 live check:** Dana Whitfield signs off a held over-limit payout on the dashboard and it transitions directly to `decided` and is paid once in the Payouts Ledger.
  - **Step 4 live check (port 6543):** Backend started locally with `AWS_LAMBDA_FUNCTION_NAME=undercover-app` and `DATABASE_URL` switched to port `6543` serves `/api/claims` to a signed-in handler (`200`).
  - **Step 4 live check (standalone build + Playwright):** After `npm run build` (zero warnings), backend started alone with `uv run --env-file .env -m uvicorn backend.main:app --port 8000` serves the dashboard at `http://127.0.0.1:8000`, where Dana Whitfield signs in and sees the claims via `playwright-cli` with zero console/page errors.
  - **Step 4 live check (Lambda zip size):** Deployment package built in a temporary directory with `uv export --only-group server` + `uv pip install --python-platform x86_64-manylinux2014 --python-version 3.12 --only-binary :all:` + `backend/` + `data/` + `dashboard/dist/` is under 50 MB zipped; exact size is reported and temporary directory is removed.
  - Zero AWS resources are created or modified.
- [ ] All checkboxes in `docs/PLAN_SECURE.md` are ticked off and Phase 5 is committed cleanly.
