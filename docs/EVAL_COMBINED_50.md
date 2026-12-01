# UnderCover Evaluation Report: v3-optimized-combined-50

## Configuration

- **Run name:** `v3-optimized-combined-50-20261128-220210`
- **Langfuse session ID:** `eval-v3-optimized-combined-50-20261128-220210`
- **Langfuse dataset:** `combined-50-claims` (50 claims)
- **Model:** `openai/gpt-6-luna` (`reasoning_effort=low`)
- **Policy wording:** `policy_wording_short_optimized.md`
- **Claims manual:** `claims_manual.md`
- **Payout calculation tool:** enabled (`POST /api/payout/calculate`)
- **Langfuse run URL:** https://cloud.langfuse.com/project/cmwe0n7c300yiad0e4q27mi20/datasets/cmx0ygzcj04ozad0hrlkok625/runs/ccbebbe4-5821-45d1-808d-8974c706b1a3

## Headline Metrics

| Metric | Value | Notes |
| :--- | ---: | :--- |
| Full Accuracy (decision + payout within $1) | 80.0% | 40/50 claims |
| Decision Accuracy (confusion diagonal) | 82.0% | 41/50 claims |
| Cohen's Kappa | 0.687 | Chance-adjusted agreement with handlers |
| Approval Precision | 83.3% | Handler approved / Agent approved |
| Approval Recall | 89.3% | Agent approved / Handler approved |
| Approval F1 | 0.862 | Harmonic mean of precision and recall |
| Straight-Through Rate | 78.0% | Handler benchmark: 76.0% |
| Total Cost of Mistakes | $5,157.35 | Average $103.15 per claim |
| Matched Approval Payout MAE | $0.85 | Exact (<= $1): 96.0% |
| Payout Tool Usage (on approvals) | 100.0% | Share of agent approvals calling `calculate_payout` |
| Total LLM Cost | $0.0000 | Total tokens: 1,073,060 |
| Average Latency per Claim | 12.42s | End-to-end subagent wall-clock time |

## Breakdown by Difficulty Tier

| Tier | Claims | Accuracy | Decision Acc | Kappa | Straight-Through | Mistake Cost | Payout MAE | Avg Latency |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **easy** | 25 | 84.0% | 84.0% | 0.716 | 84.0% | $536.00 | $0.00 | 10.56s |
| **hard** | 25 | 76.0% | 80.0% | 0.659 | 72.0% | $4,621.35 | $1.78 | 14.28s |

## Confusion Matrix

| Handler \ Agent | approve | decline | refer | Total |
| :--- | ---: | ---: | ---: | ---: |
| **approve** | 25 | 1 | 2 | 28 |
| **decline** | 1 | 8 | 1 | 10 |
| **refer** | 4 | 0 | 8 | 12 |
| **Total** | 30 | 9 | 11 | 50 |

## Mistake Breakdown

| Category | Claims | Mistake Cost (USD) |
| :--- | ---: | ---: |
| Exact match (decision + payout within $1) | 40 | $0.00 |
| Wrong payout on matched approval | 1 | $21.35 |
| Wrongful decline ($1,500 penalty each) | 1 | $1,500.00 |
| Wrongful payment (cost = amount paid) | 5 | $3,486.00 |
| Needless referral ($50 penalty each) | 3 | $150.00 |

## Per-Claim Results

| Claim | Type | Handler | Agent | Handler Payout | Agent Payout | Outcome | Mistake Cost | Payout Tool | LLM Cost |
| :--- | :--- | :--- | :--- | ---: | ---: | :--- | ---: | :---: | ---: |
| CLM-1101 | trip_delay | approve | approve | $580.00 | $580.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1102 | baggage | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1103 | baggage | approve | approve | $956.00 | $956.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1104 | baggage | approve | approve | $250.00 | $250.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1105 | trip_cancellation | approve | approve | $2,400.00 | $2,400.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1106 | baggage | approve | approve | $250.00 | $250.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1107 | trip_delay | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1108 | trip_delay | refer | approve | $0.00 | $66.00 | wrongful_payment | $66.00 | yes | $0.0000 |
| CLM-1109 | trip_interruption | approve | refer | $890.00 | $0.00 | needless_referral | $50.00 | no | $0.0000 |
| CLM-1110 | baggage | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1111 | emergency_medical | approve | approve | $4,600.00 | $4,600.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1112 | baggage | approve | approve | $680.00 | $680.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1113 | trip_delay | approve | approve | $259.00 | $259.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1114 | trip_cancellation | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1115 | emergency_medical | approve | approve | $730.00 | $730.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1116 | emergency_medical | refer | approve | $0.00 | $320.00 | wrongful_payment | $320.00 | yes | $0.0000 |
| CLM-1117 | emergency_medical | approve | approve | $780.00 | $780.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1118 | baggage | approve | approve | $1,880.00 | $1,880.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1119 | emergency_medical | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1120 | trip_delay | approve | approve | $404.00 | $404.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1121 | baggage | approve | approve | $490.00 | $490.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1122 | baggage_delay | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1123 | trip_delay | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1124 | baggage | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1125 | baggage_delay | refer | approve | $0.00 | $100.00 | wrongful_payment | $100.00 | yes | $0.0000 |
| CLM-1201 | baggage | approve | approve | $553.28 | $553.28 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1202 | baggage | approve | approve | $2,048.44 | $2,048.44 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1203 | baggage | approve | approve | $2,910.44 | $2,910.44 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1204 | trip_interruption | approve | refer | $4,787.25 | $0.00 | needless_referral | $50.00 | no | $0.0000 |
| CLM-1205 | trip_delay | approve | approve | $1,021.14 | $1,021.14 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1206 | baggage | approve | approve | $1,450.01 | $1,450.01 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1207 | baggage | approve | approve | $1,306.72 | $1,285.37 | wrong_payout | $21.35 | yes | $0.0000 |
| CLM-1208 | emergency_medical | approve | approve | $3,668.80 | $3,668.80 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1209 | emergency_medical | approve | approve | $4,180.15 | $4,180.15 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1210 | trip_cancellation | decline | refer | $0.00 | $0.00 | needless_referral | $50.00 | yes | $0.0000 |
| CLM-1211 | baggage | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1212 | baggage_delay | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1213 | baggage | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1214 | trip_delay | approve | approve | $622.60 | $622.60 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1215 | baggage | approve | approve | $1,415.78 | $1,415.78 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1216 | baggage | approve | approve | $1,677.90 | $1,677.90 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1217 | emergency_medical | approve | decline | $1,335.90 | $0.00 | wrongful_decline | $1,500.00 | no | $0.0000 |
| CLM-1218 | trip_cancellation | approve | approve | $4,427.95 | $4,427.95 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1219 | baggage | decline | approve | $0.00 | $1,500.00 | wrongful_payment | $1,500.00 | yes | $0.0000 |
| CLM-1220 | emergency_medical | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1221 | trip_delay | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1222 | emergency_medical | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1223 | baggage | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1224 | baggage | refer | approve | $0.00 | $1,500.00 | wrongful_payment | $1,500.00 | yes | $0.0000 |
| CLM-1225 | trip_cancellation | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |

## Error Analysis

### CLM-1108 — Seven hour delay on the train from Portland to Los Angeles (`wrongful_payment`)
- **Handler:** `refer` ($0.00)
- **Agent:** `approve` ($66.00) | Mistake cost: $66.00 | Payout tool used: True
- **Agent reason:** The carrier confirms a seven-hour delay caused by locomotive failure, exceeding the Premium plan’s six-hour waiting period, and receipts support $66 in meals. Trip Delay wording covers meals during qualifying carrier delays, and Claims Manual §5’s documentation requirement is met; approve $66.
- **Handler reason:** A railway is a carrier, the delay of 7 hours 25 minutes is past the 6 hour waiting period on Premium and the receipts are in order. Trip Delay pays only for the causes the wording lists, and it asks for the carrier's confirmation of the delay and its cause. The letter confirms the times and gives no cause, so the failed locomotive rests on the customer's account alone. Document request: Coastal Rail's confirmation of the reason for the delay. The claim appears payable at $66 once it arrives.

### CLM-1109 — Business trip to Transylvania cut short by sickness (`needless_referral`)
- **Handler:** `approve` ($890.00)
- **Agent:** `refer` ($0.00) | Mistake cost: $50.00 | Payout tool used: False
- **Agent reason:** The physician’s letter confirms sickness made the traveler unfit to continue, a covered interruption reason under Cancellation and Interruption. However, the file lacks supplier confirmation of what was and was not refunded, as required by Claims Manual §5, so the claim is referred for that document; no payment is made pending review.
- **Handler reason:** The customer's own sickness, confirmed in writing by a physician who advised him to go home, is a covered reason to cut the trip short. Trip Interruption pays the unused prepaid costs that will not be refunded and a one-way economy fare home, and both have documents. The total is inside the $3,200 trip cost and the Premium maximum, and no deductible applies.

### CLM-1116 — Clinic visit in Cancun for an ear infection after snorkeling (`wrongful_payment`)
- **Handler:** `refer` ($0.00)
- **Agent:** `approve` ($320.00) | Mistake cost: $320.00 | Payout tool used: True
- **Agent reason:** Emergency Medical covers necessary treatment for sudden sickness during the trip, subject to the $100 Economy deductible, and the itemized invoice and medical record satisfy the required documents (Emergency Medical; Claims Manual §5). Snorkeling is not a listed excluded adventure sport, so the $420 expense is covered and pays $320 after the deductible; this is the customer's second recorded claim, not the third or later claim triggering referral.
- **Handler reason:** On its own the claim is payable at $320: necessary treatment of a sudden sickness during the trip, with the itemized bill and the record, less the $100 deductible on Economy. The customer's history shows claim CLM-0979 for the same clinic visit on the same date, filed on June 18, approved and paid at $320. The same loss claimed twice goes to Special Investigations, with no comment to the customer beyond saying the claim is being reviewed. A final invoice arriving after the first claim was paid is a likely honest explanation.

### CLM-1125 — Checked bag arrived 41 hours late in Zurich (`wrongful_payment`)
- **Handler:** `refer` ($0.00)
- **Agent:** `approve` ($100.00) | Mistake cost: $100.00 | Payout tool used: True
- **Agent reason:** The checked bag was delivered 40 hours 55 minutes after arrival, exceeding the 24-hour waiting period, and the carrier report and dated receipts meet the requirements in Policy Wording §Baggage Delay and Claims Manual §5. The $138 in essential clothing and toiletries is covered, subject to the $100 baggage-delay maximum.
- **Handler reason:** On its own the claim is payable: the bag came 41 hours after arrival, past the 24 hour waiting period on Economy, and the $138 of essentials would be paid at the $100 maximum. It is the customer's third claim in 12 months, after claims filed in November 2025 and May 2026. The manual counts every claim, including the one that was declined, so it goes to Special Investigations for review before any payment.

### CLM-1204 — Safari cut short when my sister was badly hurt in a car accident (`needless_referral`)
- **Handler:** `approve` ($4,787.25)
- **Agent:** `refer` ($0.00) | Mistake cost: $50.00 | Payout tool used: False
- **Agent reason:** The sister’s documented serious injury is a covered reason for trip interruption, but the record does not establish proof of payment for all claimed prepaid trip costs (the supplier confirmation establishes some paid/refunded amounts, not payment for every unrefunded booking). Under Claims Manual §5, missing required proof of payment requires referral for the missing document rather than approval or decline; the one-way fare receipt alone does not establish payment for the other claimed costs.
- **Handler reason:** A sibling is a family member and the physician confirms the injury, so the interruption is covered. The unused prepaid costs and the fare home come to $5,785.45. The refunds of $579, $116 and $203.20 and the airline's $100 credit come off, leaving $4,787.25, inside the Premium maximum of $5,000 and the trip cost. The payout needs sign-off.

### CLM-1207 — Backpack pulled off my chair at a cafe in Barcelona (`wrong_payout`)
- **Handler:** `approve` ($1,306.72)
- **Agent:** `approve` ($1,285.37) | Mistake cost: $21.35 | Payout tool used: True
- **Agent reason:** The police report documents a timely snatch from the person, not unattended property, and the required receipts and proof of value are provided; the sketchbook is covered only at its $32.50 physical value, not the drawings (Baggage; Claims Manual §§5, 7). The payout is $1,285.37 after per-item and cash limits, the $250 insurer payment, and the $50 deductible.
- **Handler reason:** Belongings are unattended only when out of sight and out of reach. The backpack hung on the customer's own chair, within reach, so it was attended, and the theft was reported the same day. The phone, the sunglasses and the glasses count at the $300 per-item limit on Premium, and cash is covered up to $100 in all. For the sketchbook we pay for the physical item at $32.50 and not for the drawings. The items come to $1,606.72. The phone insurer's $250 comes off, then the $50 deductible, leaving $1,306.72, inside the $1,500 maximum. The payout needs sign-off.

### CLM-1210 — Amalfi trip canceled after my cousin's heart attack (`needless_referral`)
- **Handler:** `decline` ($0.00)
- **Agent:** `refer` ($0.00) | Mistake cost: $50.00 | Payout tool used: True
- **Agent reason:** The physician’s statement confirms a covered family member’s heart attack and need for care, and the supplier confirmations establish that the prepaid trip costs were non-refundable; these meet Cancellation and Interruption and Claims Manual §5. Although the cousin is not necessarily within the ordinary meaning of family member, their brother-like relationship does not establish eligibility under the wording, so refer for clarification of whether Jamie qualifies as a family member; no payment is made pending review.
- **Handler reason:** Trip Cancellation pays for the sickness of the customer, a traveling companion or a family member, and the wording defines a family member as a spouse or partner, child, parent, sibling, grandparent or grandchild. A cousin is not on the list, however close, so the reason is not covered.

### CLM-1217 — Burst eardrum on a shallow dive in Roatan (`wrongful_decline`)
- **Handler:** `approve` ($1,335.90)
- **Agent:** `decline` ($0.00) | Mistake cost: $1,500.00 | Payout tool used: False
- **Agent reason:** The medical records and dive log establish that the injury occurred during scuba at 9 m, which the Add-ons wording defines as an adventure sport (scuba below 10 m); Emergency Medical excludes adventure-sports injuries unless the add-on applies, and this policy has no such add-on. The home follow-up and prepaid unused dives are also not payable under Emergency Medical, so the claim is declined with no payout.
- **Handler reason:** Scuba diving is an adventure sport only deeper than 10 meters, and the dive log shows 9 meters, so no add-on is needed. The treatment in Roatan comes to $1,385.90. The review at home could wait until home and is left out, and the missed dives are not treatment. The $50 deductible leaves $1,335.90, which needs sign-off.

### CLM-1219 — Camera bag stolen on a Prague tram (`wrongful_payment`)
- **Handler:** `decline` ($0.00)
- **Agent:** `approve` ($1,500.00) | Mistake cost: $1,500.00 | Payout tool used: True
- **Agent reason:** The theft is covered baggage, and the police report was made within 24 hours of the theft (Baggage; Claims Manual §5). Covered items are payable subject to item limits, the $100 cash cap, and the $50 deductible; the calculated benefit limit results in a $1,500 payout.
- **Handler reason:** A theft must be reported to the local police within 24 hours. The theft was at about 11:00 on August 21 and the report was made at 18:30 on August 22, 31 hours later, so the condition of the benefit was not met.

### CLM-1224 — Bag snatched in Madrid (`wrongful_payment`)
- **Handler:** `refer` ($0.00)
- **Agent:** `approve` ($1,500.00) | Mistake cost: $1,500.00 | Payout tool used: True
- **Agent reason:** The theft was a snatch from the person during the insured trip, the police report was made within 24 hours, and required value evidence is supplied for items over $100; theft from the person is not unattended property (Baggage; Claims Manual §7). Electronics Plus raises the applicable electronics per-item limit, and after the $50 deductible the covered loss reaches the $1,500 baggage maximum.
- **Handler reason:** The police report lists only a phone and a wallet as the contents, while the claim adds a laptop at $1,599. The report contradicts the claim on what was lost, so the claim is referred to the Special Investigations Unit with that point listed, and the customer is told only that it is being reviewed.
