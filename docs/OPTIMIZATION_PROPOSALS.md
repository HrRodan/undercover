# UnderCover Agent Optimization Proposals

Date: 2026-11-28
Model baseline: `openai/gpt-6-luna` (`reasoning_effort="low"`)
Reference evaluation: `docs/EVAL_COMBINED_50.md` (`combined-50-claims`, 50 claims: 25 easy + 25 hard)

## Measured Baseline Summary (v3 Optimized Harness)

- **Full Accuracy (decision + payout within $1):** 80.0% (40/50) — Easy 84.0%, Hard 76.0%
- **Decision Accuracy:** 82.0% (41/50) | **Cohen's Kappa:** 0.687
- **Matched Approval Payout Accuracy:** 96.0% exact (24/25, MAE $0.85, 100% `calculate_payout` usage)
- **Straight-Through Rate:** 78.0% (Handler benchmark: 76.0%)
- **Total Cost of Mistakes:** $5,157.35 (avg $103.15/claim)
- **Langfuse LLM Cost (all 50 claims):** $0.04295 (avg $0.00086/claim, 255 generations, avg 5.1 turns/claim)
- **Average Latency:** 12.42s/claim (avg 8.29s LLM generation time; 50 claims parallel in ~76s)

Key observation: LLM inference costs are below $0.001 per claim, whereas a single misclassified claim costs up to $1,500. The highest-leverage improvements move deterministic rules from the LLM into code, remove ambiguity from the wording, and eliminate redundant round-trips while keeping `openai/gpt-6-luna` (`low`).

---

## 1. Accuracy & Mistake Cost Reduction

### 1.1 Fix Ambiguous Scuba Threshold in Short Policy Wording (Priority 1)

- **Observed issue (`CLM-1217`, -$1,500 wrongful decline):** `data/policy_wording_short_optimized.md` states `scuba below 10m`, which `gpt-6-luna` (`low`) interpreted as `< 10m` and declined a 9m shallow dive. The full contract (`data/policy_wording.md`) states `scuba diving deeper than 10 meters`.
- **Change:** Replace `scuba below 10m` with `scuba diving deeper than 10m (10m or shallower is covered without the add-on)`.
- **Expected impact:** Eliminates a deterministic wording-induced wrongful decline (-$1,500) at zero latency or token cost.

### 1.2 Move Deterministic Policy & Manual Checks into Backend Code (Priority 2)

The deterministic payout tool (`POST /api/payout/calculate`) raised matched-approval payout accuracy to 96.0% ($0.85 MAE). Applying the same "business logic in code" principle addresses three additional recurring error classes:

1. **Repeat-claim & duplicate-claim pre-checks (`CLM-1125` -$100, `CLM-1116` -$320):**
   - Compute deterministically in the backend (attached to customer/claim context):
     - `claims_in_last_12_months`: exact count of prior claims (including declined and open claims per Manual §9) within 12 months of `submitted_on`, plus boolean `triggers_siu_repeat_rule` (`>= 2` prior claims so current claim is 3rd+).
     - `same_incident_date_prior_claims`: list of prior claims sharing the same `incident_date` or `claim_type` + amount (flags possible duplicate submissions under Manual §8).
2. **Date & filing-window pre-checks (`CLM-1219` -$1,500, `CLM-1221`):**
   - Pre-compute `days_to_file = submitted_on - incident_date` (`<= 90` days), `incident_within_trip_dates` (`departs_on <= incident_date <= returns_on`), and surface `policy.purchased_on` prominently for known-event date comparisons.
3. **Line-item completeness guard inside `calculate_payout` (`CLM-1207` -$21.35):**
   - Add an optional `claim_id` / `excluded_items: list[str]` check to `calculate_payout` so the backend verifies that every item from `claim.items` is either mapped into `lines` or explicitly named in `excluded_items`. If an item is accidentally dropped (e.g., `$49.99` power bank or `$21.35` toiletries), the tool immediately returns a warning listing the omitted item(s).

### 1.3 Structured Pre-Decision Checklist Fields in `decide_claim` (Priority 3)

- **Observed issue (`CLM-1108` -$66, `CLM-1219` -$1,500, `CLM-1224` -$1,500):** Reordering `reason` before `decision` eliminated the self-contradiction bug on `CLM-1209` (-$1,500). Extending this pattern with concise verification fields before `decision` forces `gpt-6-luna` (`low`) to explicitly verify the four highest-cost failure modes in the same tool call (zero extra turns):
  - `required_docs_verified`: confirms whether required docs (and delay cause on Trip Delay carrier notes) are present
  - `timing_and_deadlines_verified`: confirms 24h police report window, waiting period, trip dates, and known-event announcement dates vs. `purchased_on`
  - `document_conflicts_found`: confirms whether police/carrier item lists, dates, or amounts contradict the claim story

---

## 2. Latency & Token Cost Reduction (Target: 5.1 -> 2-3 Turns, ~12s -> ~5s)

### 2.1 Single Context Bundle Call Instead of Multi-Turn Data Gathering (Priority 2)

- **Observed bottleneck:** Every claim spends Turns 1 and 2 (~3-4s) solely gathering data (`get_claim` -> parallel `get_policy` + `get_customer` + `read_document_section`).
- **Change:** Expose `GET /api/claims/{claim_id}/context` (or pre-load the bundle into the subagent's initial prompt via the harness) returning `claim`, `policy`, `customer`, and deterministic `prechecks` in one step.
- **Expected impact:** Removes 1-2 full LLM round-trips (~3-4s latency and ~25-35% fewer input tokens).

### 2.2 Static Prompt-Cached Policy Wording (Priority 3)

- **Observed bottleneck:** `policy_wording_short_optimized.md` is only ~5.8 KB (~1,300 tokens), yet the agent still executes 4-6 `read_document_section` tool calls per claim and still occasionally omits a relevant section.
- **Change:** Place the short policy wording statically in the system prompt so OpenRouter/OpenAI prompt caching reuses it across all claims (~90% cache-read discount). Keep `read_document_section` for `claims_manual` lookups (or record consulted sections via a `sections_read` parameter on `decide_claim` so dashboard auditability remains intact).
- **Expected impact:** Eliminates 4-6 tool calls per claim, guarantees 100% visibility of `Add-ons` and `Never covered`, and cuts per-claim cost by another ~30-40%.

### 2.3 Eliminate the Final One-Line Summary LLM Turn (Priority 4)

- **Observed bottleneck:** After `decide_claim` (and `pay_claim` for payouts <= $1,000), the agent performs one extra LLM generation purely to emit a one-line text reply (`CLM-1218: approve ($4,427.95)`), adding ~1.5-2s and ~5,000-10,000 cached input tokens per claim.
- **Change:** Stop the agent loop deterministically after `decide_claim` (and automatic `pay_claim` when `decision == "approve"` and `0 < payout <= 1000`), constructing the one-line summary directly from the recorded decision in Python.
- **Expected impact:** Saves 1 full LLM turn (~1.5-2s and ~20% tokens) on every claim with zero accuracy risk.

---

## 3. Evaluation Hygiene

- **Multi-run evaluation (`N=2` or `N=3`):** Add `--runs N` to `agent/evals.py` to average metrics across repeated runs and separate true improvements from `gpt-6-luna` (`low`) run-to-run variance.
- **Keep `combined-50-claims` as the regression benchmark:** Compare every change side by side in Langfuse against run `v3-optimized-combined-50-20261128-220210` across both `easy` (`held_out`) and `hard` (`harder`) tiers.

---

## Recommended Implementation Order

| Priority | Optimization | Target Impact |
| :---: | :--- | :--- |
| 1 | Fix `scuba below 10m` -> `deeper than 10m` in `policy_wording_short_optimized.md` | -$1,500 mistake cost immediately |
| 2 | Deterministic pre-checks (repeat/duplicate claims, dates/windows, `calculate_payout` item completeness) | +6-10 pp accuracy, lower mistake cost |
| 3 | Structured pre-decision verification fields in `decide_claim` | Catch 24h police deadline, carrier cause, item-list conflicts |
| 4 | Context bundle + prompt-cached wording + eliminate final summary turn | 5.1 -> 2-3 turns, latency ~12s -> ~5s, LLM cost -40% to -50% |
| 5 | Add `--runs N` multi-run averaging to `agent/evals.py` | Stable Langfuse A/B comparisons |
