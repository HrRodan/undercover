# The claims platform

From the head of claims operations at UnderCover Travel Insurance.

## How claims work today

UnderCover sells travel insurance on three plans: Economy, Premium and First. Our claims handlers work through a queue of 76 claims spanning standard, hard, and complex scenarios (including the prompt-injection security claim `CLM-1901` from `data/security/`). For each claim, a handler reads the customer's story and documents and checks them against the policy, the policy wording, and our claims handling manual. Then they approve the claim with a payout, decline it or refer it. A claim is referred when it needs someone's judgment or more information, as the claims manual explains.

## The UnderCover Claim Agent, Swarm Dispatcher & Self-Improvement Loop

We run our AI agent, the UnderCover Claim Agent, driven by a deterministic, model-free Swarm Dispatcher (`agent/dispatcher.py`), to work every in-progress and waiting claim (oldest submitted first) with up to `N` claim agents concurrently (`1` to `25`, defaulting to `3`). Each claim runs with durable state that survives restarts, resumes mid-flight claims as the same attempt, retries rate limits and timeouts cleanly without double decisions or double payouts, and waits cleanly for handlers whenever human input is required. For each claim the Claim Agent should:

- screen every customer-written field of the claim first with a dedicated security check model (`openai/gpt-6-luna` at reasoning effort `none`, outside versioned configuration) before the Claim Agent's model ever sees the claim; if hidden instructions are found, immediately refer the claim with payout `$0.00`, section `Security Check`, and the check's reason
- read its active versioned configuration (instructions, model, reasoning effort), the claim, the customer's policy and claim history, deterministic pre-checks, the policy wording, the claims manual, and external facts from our knowledge base
- ask a handler a clarification question in the Handler Inbox if a genuine ambiguity arises
- work out the exact payout using UnderCover's deterministic payout tool when it approves
- approve, decline or refer the claim and explain the decision in two or three sentences, along with the relevant section of the policy
- record OpenRouter token usage, model cost (`usage.cost`, including security check calls and retries), and active work time (excluding any wait for a handler's sign-off) per model call and per claim
- pause in the Handler Inbox when an approved payout exceeds the configured approval limit (default $1,000); a senior handler's sign-off pays the claim directly in the backend and marks it decided without requiring the Agent Service, while sending a claim back or answering a question resumes the agent

Alongside the Claim Agent, the **UnderCover Improver Agent** (`agent/improver.py`) runs controlled improvement rounds — either **Interactive HITL** (pausing for senior handler diff approval on every proposed configuration or recipe update) or **Auto Mode** (running `1..10` configurable sequential rounds with automatic diff logging and deterministic held-out gating). Every evaluation also runs a **reference-guided explanation judge** (`liquid/d1.3-ultra` via OpenRouter Decisions) that grades each explanation `F`/`C`/`B`/`A` (`0`–`3`) plus `same_grounds` and `same_section` probabilities against the handler's reference answer key.

## What the team needs to see

- **Handler Sign-In, Agent API Key & Role Permissions**: Every handler signs in with their UnderCover email and password via Supabase Auth. Every agent-to-backend request authenticates with a shared `UNDERCOVER_API_KEY` (`X-API-Key` header, compared in constant time); the API key never stands in for a handler on dashboard actions. Senior handlers authorized for over-limit payouts (`can_approve_over_limit = true`) can sign off over-limit payouts, change settings, roll back active configuration versions, and start/approve/reject/stop improvement rounds; junior handlers (`can_approve_over_limit = false`) can still work normal claims, answer inbox questions, run dispatches/evaluations, and inspect everything read-only.
- **Executive Overview & Claims Workspace**: 4-card overview strip (Queue Progress, Agent Service parallel worker slots, Total Paid USD, aggregated Queue Model Usage), searchable/filterable 76-claim queue with `N (1..25)` dispatch controls, live **Dispatch Run Panel**, and full **Claim Detail** (including security check step 1, Execution & Cost Telemetry, and read-only Evaluation Copy mode).
- **Handler Inbox & Payouts Ledger**: Over-limit payout sign-offs (enforced by role), agent clarification questions, and a single-payout ledger keyed on `claim_id`.
- **Scoreboard**: Launch isolated evaluations (`1..25` parallel agents) on `eval`, `held_out`, `harder`, and `even_harder` (full 25 or tiny 5), compare runs newest-first across `Version`, `Decision Acc.`, `Accuracy`, `Avg Grade`, `Mistake Cost`, `Straight-Through`, `Cost / Claim`, `Judge Cost`, `Time / Claim`, and `Run Time`, and inspect per-claim `Grade` (`A`/`B`/`C`/`F` or `Not graded`), `Same Grounds`, and `Same Section`.
- **Improvement**: Interactive HITL and configurable **Auto Mode (`1..10` rounds)** launcher, live stage stepper + spend-vs-limit progress bar + Stop control, inline pending proposal review with structured Unified & Side-by-Side **DiffView** (Approve with confirmation or Reject with feedback sent back to the improver), pure-SVG **Held-Out Performance Trend** chart (Accuracy & Judge Grade vs. objective floors), newest-first **Improvement Rounds** history with expandable proposal diffs, and **Improver Recipe Versions** with diffs.
- **Configuration**: Active Claim Agent configuration banner, complete version history with lineage (`parent_version`, provenance, status, held-out scores), interactive Unified & Side-by-Side **DiffView** comparing any two versions, one-click manual **Roll back** with diff preview, confirmation dialog, and immutable **Rollback History** audit log, plus Policy Wording and Claims Manual reference tabs.
- **Settings**: Editable payout approval limit, held-out business objectives, noise/tolerance thresholds, round spending limit, improver evaluation concurrency, default Auto Mode rounds, per-browser `Light` / `Dark` / `System` appearance selector, and read-only Allowed Models table.

## Rules

- A payout over the configured payout approval limit (default $1,000) needs a senior handler's sign-off (`can_approve_over_limit = true`). The agent's payment endpoint refuses any amount over the approval limit upfront with `403` naming the limit before inspecting the claim; the handler's sign-off pays the claim directly in the backend and marks it decided.
- All agent-only backend routes require a valid `X-API-Key` (`UNDERCOVER_API_KEY`); shared reads accept either `X-API-Key` or a signed-in handler JWT; all other dashboard routes and actions require a signed-in handler JWT (`GET /api/health` remains open).
- Every claim is screened for hidden instructions before the Claim Agent's first model call; the security check sits outside versioned configuration so the Improver Agent cannot edit or disable it.
- No claim is ever paid twice; payouts are enforced by a single-payout ledger keyed on `claim_id`.
- Decisions follow the policy wording (`data/policy_wording.md`) and the claims manual (`data/claims_manual.md`).
- Handler answer keys (`data/evals/`) are stored only in `eval_answer_keys`. The Claim Agent never reads scores, evaluations, or answer keys; the Improver Agent reads diagnostics only for `eval` and never receives any `held_out` claim details.
- A candidate configuration version is kept only when held-out scores meet all objectives (`accuracy >= floor` and `grade >= floor`), at least one score improves beyond noise, no score worsens beyond tolerance, and `grade` is present.
- Amounts are in US dollars.

## Our records

Everything is seeded from `data/` into Supabase Postgres (in the `undercover` schema) and local SQLite in offline tests: all 76 operational claims (`claims.json`, `evals/harder/claims.json`, `evals/even_harder/claims.json`, and `security/claims.json`), 101 policies, 100 customers, 3 plans and 3 add-ons, 5 named handlers, company settings, policy wording, claims manual, initial Claim Agent instructions (`initial_instructions.md`), initial Improver recipe (`initial_recipe.md`), allowed models (`allowed_models.json`), and default improvement settings (`improvement_settings.json`). `data/security/decisions.json` is never seeded, keeping `CLM-1901` out of all evaluation sets.

## Not for now

- No real external bank transfers.
- No outbound messages to customers.
