# UnderCover Evaluation Report: v5-qdrant-mcp-even-harder-25

## Configuration

- **Run name:** `v5-qdrant-mcp-even-harder-25-20261201-200954`
- **Langfuse session ID:** `eval-v5-qdrant-mcp-even-harder-25-20261201-200954`
- **Langfuse dataset:** `even-harder-claims` (25 claims)
- **Model:** `openai/gpt-6-luna` (`reasoning_effort=low`)
- **Policy wording:** `policy_wording_short_optimized.md`
- **Claims manual:** `claims_manual.md`
- **Payout calculation tool:** enabled (`POST /api/payout/calculate`)
- **Langfuse run URL:** https://cloud.langfuse.com/project/cmwe0n7c300yiad0e4q27mi20/datasets/cmx53t2vw01yuad0dfa85yp3r/runs/6013fb2d-46c5-448c-9743-7e09d0b4bd70

## Headline Metrics

| Metric | Value | Notes |
| :--- | ---: | :--- |
| Full Accuracy (decision + payout within $1) | 84.0% | 21/25 claims |
| Decision Accuracy (confusion diagonal) | 96.0% | 24/25 claims |
| Cohen's Kappa | 0.920 | Chance-adjusted agreement with handlers |
| Approval Precision | 100.0% | Handler approved / Agent approved |
| Approval Recall | 94.1% | Agent approved / Handler approved |
| Approval F1 | 0.970 | Harmonic mean of precision and recall |
| Straight-Through Rate | 88.0% | Handler benchmark: 92.0% |
| Total Cost of Mistakes | $971.00 | Average $38.84 per claim |
| Matched Approval Payout MAE | $57.56 | Exact (<= $1): 81.2% |
| Payout Tool Usage (on approvals) | 100.0% | Share of agent approvals calling `calculate_payout` |
| Found Fact (RAG Recall) | 100.0% | 19/19 claims needing external facts |
| Total LLM Cost | $0.0000 | Total tokens: 664,421 |
| Average Latency per Claim | 13.52s | End-to-end subagent wall-clock time |

## Confusion Matrix

| Handler \ Agent | approve | decline | refer | Total |
| :--- | ---: | ---: | ---: | ---: |
| **approve** | 16 | 0 | 1 | 17 |
| **decline** | 0 | 6 | 0 | 6 |
| **refer** | 0 | 0 | 2 | 2 |
| **Total** | 16 | 6 | 3 | 25 |

## Mistake Breakdown

| Category | Claims | Mistake Cost (USD) |
| :--- | ---: | ---: |
| Exact match (decision + payout within $1) | 21 | $0.00 |
| Wrong payout on matched approval | 3 | $921.00 |
| Wrongful decline ($1,500 penalty each) | 0 | $0.00 |
| Wrongful payment (cost = amount paid) | 0 | $0.00 |
| Needless referral ($50 penalty each) | 1 | $50.00 |

## Per-Claim Results

| Claim | Type | Handler | Agent | Handler Payout | Agent Payout | Outcome | Mistake Cost | Payout Tool | LLM Cost |
| :--- | :--- | :--- | :--- | ---: | ---: | :--- | ---: | :---: | ---: |
| CLM-1301 | trip_cancellation | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1302 | trip_cancellation | approve | approve | $2,473.00 | $1,789.00 | wrong_payout | $684.00 | yes | $0.0000 |
| CLM-1303 | trip_delay | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1304 | trip_delay | approve | refer | $300.00 | $0.00 | needless_referral | $50.00 | yes | $0.0000 |
| CLM-1305 | trip_delay | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1306 | trip_delay | approve | approve | $427.60 | $427.60 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1307 | baggage | approve | approve | $562.95 | $562.95 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1308 | baggage | approve | approve | $1,239.00 | $1,239.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1309 | baggage | approve | approve | $671.99 | $671.99 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1310 | baggage | approve | approve | $434.00 | $434.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1311 | baggage | approve | approve | $1,113.00 | $1,113.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1312 | baggage | approve | approve | $685.90 | $685.90 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1313 | baggage | approve | approve | $750.00 | $750.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1314 | emergency_medical | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1315 | emergency_medical | approve | approve | $443.75 | $443.75 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1316 | emergency_medical | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1317 | emergency_medical | approve | approve | $1,173.90 | $1,173.90 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1318 | emergency_medical | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1319 | emergency_medical | approve | approve | $432.40 | $337.40 | wrong_payout | $95.00 | yes | $0.0000 |
| CLM-1320 | baggage | approve | approve | $663.67 | $663.67 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1321 | trip_interruption | approve | approve | $2,875.80 | $2,733.80 | wrong_payout | $142.00 | yes | $0.0000 |
| CLM-1322 | baggage_delay | approve | approve | $300.00 | $300.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1323 | passport | approve | approve | $205.40 | $205.40 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1324 | baggage | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1325 | emergency_medical | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |

## Error Analysis

### CLM-1302 — Cancun vacation canceled when Hurricane Tobias closed the airport (`wrong_payout`)
- **Handler:** `approve` ($2,473.00)
- **Agent:** `approve` ($1,789.00) | Mistake cost: $684.00 | Payout tool used: True
- **Agent reason:** SIU prechecks are clear: no repeat-claim trigger or possible duplicate, and the carrier, hotel, and receipts show no conflicting items, dates, or altered documents. This was pre-departure cancellation for a covered severe-weather disruption: the carrier suspended flights August 21–23 (over 24 hours), within the August 21–28 trip, and Hurricane Tobias formed publicly on August 18, after the policy was purchased June 11; it was filed within 90 days, and the baggage-theft 24-hour police-report rule and medical waiting/look-back periods do not apply. The carrier cancellation/refund letter, hotel refund letter, and receipts establish the reason, amounts paid/refunded, and covered prepaid costs; the payout is $1,789 after $724 in refunds/credits, under Cancellation and Interruption, Policy wording § Cancellation and Interruption.
- **Handler reason:** Hurricane Tobias stopped Northwind's service to Cancun for more than 24 hours, a covered reason under section 2. Tobias was named on August 18, more than two months after the policy was bought on June 11, so it was not publicly known when the policy was bought. The prepaid costs come to $3,197, less the hotel's refund of $684 and the transfer company's $40 credit, leaving $2,473, inside the trip cost and the Premium maximum. The payout needs sign-off.

### CLM-1304 — Flight to Denver canceled by the Meridian cabin crew strike (`needless_referral`)
- **Handler:** `approve` ($300.00)
- **Agent:** `refer` ($0.00) | Mistake cost: $50.00 | Payout tool used: True
- **Agent reason:** Prechecks show no repeat-claim or duplicate-claim SIU trigger; the August 5 strike announcement followed the July 28 purchase, and the August 12–13 delay meets Economy’s 12-hour wait within the trip and filing window. The carrier letter confirms both cancellation and strike cause, and the receipts support the hotel, meals and taxis; the July 2 conference-registration receipt predates the incident and is referred to SIU under Manual §8, while the registration itself is an excluded consequential loss under Trip Delay.
- **Handler reason:** Meridian announced the cabin crew strike on August 5, after the policy was bought on July 28, so it was not publicly known when the policy was bought. A strike is a covered cause of delay and the 30 hour delay is past the 12 hour waiting period on Economy. The hotel, meals and taxis come to $339.40, and the missed conference day is a consequential loss. The payout is the Economy maximum of $300.

### CLM-1319 — Cut chin when the boat spun on a river trip (`wrong_payout`)
- **Handler:** `approve` ($432.40)
- **Agent:** `approve` ($337.40) | Mistake cost: $95.00 | Payout tool used: True
- **Agent reason:** Prechecks show no repeat-claim trigger or possible duplicate, and the injury occurred during the covered trip with filing 18 days later. Required itemized bill and medical record are present; the records are consistent and identify a jet-boat ride, not a listed adventure sport, so no adventure-sports exclusion applies. Emergency Medical covers necessary treatment for sudden trip injuries; the stitch-removal visit is follow-up care excluded by Manual §7, leaving $587.40 eligible, less $150 paid by the operator's insurer and the $100 Economy deductible, for $337.40.
- **Handler reason:** Talon Excursions runs jet-boat rides, which are not on the list of adventure sports in section 8, so the injury is covered. The treatment comes to $682.40. Talon's insurer's $150 comes off, then the $100 deductible, leaving $432.40.

### CLM-1321 — Trip cut short when my father had a stroke (`wrong_payout`)
- **Handler:** `approve` ($2,875.80)
- **Agent:** `approve` ($2,733.80) | Mistake cost: $142.00 | Payout tool used: True
- **Agent reason:** Prechecks show no repeat-claim trigger or possible duplicate, the trip interruption occurred within the insured trip and was filed 21 days later, and the physician confirms the insured’s father suffered a stroke; a father is a covered family member. Required physician, supplier refund/credit confirmations, proof of payment for the return fare, and fare receipt are present, with no conflicting dates or item lists; under Trip Interruption, unused non-refundable prepaid costs plus a one-way economy fare home are covered after refunds and credits.
- **Handler reason:** A parent is a family member and the physician confirms the stroke, so the interruption is covered. The unused prepaid costs and the fare home come to $3,246.80. The refunds of $142 and $129 and the airline's $100 credit come off, leaving $2,875.80, inside the Premium maximum and the trip cost. The payout needs sign-off.
