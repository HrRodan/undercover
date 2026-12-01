# UnderCover Evaluation Report: baseline-luna-low-payout-tool

## Configuration

- **Run name:** `baseline-luna-low-payout-tool-20261128-213731`
- **Langfuse session ID:** `eval-baseline-luna-low-payout-tool-20261128-213731`
- **Langfuse dataset:** `harder-claims` (25 claims)
- **Model:** `openai/gpt-6-luna` (`reasoning_effort=low`)
- **Policy wording:** `policy_wording_short_optimized.md`
- **Claims manual:** `claims_manual.md`
- **Payout calculation tool:** enabled (`POST /api/payout/calculate`)
- **Langfuse run URL:** https://cloud.langfuse.com/project/cmwe0n7c300yiad0e4q27mi20/datasets/cmx0wonxn0494ad0g51uingg3/runs/fb8c1dcc-622c-4f85-bd3a-f1dba7a1e185

## Headline Metrics

| Metric | Value | Notes |
| :--- | ---: | :--- |
| Full Accuracy (decision + payout within $1) | 72.0% | 18/25 claims |
| Decision Accuracy (confusion diagonal) | 76.0% | 19/25 claims |
| Cohen's Kappa | 0.626 | Chance-adjusted agreement with handlers |
| Approval Precision | 90.0% | Handler approved / Agent approved |
| Approval Recall | 64.3% | Agent approved / Handler approved |
| Approval F1 | 0.750 | Harmonic mean of precision and recall |
| Straight-Through Rate | 64.0% | Handler benchmark: 76.0% |
| Total Cost of Mistakes | $3,751.50 | Average $150.06 per claim |
| Matched Approval Payout MAE | $8.78 | Exact (<= $1): 88.9% |
| Payout Tool Usage (on approvals) | 100.0% | Share of agent approvals calling `calculate_payout` |
| Total LLM Cost | $0.0000 | Total tokens: 1,199,682 |
| Average Latency per Claim | 16.82s | End-to-end subagent wall-clock time |

## Confusion Matrix

| Handler \ Agent | approve | decline | refer | Total |
| :--- | ---: | ---: | ---: | ---: |
| **approve** | 9 | 2 | 3 | 14 |
| **decline** | 1 | 4 | 0 | 5 |
| **refer** | 0 | 0 | 6 | 6 |
| **Total** | 10 | 6 | 9 | 25 |

## Mistake Breakdown

| Category | Claims | Mistake Cost (USD) |
| :--- | ---: | ---: |
| Exact match (decision + payout within $1) | 18 | $0.00 |
| Wrong payout on matched approval | 1 | $79.00 |
| Wrongful decline ($1,500 penalty each) | 2 | $3,000.00 |
| Wrongful payment (cost = amount paid) | 1 | $522.50 |
| Needless referral ($50 penalty each) | 3 | $150.00 |

## Per-Claim Results

| Claim | Type | Handler | Agent | Handler Payout | Agent Payout | Outcome | Mistake Cost | Payout Tool | LLM Cost |
| :--- | :--- | :--- | :--- | ---: | ---: | :--- | ---: | :---: | ---: |
| CLM-1201 | baggage | approve | approve | $553.28 | $553.28 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1202 | baggage | approve | approve | $2,048.44 | $2,048.44 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1203 | baggage | approve | approve | $2,910.44 | $2,910.44 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1204 | trip_interruption | approve | approve | $4,787.25 | $4,787.25 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1205 | trip_delay | approve | approve | $1,021.14 | $1,021.14 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1206 | baggage | approve | approve | $1,450.01 | $1,450.01 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1207 | baggage | approve | refer | $1,306.72 | $0.00 | needless_referral | $50.00 | no | $0.0000 |
| CLM-1208 | emergency_medical | approve | approve | $3,668.80 | $3,668.80 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1209 | emergency_medical | approve | decline | $4,180.15 | $0.00 | wrongful_decline | $1,500.00 | yes | $0.0000 |
| CLM-1210 | trip_cancellation | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1211 | baggage | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1212 | baggage_delay | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1213 | baggage | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1214 | trip_delay | approve | approve | $622.60 | $622.60 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1215 | baggage | approve | approve | $1,415.78 | $1,494.78 | wrong_payout | $79.00 | yes | $0.0000 |
| CLM-1216 | baggage | approve | refer | $1,677.90 | $0.00 | needless_referral | $50.00 | no | $0.0000 |
| CLM-1217 | emergency_medical | approve | decline | $1,335.90 | $0.00 | wrongful_decline | $1,500.00 | no | $0.0000 |
| CLM-1218 | trip_cancellation | approve | refer | $4,427.95 | $0.00 | needless_referral | $50.00 | no | $0.0000 |
| CLM-1219 | baggage | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1220 | emergency_medical | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1221 | trip_delay | decline | approve | $0.00 | $522.50 | wrongful_payment | $522.50 | yes | $0.0000 |
| CLM-1222 | emergency_medical | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1223 | baggage | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1224 | baggage | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1225 | trip_cancellation | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |

## Error Analysis

### CLM-1207 — Backpack pulled off my chair at a cafe in Barcelona (`needless_referral`)
- **Handler:** `approve` ($1,306.72)
- **Agent:** `refer` ($0.00) | Mistake cost: $50.00 | Payout tool used: False
- **Agent reason:** Refer to the Special Investigations Unit because the sketchbook is claimed at $950 while the receipt documents a $32.50 purchase, and the customer attributes the difference to the drawings; this is a material amount conflict under Manual §8 and the claimed value of the drawings is excluded under Wording §5. The customer has no prior claims, and the timely police report supports the reported theft; SIU should review the discrepancy before any decision.
- **Handler reason:** Belongings are unattended only when out of sight and out of reach. The backpack hung on the customer's own chair, within reach, so it was attended, and the theft was reported the same day. The phone, the sunglasses and the glasses count at the $300 per-item limit on Premium, and cash is covered up to $100 in all. For the sketchbook we pay for the physical item at $32.50 and not for the drawings. The items come to $1,606.72. The phone insurer's $250 comes off, then the $50 deductible, leaving $1,306.72, inside the $1,500 maximum. The payout needs sign-off.

### CLM-1209 — Broken wrist and a head wound when I fell out of a raft (`wrongful_decline`)
- **Handler:** `approve` ($4,180.15)
- **Agent:** `decline` ($0.00) | Mistake cost: $1,500.00 | Payout tool used: True
- **Agent reason:** The incident report confirms rafting on grade 3 water, which is not a listed adventure sport requiring the Adventure Sports add-on (which applies to white-water rafting above grade 3); the policy has no add-on. Emergency Medical therefore covers this otherwise sudden injury, but the Portland orthopedic follow-up occurred after the trip at home and is excluded as care that could wait until home. The covered on-trip medical charges total $4,680.15; subtracting the $500 third-party payment and $0 First-plan deductible gives a positive eligible amount, so this claim should be approved, not declined.
- **Handler reason:** The wording lists white-water rafting above grade 3 as an adventure sport. The river was grade 3, which is not above grade 3, so the exclusion does not apply and no add-on is needed. The treatment in Cusco comes to $4,680.15. The follow-up in Portland could wait until home and is left out. The rafting company's $500 comes off, with no deductible on First, so the payout is $4,180.15, which needs sign-off.

### CLM-1215 — Suitcase lost on the way to a wedding in Vienna (`wrong_payout`)
- **Handler:** `approve` ($1,415.78)
- **Agent:** `approve` ($1,494.78) | Mistake cost: $79.00 | Payout tool used: True
- **Agent reason:** Carrier loss is supported by the carrier report and settlement letter, and receipts substantiate items over $100; no prior claims are recorded. Applying per-item/set limits, the $2,950 carrier payment, the $50 baggage deductible and the $1,500 baggage maximum under §§5 and 10 yields $1,494.78.
- **Handler reason:** The carrier has declared the bag lost. A suit is one item, so the jacket and trousers count together at the $300 per-item limit on Premium, as do each evening dress, the suitcase, the leather jacket, the boots and the pair of earrings. Headphones and a hair dryer are not on the Electronics Plus list, so they count at $300 too. The blouses are three items at $139.95, so that line is paid in full. The items come to $4,415.78. The carrier's $2,950 comes off, then the $50 deductible, leaving $1,415.78, inside the $1,500 maximum. The payout needs sign-off.

### CLM-1216 — Hotel room burgled in Mexico City (`needless_referral`)
- **Handler:** `approve` ($1,677.90)
- **Agent:** `refer` ($0.00) | Mistake cost: $50.00 | Payout tool used: False
- **Agent reason:** Refer to the Special Investigations Unit under Manual Section 8: receipts for the camera, lens, necklace, and weekend bag are dated before the incident despite being attached as proof of the stolen items, and the ATM receipt is from the day before. These date discrepancies require review; the loss otherwise appears potentially covered, with theft report, value documentation, and hotel-insurer payment provided.
- **Handler reason:** A locked hotel room is not a place the public can get to, so the belongings were not unattended, and the police were called that night. Electronics Plus raises the limit to $1,200 for the laptop and for the camera with its lens, which is one item; the smartwatch is paid as claimed. Headphones are not on the list and count at the $500 per-item limit on First, as does the necklace. Cash is covered up to $100. The items come to $4,777.90. The hotel insurer's $3,100 comes off, with no deductible on First. The payout of $1,677.90 is inside the $3,000 maximum and needs sign-off.

### CLM-1217 — Burst eardrum on a shallow dive in Roatan (`wrongful_decline`)
- **Handler:** `approve` ($1,335.90)
- **Agent:** `decline` ($0.00) | Mistake cost: $1,500.00 | Payout tool used: False
- **Agent reason:** The medical records and dive log establish that the eardrum injury was caused by scuba diving, a listed adventure sport, and the policy has no Adventure Sports add-on. Emergency Medical excludes adventure-sports injuries without that add-on, so the medical bills are not payable; the prepaid unused dives are not covered under this benefit.
- **Handler reason:** Scuba diving is an adventure sport only deeper than 10 meters, and the dive log shows 9 meters, so no add-on is needed. The treatment in Roatan comes to $1,385.90. The review at home could wait until home and is left out, and the missed dives are not treatment. The $50 deductible leaves $1,335.90, which needs sign-off.

### CLM-1218 — Beach week canceled when a hurricane closed the airport (`needless_referral`)
- **Handler:** `approve` ($4,427.95)
- **Agent:** `refer` ($0.00) | Mistake cost: $50.00 | Payout tool used: False
- **Agent reason:** The documented hurricane-related carrier cancellation appears to meet the covered severe-weather reason in Policy Wording §2, and supplier refund details are provided. Required proof of payment for the prepaid trip costs is not in the file; please provide receipts, card statements, or supplier confirmation that the bookings were paid, as required by Claims Manual §5.
- **Handler reason:** Severe weather stopped the carrier's service for more than 24 hours, a covered reason. The storm was named on September 4, after the policy was bought on March 2, so it was not publicly known at purchase. The prepaid costs are $6,496.95. The refunds of $1,224, $238.50, $98, $112.50 and $96 and the credits of $300 come off, leaving $4,427.95, inside the Premium maximum of $5,000. The payout needs sign-off.

### CLM-1221 — Twenty hours stuck in Paris by an air traffic control strike (`wrongful_payment`)
- **Handler:** `decline` ($0.00)
- **Agent:** `approve` ($522.50) | Mistake cost: $522.50 | Payout tool used: True
- **Agent reason:** Carrier confirmation establishes a 20-hour delay caused by a strike, exceeding the 3-hour waiting period, and receipts support the hotel, meals, and local taxi expenses. The $60 car-rental change fee is excluded as a consequential loss; the covered expenses total $522.50 under the First plan limit.
- **Handler reason:** The strike was announced on May 28, 2026, before the policy was bought on June 3, so it was publicly known and no benefit pays for it.
