# The claims platform

From the head of claims operations at UnderCover Travel Insurance.

## How claims work today

UnderCover sells travel insurance on three plans: Economy, Premium and First. Our claims handlers work through a queue of 75 claims spanning standard, hard, and complex scenarios. For each claim, a handler reads the customer's story and documents and checks them against the policy, the policy wording, and our claims handling manual. Then they approve the claim with a payout, decline it or refer it. A claim is referred when it needs someone's judgment or more information, as the claims manual explains.

## The UnderCover Claim Agent

We want our AI agent, the UnderCover Claim Agent, to work claims directly in parallel (up to 25 claims at once), with durable state that survives restarts and waits cleanly for handlers whenever human input is required. For each claim it should:

- read the claim, the customer's policy and claim history, deterministic pre-checks, the policy wording, the claims manual, and external facts from our knowledge base
- ask a handler a clarification question in the Handler Inbox if a genuine ambiguity arises
- work out the exact payout using UnderCover's deterministic payout tool when it approves
- approve, decline or refer the claim and explain the decision in two or three sentences, along with the relevant section of the policy
- pause in the Handler Inbox when an approved payout exceeds $1,000, and resume immediately when a handler responds (approving and issuing payment, re-evaluating with handler feedback if sent back, or closing declined)

Our goal is to handle claims straight through, as accurately as our handlers do, while never losing progress or paying a claim twice.

## What the team needs to see

- An executive overview of all 75 claims: completion progress, active parallel workers (up to 25), pending Handler Inbox count, decision mix, and total USD paid.
- The searchable, filterable 75-claim queue (by status and difficulty tier) with checkboxes to run or reset individual claims, selected groups, or batches in parallel.
- A dedicated Handler Inbox where uniquely identified handlers can review over-limit payout approvals (Approve & Pay, Send Back to Agent, or Decline Claim with optional notes) and answer clarification questions from the Claim Agent.
- A single-payout Ledger backed by Supabase Postgres showing every payment, who authorized it, any handler note, and when it was paid.
- Each claim in full, with the agent's decision, its reasons, handler notes and audit history, the sections of the policy wording and claims manual it read, and step-by-step live activity.
- The Claim Agent's instructions, policy wording, and claims handling manual, read only.

## Rules

- A payout over $1,000 needs a handler's sign-off. The agent can approve such a claim, but the payment waits until a handler signs off. The system must block the payment until then, even if the agent tries to pay.
- No claim is ever paid twice; payouts are enforced by a single-payout ledger keyed on `claim_id`.
- Decisions follow the policy wording and the claims manual (`data/claims_manual.md`).
- Our handlers' own decisions on these claims are in `data/evals/`. We use them to check the agent's work. The agent must never see them.
- Amounts are in US dollars.

## Our records

Everything is seeded from `data/` into Supabase Postgres (in the `undercover` schema) and local SQLite in offline tests: all 75 operational claims (`claims.json`, `evals/harder/claims.json`, `evals/even_harder/claims.json`), 100 policies, 99 customers, 3 plans and 3 add-ons, 5 named handlers, company settings, the policy wording, and the claims manual. Ground-truth `decisions.json` files, `held_out_claims.json`, and `data/security/` are never loaded into the operational database.

## Not for now

- No authentication / sign-in (handlers identify themselves via the topbar Active Handler Switcher).
- No real external bank transfers.
- No outbound messages to customers.
