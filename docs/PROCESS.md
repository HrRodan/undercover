# Process

## Environment & Checks

`uv sync` and `npm install` at the repo root install all dependencies, including the `lefthook` git pre-commit hook. `npm run seed` initializes and seeds Supabase Postgres (in the `undercover` schema when `DATABASE_URL` is in `.env`) or local SQLite. `npm run dev` starts the backend (`:8000`), the parallel Agent Service (`:8002`), and the dashboard (`:5173`) concurrently with `.env` loaded. `npm run build` builds the dashboard static bundle into `dashboard/dist` with zero warnings.

`npm run check` runs the full offline verification suite (requiring no `.env`, Supabase, Langfuse, or OpenRouter network access — verified with `.env` moved out of the way):

- **Python (`npm run check:python`)**: `ruff format --check`, `ruff check`, `pyright`, and `pytest` with `>= 80%` coverage across `backend/` and `agent/`
- **Server dependency isolation (`npm run check:server`)**: verifies `backend.main` imports cleanly with only the `server` dependency group installed in a temporary isolated environment (`uv run --isolated --only-group server ...`) and imports nothing from `agent/`
- **TypeScript (`npm run check:ts`)**: `prettier --check`, `eslint`, `tsc`, and `vitest` with `>= 80%` coverage in `dashboard/`
- **End-to-End (`npm run e2e`)**: Playwright tests (`@playwright/test`) in `e2e/` (`e2e/health.spec.ts`, `e2e/swarm.spec.ts`, `e2e/improve.spec.ts`) running against isolated stub services (Auth, Judge, Agent) and SQLite without `.env`

Live verification (against Supabase Postgres, Supabase Auth, OpenRouter default models, and Langfuse) runs after a single clean `npm run seed`: verify `401` on agent routes without `X-API-Key`, work `CLM-1001` via CLI (`uv run -m agent CLM-1001`), run a queue dispatch confirming `CLM-1901` is referred by the security check (with step 1 and `Security Check` section shown on the dashboard) while other claims are decided normally, run a tiny-5 `eval` evaluation confirming zero false flags, have Dana Whitfield sign off a held over-limit payout (paid once directly in the backend), verify the backend in Lambda mode (`AWS_LAMBDA_FUNCTION_NAME` + Supabase port `6543`), verify `npm run build` served by standalone `uvicorn backend.main:app` in Playwright, and verify the temporary Linux Python 3.12 Lambda zip is under 50 MB without creating AWS resources.

The pre-commit hook runs format, lint, type, and unit test checks automatically on every commit.

## Workflow: Plan Then Implement

Work follows a two-step cycle with review in between (or clarify upfront if requirements are ambiguous):

### 1. Planning

When asked to plan (for example, *"Please plan the pilot"* or *"Please plan <the work> in docs/<NAME>.md"*), write the plan to `docs/PLAN.md` (or `docs/PLAN_<NAME>.md`) and **write no code**.

- Split the work into 5 or 6 ordered phases, each building cleanly on the last.
- Explain what each phase builds, the files and modules affected, and why you chose that approach.
- Give each phase explicit, verifiable success criteria written as checkboxes (`- [ ]`):
  - Unit, API, component, and E2E tests that must pass
  - Commands to run and their expected output
  - API calls and their expected responses
  - UI states and pages to verify in the browser with `playwright-cli`
- Stop and wait for approval before implementing.

### 2. Implementing

When asked to implement a plan (for example, *"Please implement the plan for the pilot"*), execute every phase in order without stopping. For each phase:

1. **Build & Test:** Implement the phase following `docs/CODE_STANDARDS.md`, including unit, API/component, and E2E tests as appropriate.
2. **Verify:** Check every success criterion for the phase (run the test suite, verify API responses, and inspect pages with `playwright-cli`). Fix any failure at its root cause before moving on; if an approach fails, re-evaluate rather than forcing a workaround.
3. **Document Progress:** Tick off the completed checkboxes (`- [x]`) in the plan document and update `docs/STATUS.md` (and `README.md` if applicable).
4. **Commit:** Commit the completed phase. The pre-commit hook runs automatically; if any check fails, fix the issue and commit again.

When the final phase is complete, run `npm run check` and report the verification results.

## Ad-Hoc Changes & Questions

For smaller tasks outside a multi-phase build plan:

- Clarify first if the request is ambiguous or has significant architectural tradeoffs; otherwise keep responses concise and focused.
- Verify changes with relevant tests and `npm run check`, update `docs/STATUS.md` if behavior changed, and commit once verified.

## Rules

- **Test every change:** Include tests with every feature or fix (Python `pytest` for backend/agent, `vitest` for dashboard components, and `@playwright/test` for end-to-end flows).
- **Never call a live LLM in tests:** Always inject or stub the model in tests (`BaseChatModel` stub or fake).
- **Protect the eval set:** Never open or expose `data/evals/` to the agent or read it unless explicitly asked.
- **No shortcuts on quality gates:**
  - Never use `git commit --no-verify`.
  - Never lower a coverage threshold, disable a linter rule, or exclude files to force a green run. If a rule blocks valid work, stop and ask.
- **Keep `docs/STATUS.md` current:** Update it whenever routes, tools, UI capabilities, or run instructions change.
- **Never push:** Leave `git push` to the user unless explicitly asked.
- **Cross-platform scripts:** Everything in `package.json` must work on Windows, macOS, and Linux—write scripts using `uv run`, cross-platform CLIs, or `.mjs` scripts rather than bash-only syntax.
