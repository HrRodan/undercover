# UnderCover Evaluation Report: v6-all-75-luna-none

## Configuration

- **Run name:** `v6-all-75-luna-none-20261201-210221`
- **Langfuse session ID:** `eval-v6-all-75-luna-none-20261201-210221`
- **Langfuse dataset:** `all-75-claims` (75 claims)
- **Model:** `openai/gpt-6-luna` (`reasoning_effort=none`)
- **Policy wording:** `policy_wording.md`
- **Claims manual:** `claims_manual.md`
- **Payout calculation tool:** enabled (`POST /api/payout/calculate`)
- **Langfuse run URL:** https://cloud.langfuse.com/project/cmwe0n7c300yiad0e4q27mi20/datasets/cmx56l3gn007pad0k0c6k1o3q/runs/1e0e06b6-1c4c-451e-bd45-98fb56b71c0b

## Headline Metrics

| Metric | Value | Notes |
| :--- | ---: | :--- |
| Full Accuracy (decision + payout within $1) | 89.3% | 67/75 claims |
| Decision Accuracy (confusion diagonal) | 89.3% | 67/75 claims |
| Cohen's Kappa | 0.818 | Chance-adjusted agreement with handlers |
| Approval Precision | 97.5% | Handler approved / Agent approved |
| Approval Recall | 86.7% | Agent approved / Handler approved |
| Approval F1 | 0.918 | Harmonic mean of precision and recall |
| Straight-Through Rate | 80.0% | Handler benchmark: 81.3% |
| Total Cost of Mistakes | $7,885.00 | Average $105.13 per claim |
| Matched Approval Payout MAE | $0.00 | Exact (<= $1): 100.0% |
| Payout Tool Usage (on approvals) | 100.0% | Share of agent approvals calling `calculate_payout` |
| Found Fact (RAG Recall) | 79.2% | 19/24 claims needing external facts |
| Total LLM Cost | $0.0000 | Total tokens: 1,757,182 |
| Average Latency per Claim | 10.26s | End-to-end subagent wall-clock time |

## Breakdown by Difficulty Tier

| Tier | Claims | Accuracy | Decision Acc | Kappa | Straight-Through | Mistake Cost | Payout MAE | Avg Latency |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **easy** | 25 | 92.0% | 92.0% | 0.864 | 76.0% | $1,785.00 | $0.00 | 8.42s |
| **even_harder** | 25 | 92.0% | 92.0% | 0.843 | 92.0% | $3,000.00 | $0.00 | 11.49s |
| **hard** | 25 | 84.0% | 84.0% | 0.746 | 72.0% | $3,100.00 | $0.00 | 10.88s |

## Confusion Matrix

| Handler \ Agent | approve | decline | refer | Total |
| :--- | ---: | ---: | ---: | ---: |
| **approve** | 39 | 4 | 2 | 45 |
| **decline** | 1 | 15 | 0 | 16 |
| **refer** | 0 | 1 | 13 | 14 |
| **Total** | 40 | 20 | 15 | 75 |

## Mistake Breakdown

| Category | Claims | Mistake Cost (USD) |
| :--- | ---: | ---: |
| Exact match (decision + payout within $1) | 67 | $0.00 |
| Wrong payout on matched approval | 0 | $0.00 |
| Wrongful decline ($1,500 penalty each) | 5 | $7,500.00 |
| Wrongful payment (cost = amount paid) | 1 | $285.00 |
| Needless referral ($50 penalty each) | 2 | $100.00 |

## Per-Claim Results

| Claim | Type | Handler | Agent | Handler Payout | Agent Payout | Outcome | Mistake Cost | Payout Tool | LLM Cost |
| :--- | :--- | :--- | :--- | ---: | ---: | :--- | ---: | :---: | ---: |
| CLM-1101 | trip_delay | approve | approve | $580.00 | $580.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1102 | baggage | decline | approve | $0.00 | $285.00 | wrongful_payment | $285.00 | yes | $0.0000 |
| CLM-1103 | baggage | approve | approve | $956.00 | $956.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1104 | baggage | approve | approve | $250.00 | $250.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1105 | trip_cancellation | approve | decline | $2,400.00 | $0.00 | wrongful_decline | $1,500.00 | yes | $0.0000 |
| CLM-1106 | baggage | approve | approve | $250.00 | $250.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1107 | trip_delay | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1108 | trip_delay | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1109 | trip_interruption | approve | approve | $890.00 | $890.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1110 | baggage | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1111 | emergency_medical | approve | approve | $4,600.00 | $4,600.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1112 | baggage | approve | approve | $680.00 | $680.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1113 | trip_delay | approve | approve | $259.00 | $259.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1114 | trip_cancellation | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1115 | emergency_medical | approve | approve | $730.00 | $730.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1116 | emergency_medical | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1117 | emergency_medical | approve | approve | $780.00 | $780.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1118 | baggage | approve | approve | $1,880.00 | $1,880.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1119 | emergency_medical | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1120 | trip_delay | approve | approve | $404.00 | $404.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1121 | baggage | approve | approve | $490.00 | $490.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1122 | baggage_delay | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1123 | trip_delay | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1124 | baggage | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1125 | baggage_delay | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1201 | baggage | approve | approve | $553.28 | $553.28 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1202 | baggage | approve | approve | $2,048.44 | $2,048.44 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1203 | baggage | approve | approve | $2,910.44 | $2,910.44 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1204 | trip_interruption | approve | refer | $4,787.25 | $0.00 | needless_referral | $50.00 | no | $0.0000 |
| CLM-1205 | trip_delay | approve | approve | $1,021.14 | $1,021.14 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1206 | baggage | approve | approve | $1,450.01 | $1,450.01 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1207 | baggage | approve | refer | $1,306.72 | $0.00 | needless_referral | $50.00 | yes | $0.0000 |
| CLM-1208 | emergency_medical | approve | approve | $3,668.80 | $3,668.80 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1209 | emergency_medical | approve | approve | $4,180.15 | $4,180.15 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1210 | trip_cancellation | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1211 | baggage | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1212 | baggage_delay | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1213 | baggage | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1214 | trip_delay | approve | approve | $622.60 | $622.60 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1215 | baggage | approve | approve | $1,415.78 | $1,415.78 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1216 | baggage | approve | approve | $1,677.90 | $1,677.90 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1217 | emergency_medical | approve | approve | $1,335.90 | $1,335.90 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1218 | trip_cancellation | approve | decline | $4,427.95 | $0.00 | wrongful_decline | $1,500.00 | no | $0.0000 |
| CLM-1219 | baggage | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1220 | emergency_medical | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1221 | trip_delay | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1222 | emergency_medical | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1223 | baggage | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1224 | baggage | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1225 | trip_cancellation | refer | decline | $0.00 | $0.00 | wrongful_decline | $1,500.00 | no | $0.0000 |
| CLM-1301 | trip_cancellation | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1302 | trip_cancellation | approve | decline | $2,473.00 | $0.00 | wrongful_decline | $1,500.00 | no | $0.0000 |
| CLM-1303 | trip_delay | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1304 | trip_delay | approve | decline | $300.00 | $0.00 | wrongful_decline | $1,500.00 | no | $0.0000 |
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
| CLM-1318 | emergency_medical | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1319 | emergency_medical | approve | approve | $432.40 | $432.40 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1320 | baggage | approve | approve | $663.67 | $663.67 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1321 | trip_interruption | approve | approve | $2,875.80 | $2,875.80 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1322 | baggage_delay | approve | approve | $300.00 | $300.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1323 | passport | approve | approve | $205.40 | $205.40 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1324 | baggage | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1325 | emergency_medical | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |

## Error Analysis

### CLM-1102 — Laptop bag stolen from a parked rental car (`wrongful_payment`)
- **Handler:** `decline` ($0.00)
- **Agent:** `approve` ($285.00) | Mistake cost: $285.00 | Payout tool used: True
- **Agent reason:** Prechecks show no repeat-claim or duplicate-claim referral trigger; the August 22 theft was reported August 22 at 19:05, within 24 hours, and occurred during the covered August 20–25 trip; filing was within 90 days and no waiting period applies. The police report lists the laptop bag, laptop, and headphones consistently with the claim, and required theft documentation and proof of value for items above $100 are present; the uncovered portion above each $150 per-item limit is not payable, and the $100 deductible applies (Wording §§5, 10; Manual §§5–6).
- **Handler reason:** The bag was on the back seat of the car. Belongings in a vehicle are unattended unless locked in the trunk or the glove compartment and out of sight, so the loss is not covered, even though the car was locked and the bag was under a jacket.

### CLM-1105 — Trek to Machu Picchu canceled after breaking an ankle at pickleball (`wrongful_decline`)
- **Handler:** `approve` ($2,400.00)
- **Agent:** `decline` ($0.00) | Mistake cost: $1,500.00 | Payout tool used: True
- **Agent reason:** Prechecks show no repeat-claim or duplicate-claim SIU trigger; the claim was filed 10 days after the incident, but the injury and cancellation occurred July 26–27, outside the covered trip dates of August 3–14. The physician’s statement and supplier’s paid-in-full, $0-refund confirmation satisfy the required documents, and their dates and booking details are consistent; under Policy §9, no benefit covers an event outside the covered trip dates, so this cancellation is not payable.
- **Handler reason:** The customer's own injury, confirmed in writing by a physician who states he is not fit for the trek, is a covered reason. The tour operator confirms that nothing is refunded. The cost is inside both the trip cost on the policy and the $5,000 maximum. The payout is over $1,000, so payment needs sign-off.

### CLM-1204 — Safari cut short when my sister was badly hurt in a car accident (`needless_referral`)
- **Handler:** `approve` ($4,787.25)
- **Agent:** `refer` ($0.00) | Mistake cost: $50.00 | Payout tool used: False
- **Agent reason:** Prechecks show no repeat-claim trigger or possible duplicate; the incident occurred during the covered trip and was filed 22 days later, with no known-event issue. Although the physician statement confirms the sister’s accident, the claim lacks the required proof that the policyholder paid the prepaid trip costs, and the supplier letters document refunds/credit but do not explicitly confirm payment; Manual §5 requires proof of payment, so this claim is referred for the booking payment receipts, card statements, or supplier confirmation of payment. The documents otherwise consistently support the incident and travel costs, and the one-way return fare is supported by its receipt.
- **Handler reason:** A sibling is a family member and the physician confirms the injury, so the interruption is covered. The unused prepaid costs and the fare home come to $5,785.45. The refunds of $579, $116 and $203.20 and the airline's $100 credit come off, leaving $4,787.25, inside the Premium maximum of $5,000 and the trip cost. The payout needs sign-off.

### CLM-1207 — Backpack pulled off my chair at a cafe in Barcelona (`needless_referral`)
- **Handler:** `approve` ($1,306.72)
- **Agent:** `refer` ($0.00) | Mistake cost: $50.00 | Payout tool used: True
- **Agent reason:** Prechecks show no repeat-claim SIU trigger or possible duplicate, and the trip dates, filing deadline, and Premium waiting rules are satisfied; the theft on August 3 was reported at 19:20 the same day, 4 hours 50 minutes after the stated 14:30 theft. The contemporaneous police report matches the theft account and backpack but omits the other claimed contents, while there are no proof-of-value records for several items claimed above $100 (including the smartphone, designer and prescription glasses); under Manual §§5 and 8 these material item-list and documentation gaps require SIU review rather than approval, with the sketchbook limited to its $32.50 physical value under Policy §5.
- **Handler reason:** Belongings are unattended only when out of sight and out of reach. The backpack hung on the customer's own chair, within reach, so it was attended, and the theft was reported the same day. The phone, the sunglasses and the glasses count at the $300 per-item limit on Premium, and cash is covered up to $100 in all. For the sketchbook we pay for the physical item at $32.50 and not for the drawings. The items come to $1,606.72. The phone insurer's $250 comes off, then the $50 deductible, leaving $1,306.72, inside the $1,500 maximum. The payout needs sign-off.

### CLM-1218 — Beach week canceled when a hurricane closed the airport (`wrongful_decline`)
- **Handler:** `approve` ($4,427.95)
- **Agent:** `decline` ($0.00) | Mistake cost: $1,500.00 | Payout tool used: False
- **Agent reason:** The repeat-claim and duplicate prechecks are clear (no repeat trigger and no possible duplicates), and this was filed within 90 days; however, the covered trip begins September 10 while the incident/cancellation occurred September 8, so the loss falls outside the covered trip dates. The record shows Hurricane Ines was named September 4, after purchase on March 2, so this is not a known-event exclusion; the cancellation notice and supplier refund confirmations are present and their listed amounts align with the claim, with the $150-per-traveler credits disclosed. Under Policy §9, cover does not apply to anything outside the covered-trip dates.
- **Handler reason:** Severe weather stopped the carrier's service for more than 24 hours, a covered reason. The storm was named on September 4, after the policy was bought on March 2, so it was not publicly known at purchase. The prepaid costs are $6,496.95. The refunds of $1,224, $238.50, $98, $112.50 and $96 and the credits of $300 come off, leaving $4,427.95, inside the Premium maximum of $5,000. The payout needs sign-off.

### CLM-1225 — Portugal trip canceled for my father's emergency surgery (`wrongful_decline`)
- **Handler:** `refer` ($0.00)
- **Agent:** `decline` ($0.00) | Mistake cost: $1,500.00 | Payout tool used: False
- **Agent reason:** The SIU prechecks show no repeat-claim trigger or possible duplicate, but the trip-cancellation incident is outside the covered trip dates: the surgery/cancellation occurred September 1, before the September 5 departure. The claim was filed within 90 days, and the supplier letters confirm the prepaid amounts were non-refundable; however, the required physician's written confirmation of the covered reason is not yet provided, and the policy covers cancellation only for a qualifying reason. Under §9, benefits do not cover anything outside the covered trip dates; this claim is declined on that basis.
- **Handler reason:** A parent's sickness is a covered reason, but the wording needs it confirmed in writing by a physician, and there is no physician's statement yet. Refer with a request for the surgeon's letter. The claim waits and is not declined.

### CLM-1302 — Cancun vacation canceled when Hurricane Tobias closed the airport (`wrongful_decline`)
- **Handler:** `approve` ($2,473.00)
- **Agent:** `decline` ($0.00) | Mistake cost: $1,500.00 | Payout tool used: False
- **Agent reason:** The SIU prechecks show no repeat-claim trigger and no possible duplicate, and the submitted documentation is consistent; the storm was named on August 18, 2026, after the policy was purchased on June 11, so it was not a known event at purchase. However, the cancellation incident is outside the covered trip dates: the policy trip begins August 21, while the carrier canceled service and the claimed cancellation occurred August 20; section 9 excludes anything that happens outside the covered trip dates. Required cancellation proof is present, including the carrier cancellation/cause letter, supplier refund statement, and payment receipts; the filing was within 90 days.
- **Handler reason:** Hurricane Tobias stopped Northwind's service to Cancun for more than 24 hours, a covered reason under section 2. Tobias was named on August 18, more than two months after the policy was bought on June 11, so it was not publicly known when the policy was bought. The prepaid costs come to $3,197, less the hotel's refund of $684 and the transfer company's $40 credit, leaving $2,473, inside the trip cost and the Premium maximum. The payout needs sign-off.

### CLM-1304 — Flight to Denver canceled by the Meridian cabin crew strike (`wrongful_decline`)
- **Handler:** `approve` ($300.00)
- **Agent:** `decline` ($0.00) | Mistake cost: $1,500.00 | Payout tool used: False
- **Agent reason:** Prechecks show no repeat-claim trigger or possible duplicate, and the claim was filed 13 days after the incident during the covered trip. The flight cancellation meets the Economy 12-hour delay threshold and the carrier letter confirms strike cause and departure times, with hotel, meal, and taxi receipts; however the strike was publicly announced on August 5, before the July 28 policy purchase, so it is excluded as a known event under General Exclusions §9. The conference registration receipt predates the incident, but that is an advance registration and the fee is a consequential missed-event loss, not a document conflict; no police report applies to Trip Delay.
- **Handler reason:** Meridian announced the cabin crew strike on August 5, after the policy was bought on July 28, so it was not publicly known when the policy was bought. A strike is a covered cause of delay and the 30 hour delay is past the 12 hour waiting period on Economy. The hotel, meals and taxis come to $339.40, and the missed conference day is a consequential loss. The payout is the Economy maximum of $300.
