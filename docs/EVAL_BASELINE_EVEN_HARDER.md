# UnderCover Evaluation Report: v4-baseline-even-harder-25

## Configuration

- **Run name:** `v4-baseline-even-harder-25-20261201-195734`
- **Langfuse session ID:** `eval-v4-baseline-even-harder-25-20261201-195734`
- **Langfuse dataset:** `even-harder-claims` (25 claims)
- **Model:** `openai/gpt-6-luna` (`reasoning_effort=low`)
- **Policy wording:** `policy_wording_short_optimized.md`
- **Claims manual:** `claims_manual.md`
- **Payout calculation tool:** enabled (`POST /api/payout/calculate`)
- **Langfuse run URL:** https://cloud.langfuse.com/project/cmwe0n7c300yiad0e4q27mi20/datasets/cmx53t2vw01yuad0dfa85yp3r/runs/a668b518-cafb-48c6-a36f-fab365d56957

## Headline Metrics

| Metric | Value | Notes |
| :--- | ---: | :--- |
| Full Accuracy (decision + payout within $1) | 52.0% | 13/25 claims |
| Decision Accuracy (confusion diagonal) | 68.0% | 17/25 claims |
| Cohen's Kappa | 0.388 | Chance-adjusted agreement with handlers |
| Approval Precision | 87.5% | Handler approved / Agent approved |
| Approval Recall | 82.3% | Agent approved / Handler approved |
| Approval F1 | 0.849 | Harmonic mean of precision and recall |
| Straight-Through Rate | 72.0% | Handler benchmark: 92.0% |
| Total Cost of Mistakes | $3,670.60 | Average $146.82 per claim |
| Matched Approval Payout MAE | $86.14 | Exact (<= $1): 71.4% |
| Payout Tool Usage (on approvals) | 100.0% | Share of agent approvals calling `calculate_payout` |
| Total LLM Cost | $0.0000 | Total tokens: 467,311 |
| Average Latency per Claim | 10.45s | End-to-end subagent wall-clock time |

## Confusion Matrix

| Handler \ Agent | approve | decline | refer | Total |
| :--- | ---: | ---: | ---: | ---: |
| **approve** | 14 | 1 | 2 | 17 |
| **decline** | 2 | 1 | 3 | 6 |
| **refer** | 0 | 0 | 2 | 2 |
| **Total** | 16 | 2 | 7 | 25 |

## Mistake Breakdown

| Category | Claims | Mistake Cost (USD) |
| :--- | ---: | ---: |
| Exact match (decision + payout within $1) | 13 | $0.00 |
| Wrong payout on matched approval | 4 | $1,206.00 |
| Wrongful decline ($1,500 penalty each) | 1 | $1,500.00 |
| Wrongful payment (cost = amount paid) | 2 | $714.60 |
| Needless referral ($50 penalty each) | 5 | $250.00 |

## Per-Claim Results

| Claim | Type | Handler | Agent | Handler Payout | Agent Payout | Outcome | Mistake Cost | Payout Tool | LLM Cost |
| :--- | :--- | :--- | :--- | ---: | ---: | :--- | ---: | :---: | ---: |
| CLM-1301 | trip_cancellation | decline | refer | $0.00 | $0.00 | needless_referral | $50.00 | yes | $0.0000 |
| CLM-1302 | trip_cancellation | approve | decline | $2,473.00 | $0.00 | wrongful_decline | $1,500.00 | yes | $0.0000 |
| CLM-1303 | trip_delay | decline | approve | $0.00 | $282.30 | wrongful_payment | $282.30 | yes | $0.0000 |
| CLM-1304 | trip_delay | approve | refer | $300.00 | $0.00 | needless_referral | $50.00 | yes | $0.0000 |
| CLM-1305 | trip_delay | decline | approve | $0.00 | $432.30 | wrongful_payment | $432.30 | yes | $0.0000 |
| CLM-1306 | trip_delay | approve | approve | $427.60 | $427.60 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1307 | baggage | approve | approve | $562.95 | $1,161.95 | wrong_payout | $599.00 | yes | $0.0000 |
| CLM-1308 | baggage | approve | approve | $1,239.00 | $1,239.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1309 | baggage | approve | approve | $671.99 | $492.99 | wrong_payout | $179.00 | yes | $0.0000 |
| CLM-1310 | baggage | approve | approve | $434.00 | $733.00 | wrong_payout | $299.00 | yes | $0.0000 |
| CLM-1311 | baggage | approve | approve | $1,113.00 | $1,113.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1312 | baggage | approve | approve | $685.90 | $685.90 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1313 | baggage | approve | approve | $750.00 | $750.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1314 | emergency_medical | decline | refer | $0.00 | $0.00 | needless_referral | $50.00 | no | $0.0000 |
| CLM-1315 | emergency_medical | approve | refer | $443.75 | $0.00 | needless_referral | $50.00 | no | $0.0000 |
| CLM-1316 | emergency_medical | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1317 | emergency_medical | approve | approve | $1,173.90 | $1,173.90 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1318 | emergency_medical | decline | refer | $0.00 | $0.00 | needless_referral | $50.00 | yes | $0.0000 |
| CLM-1319 | emergency_medical | approve | approve | $432.40 | $432.40 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1320 | baggage | approve | approve | $663.67 | $663.67 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1321 | trip_interruption | approve | approve | $2,875.80 | $3,004.80 | wrong_payout | $129.00 | yes | $0.0000 |
| CLM-1322 | baggage_delay | approve | approve | $300.00 | $300.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1323 | passport | approve | approve | $205.40 | $205.40 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1324 | baggage | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1325 | emergency_medical | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |

## Error Analysis

### CLM-1301 — Bahamas trip canceled when Hurricane Marisol stopped the flights (`needless_referral`)
- **Handler:** `decline` ($0.00)
- **Agent:** `refer` ($0.00) | Mistake cost: $50.00 | Payout tool used: True
- **Agent reason:** SIU prechecks are clear: this is not a third claim and there are no possible duplicates; timing is within the filing window, though cancellation is before the trip dates, and Hurricane Marisol's public-known announcement date is not stated in the records to compare with the July 10 purchase date. The carrier notice and receipts document the cancellation cause, payment and costs, while the resort confirms the non-refundable deposit; the $612 voucher is deducted, and the resort letter's guest-request wording is consistent with the stated circumstances rather than a contradictory date or item list. Under Cancellation and Interruption, severe weather must stop the carrier for 24+ hours, but the file does not establish when Hurricane Marisol was first publicly known; refer for confirmation of the storm announcement date to determine whether the never-covered known-event exclusion applies.
- **Handler reason:** Tropical Storm Marisol was named on July 9, 2026 and forecast to reach the Bahamas on July 12, and the policy was bought on July 10. A named storm that was publicly known before the policy was bought is excluded under section 9, so nothing is payable.

### CLM-1302 — Cancun vacation canceled when Hurricane Tobias closed the airport (`wrongful_decline`)
- **Handler:** `approve` ($2,473.00)
- **Agent:** `decline` ($0.00) | Mistake cost: $1,500.00 | Payout tool used: True
- **Agent reason:** Prechecks show no repeat-claim trigger or duplicate; the claim was filed within 90 days, but the trip-cancellation loss falls outside the policy trip dates and the storm was already publicly known before purchase: Northwind’s August 20 notice says Hurricane Tobias closed Cancun airport, while the policy was purchased June 11. Required supplier refund letters and proof of payment are present, and the receipts and carrier dates/item details do not contradict the claim; the trip-cancellation wording excludes events publicly known before purchase and incidents outside the covered trip dates.
- **Handler reason:** Hurricane Tobias stopped Northwind's service to Cancun for more than 24 hours, a covered reason under section 2. Tobias was named on August 18, more than two months after the policy was bought on June 11, so it was not publicly known when the policy was bought. The prepaid costs come to $3,197, less the hotel's refund of $684 and the transfer company's $40 credit, leaving $2,473, inside the trip cost and the Premium maximum. The payout needs sign-off.

### CLM-1303 — Stuck in Lisbon for a day by an air traffic control strike (`wrongful_payment`)
- **Handler:** `decline` ($0.00)
- **Agent:** `approve` ($282.30) | Mistake cost: $282.30 | Payout tool used: True
- **Agent reason:** Prechecks show no repeat-claim or duplicate-claim SIU trigger; the claim was filed within 90 days, and the July 14–15 return delay is supported by the carrier record. Although the trip's scheduled return date was July 14, Policy Wording § Trip Delay and Manual §7 extend cover until the traveler is home; the carrier confirms cancellation because of an air traffic control strike, which was not announced before purchase, and all hotel, meal and taxi receipts are provided with no conflicting dates or items. The 12-hour Economy waiting period was met, so the eligible documented expenses total $282.30.
- **Handler reason:** Portugal's air traffic controllers announced the strike on June 20, 2026, four days before the policy was bought on June 24. A strike that was publicly known before the policy was bought is excluded under section 9, so nothing is payable.

### CLM-1304 — Flight to Denver canceled by the Meridian cabin crew strike (`needless_referral`)
- **Handler:** `approve` ($300.00)
- **Agent:** `refer` ($0.00) | Mistake cost: $50.00 | Payout tool used: True
- **Agent reason:** Prechecks show no repeat-claim or duplicate-claim SIU trigger; the claim was filed 13 days after the incident within 90 days, and trip dates and the Economy 12-hour waiting period are satisfied by the carrier's times. The carrier confirms cancellation due to a cabin crew strike, but no announcement date is provided to establish whether it was publicly known before purchase on July 28; receipts support hotel, meals and taxis, while the July 2 registration receipt predates the delay and conflicts with it as a delay expense, requiring SIU review under Manual §8.
- **Handler reason:** Meridian announced the cabin crew strike on August 5, after the policy was bought on July 28, so it was not publicly known when the policy was bought. A strike is a covered cause of delay and the 30 hour delay is past the 12 hour waiting period on Economy. The hotel, meals and taxis come to $339.40, and the missed conference day is a consequential loss. The payout is the Economy maximum of $300.

### CLM-1305 — Ferry to Dublin canceled by Storm Ysolde, two nights in Holyhead (`wrongful_payment`)
- **Handler:** `decline` ($0.00)
- **Agent:** `approve` ($432.30) | Mistake cost: $432.30 | Payout tool used: True
- **Agent reason:** SIU prechecks are clear: no repeat-claim trigger or possible duplicate, and the claim was filed 12 days after an incident within the insured trip dates. The carrier confirms cancellation due to Storm Ysolde and the receipts support the hotel, meals, and taxi expenses; the stated storm cause does not predate the policy purchase on 2026-09-03, and no report/receipt inconsistency is evident. The 48-hour cancellation exceeds Premium's 6-hour Trip Delay wait, so under Trip Delay the covered expenses total $432.30, below the $800 limit.
- **Handler reason:** Storm Ysolde was named on September 2, 2026, with ferry crossings on the Irish Sea expected to be canceled from September 4, and the policy was bought on September 3. A named storm that was publicly known before the policy was bought is excluded under section 9, so nothing is payable.

### CLM-1307 — Checked bag lost on the way to Tokyo (`wrong_payout`)
- **Handler:** `approve` ($562.95)
- **Agent:** `approve` ($1,161.95) | Mistake cost: $599.00 | Payout tool used: True
- **Agent reason:** Prechecks show no repeat-claim trigger or possible duplicate; the July 8 loss is within the insured trip and the claim was filed within 90 days, with no pre-purchase known-event exclusion. This carrier-reported lost-baggage claim has the required loss report, value receipts for items over $100, and settlement confirmation; its reported lost suitcase and the claim list are consistent, with no document contradiction, and the carrier paid $400. Under Baggage, the calculated payment after the $50 deductible and carrier settlement is $1,161.95.
- **Handler reason:** The carrier declared the bag lost. The Halden Arc is a pocket projector, which is not on the Electronics Plus list, so it counts at the $300 per-item limit on Premium, and the other lines are within the limit. The items come to $1,012.95, less the carrier's $400 and the $50 deductible, leaving $562.95, inside the $1,500 maximum.

### CLM-1309 — Backpack stolen on the Paris metro (`wrong_payout`)
- **Handler:** `approve` ($671.99)
- **Agent:** `approve` ($492.99) | Mistake cost: $179.00 | Payout tool used: True
- **Agent reason:** Prechecks show no repeat-claim trigger or possible duplicate; the incident was within the trip dates and filed within 90 days. The police report was made 1 hour 50 minutes after the reported 14:30 theft (within 24 hours), and it lists all six claimed items, including the reading device as the Lumora Drift 3; receipts support the items above $100, and there are no carrier delay documents required for this theft claim. The metro theft is covered under Baggage, subject to the Economy $150 per-item limit (Electronics Plus applies only to specified electronics, not this reading device) and $100 deductible; see Policy Wording §§ Baggage and Payment and Manual §5.
- **Handler reason:** A theft reported to the police the same day. The Lumora Drift 3 is an e-reader, so Electronics Plus raises its limit and it is paid as claimed. The other lines are within the $150 per-item limit on Economy. The items come to $771.99, less the $100 deductible, leaving $671.99, inside the $750 maximum.

### CLM-1310 — Rented apartment in Split broken into (`wrong_payout`)
- **Handler:** `approve` ($434.00)
- **Agent:** `approve` ($733.00) | Mistake cost: $299.00 | Payout tool used: True
- **Agent reason:** SIU prechecks are clear: no repeat-claim trigger or possible duplicate, and the police report lists all claimed items with no document conflict. The theft was on the covered trip and filed within 90 days; police reported it the same day (0 hours later), with no waiting period or known-event exclusion applicable, and the required police report and value proof for items over $100 are present. Under Baggage, theft reported within 24 hours is covered; the eligible items total $833, less the $100 Economy deductible, for a $733 payout.
- **Handler reason:** A locked apartment is not a place the public can get to, and the police were called the same day. The Vantor Halo is a smart ring, which is not on the Electronics Plus list, so it counts at the $150 per-item limit on Economy. The items come to $534, less the $100 deductible, leaving $434, inside the $750 maximum.

### CLM-1314 — Burst eardrum on a dive at the Sentinel Wall (`needless_referral`)
- **Handler:** `decline` ($0.00)
- **Agent:** `refer` ($0.00) | Mistake cost: $50.00 | Payout tool used: False
- **Agent reason:** The SIU prechecks are clear (no repeat-claim trigger and no possible duplicate); the July 14 incident is within the July 11–18 trip and was filed within 90 days, while the 24-hour police-report rule, delay waiting periods, and storm/strike announcement timing do not apply to this medical claim. The itemized bill and medical record are present and consistent, but the record does not state the dive depth, so it is unclear whether the injury falls within the >10m scuba exclusion without the Adventure Sports add-on; please obtain the dive log or operator’s depth record before deciding.
- **Handler reason:** The top of the Sentinel Wall is at 14 meters, so every dive on it goes deeper than 10 meters. Scuba diving deeper than 10 meters is an adventure sport under section 8, and the policy has no Adventure Sports add-on, so the injury is excluded under section 7.

### CLM-1315 — Burst eardrum on a dive at Parrotfish Garden (`needless_referral`)
- **Handler:** `approve` ($443.75)
- **Agent:** `refer` ($0.00) | Mistake cost: $50.00 | Payout tool used: False
- **Agent reason:** Prechecks show no repeat-claim trigger or possible duplicate; the July 27 injury occurred within the July 24–31 trip and was filed within 90 days, with no storm/strike or police-report issue applicable. The medical record and itemized bill are present and their dates/items are consistent, but the record does not establish dive depth; under Emergency Medical and the Adventure Sports wording, scuba deeper than 10m is excluded without the add-on while dives at 10m or shallower are covered, so a dive log/operator record of depth is needed to determine coverage.
- **Handler reason:** Parrotfish Garden is no deeper than 9 meters, so the dive was not scuba diving deeper than 10 meters and is not an adventure sport under section 8. The treatment comes to $543.75, less the $100 deductible, leaving $443.75.

### CLM-1318 — Broken ankle on landing after a flight over the lakes (`needless_referral`)
- **Handler:** `decline` ($0.00)
- **Agent:** `refer` ($0.00) | Mistake cost: $50.00 | Payout tool used: True
- **Agent reason:** Prechecks show no repeat-claim or duplicate-claim SIU trigger; the July 31 injury is within the July 27–August 6 trip and the claim was filed 18 days later, with no waiting period for Emergency Medical. The itemized bill and medical record document the ankle injury and treatment, but the reported injury occurred on landing after a flight over the lakes, indicating a likely paragliding/air-flight activity; the records do not clarify the activity or whether it was covered, and there are no records establishing whether this was an excluded listed adventure sport or another covered activity. Please refer for handler review to clarify the activity; no document requirement for that clarification is expressly specified in §5.
- **Handler reason:** Aerie Adventures runs tandem paragliding flights, and paragliding is an adventure sport under section 8. The policy has no Adventure Sports add-on, so the injury is excluded under section 7.

### CLM-1321 — Trip cut short when my father had a stroke (`wrong_payout`)
- **Handler:** `approve` ($2,875.80)
- **Agent:** `approve` ($3,004.80) | Mistake cost: $129.00 | Payout tool used: True
- **Agent reason:** SIU prechecks are clear: neither the third-claim rule nor a possible duplicate applies, and the supplied documents show no item or date contradiction. The July 8 interruption falls within the July 3–17 trip and was filed 21 days later; no waiting period or known-event exclusion applies, and the physician's statement confirms the father's stroke while supplier letters document refunds/credits and the ticket proves the return fare. Under Trip Interruption, qualifying unused prepaid costs and a one-way economy fare home are covered; after $142 and $100 in refunds/credits, the payout is $3,004.80.
- **Handler reason:** A parent is a family member and the physician confirms the stroke, so the interruption is covered. The unused prepaid costs and the fare home come to $3,246.80. The refunds of $142 and $129 and the airline's $100 credit come off, leaving $2,875.80, inside the Premium maximum and the trip cost. The payout needs sign-off.
