# The claims platform

From the head of claims operations at UnderCover Travel Insurance.

## How claims work today

UnderCover sells travel insurance on three plans: Economy, Premium and First. Our claims handlers work through a queue of 75 claims spanning standard, hard, and complex scenarios. For each claim, a handler reads the customer's story and documents and checks them against the policy, the policy wording, and our claims handling manual. Then they approve the claim with a payout, decline it or refer it. A claim is referred when it needs someone's judgment or more information, as the claims manual explains.

## The UnderCover Claim Agent & Swarm Dispatcher

We want our AI agent, the UnderCover Claim Agent, driven by a deterministic, model-free Swarm Dispatcher (`agent/dispatcher.py`), to work every in-progress and waiting claim (oldest submitted first) with up to `N` claim agents concurrently (`1` to `25`, defaulting to `3`). Each claim runs with durable state that survives restarts, resumes mid-flight claims as the same attempt, retries rate limits and timeouts cleanly without double decisions or double payouts, and waits cleanly for handlers whenever human input is required. For each claim the Claim Agent should:

- read the claim, the customer's policy and claim history, deterministic pre-checks, the policy wording, the claims manual, and external facts from our knowledge base
- ask a handler a clarification question in the Handler Inbox if a genuine ambiguity arises
- work out the exact payout using UnderCover's deterministic payout tool when it approves
- approve, decline or refer the claim and explain the decision in two or three sentences, along with the relevant section of the policy
- record OpenRouter token usage, model cost (`usage.cost`), and active work time (excluding any wait for a handler's sign-off) per model call and per claim
- pause in the Handler Inbox when an approved payout exceeds $1,000, and resume immediately when a handler responds (approving and issuing payment, re-evaluating with handler feedback if sent back, or closing declined)

Our goal is to handle claims straight through, as accurately as our handlers do, while never losing progress or paying a claim twice.

## What the team needs to see

- An executive overview of all 75 operational claims: completion progress, active parallel workers (up to 25), pending Handler Inbox count, decision mix, total USD paid, and aggregated telemetry (total/avg/max LLM cost, total tokens, and avg/max active claim work time).
- The searchable, filterable 75-claim queue (by status and difficulty tier) with a concurrency selector `N` (`1..25`, default `3`), `Start Dispatch` (refusing overlapping runs with clear feedback and showing offline status if the Agent Service is down), plus checkboxes to run or reset individual claims, selected groups, or batches.
- A live **Dispatch Run Panel** displaying each claim in the active or most recent dispatch, run cost and time totals (total/avg/max cost, wall-clock vs. sum-of-claims time), and a deterministic database-built summary (approved, declined, referred, pending sign-offs, left for handler, and still in progress).
- A **Scoreboard** page where handlers launch isolated evaluations (`N` from `1` to `25`) on labelled sets (`eval`, `held_out`, `harder`, `even_harder`, full 25 or 5 `tiny` claims), compare runs newest-first across `decision_accuracy`, `accuracy`, `cost_of_mistakes`, `straight_through`, model cost per claim, time per claim, and total run time, spot misses beside handler decisions, and open read-only evaluation copy pages (with full story, steps, and telemetry, and no sign-off form).
- A dedicated Handler Inbox where uniquely identified handlers can review over-limit payout approvals (Approve & Pay, Send Back to Agent, or Decline Claim with optional notes) and answer clarification questions from the Claim Agent.
- A single-payout Ledger backed by Supabase Postgres showing every payment, who authorized it, any handler note, and when it was paid.
- Each claim in full, with the agent's decision, its reasons, **Execution & Cost Telemetry** (per-claim total/avg/max cost, tokens, active work time excluding human waits, and per-call breakdown), handler notes and audit history, the sections of the policy wording and claims manual it read, and step-by-step live activity.
- The Claim Agent's instructions, policy wording, and claims handling manual, read only.

## Rules

- A payout over $1,000 needs a handler's sign-off. The agent can approve such a claim, but the payment waits until a handler signs off. The system must block the payment until then, even if the agent tries to pay.
- No claim is ever paid twice; payouts are enforced by a single-payout ledger keyed on `claim_id`.
- Decisions follow the policy wording and the claims manual (`data/claims_manual.md`).
- Our handlers' own decisions on these claims are in `data/evals/`. We use them to check the agent's work. The agent must never see them.
- Amounts are in US dollars.

## Our records

Everything is seeded from `data/` into Supabase Postgres (in the `undercover` schema) and local SQLite in offline tests: all 75 operational claims (`claims.json`, `evals/harder/claims.json`, `evals/even_harder/claims.json`), 100 policies, 99 customers, 3 plans and 3 add-ons, 5 named handlers, company settings, the policy wording, and the claims manual. Labelled evaluation templates (`eval`, `held_out`, `harder`, `even_harder`) and handler answer keys are seeded into isolated tables (`eval_claim_templates`, `eval_answer_keys`) used strictly by the backend evaluation scorer and never readable by claim operations or the agent. Per-claim and aggregated telemetry (`claim_model_calls`, `claim_work_segments`, `agent_runs`, `agent_run_claims`) are persisted alongside operational claims. `data/security/` is never loaded.

## Not for now

- No authentication / sign-in (handlers identify themselves via the topbar Active Handler Switcher).
- No real external bank transfers.
- No outbound messages to customers.
