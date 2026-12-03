# UnderCover Evaluation Report: v6-all-75-luna-low

## Configuration

- **Run name:** `v6-all-75-luna-low-20261201-210029`
- **Langfuse session ID:** `eval-v6-all-75-luna-low-20261201-210029`
- **Langfuse dataset:** `all-75-claims` (75 claims)
- **Model:** `openai/gpt-6-luna` (`reasoning_effort=low`)
- **Policy wording:** `policy_wording.md`
- **Claims manual:** `claims_manual.md`
- **Payout calculation tool:** enabled (`POST /api/payout/calculate`)
- **Langfuse run URL:** https://cloud.langfuse.com/project/cmwe0n7c300yiad0e4q27mi20/datasets/cmx56l3gn007pad0k0c6k1o3q/runs/37ec55b0-d89f-41ed-b2c0-dc0de183b5ae

## Headline Metrics

| Metric | Value | Notes |
| :--- | ---: | :--- |
| Full Accuracy (decision + payout within $1) | 90.7% | 68/75 claims |
| Decision Accuracy (confusion diagonal) | 90.7% | 68/75 claims |
| Cohen's Kappa | 0.838 | Chance-adjusted agreement with handlers |
| Approval Precision | 97.6% | Handler approved / Agent approved |
| Approval Recall | 91.1% | Agent approved / Handler approved |
| Approval F1 | 0.943 | Harmonic mean of precision and recall |
| Straight-Through Rate | 80.0% | Handler benchmark: 81.3% |
| Total Cost of Mistakes | $6,176.00 | Average $82.35 per claim |
| Matched Approval Payout MAE | $0.00 | Exact (<= $1): 100.0% |
| Payout Tool Usage (on approvals) | 100.0% | Share of agent approvals calling `calculate_payout` |
| Found Fact (RAG Recall) | 79.2% | 19/24 claims needing external facts |
| Total LLM Cost | $0.0000 | Total tokens: 1,729,460 |
| Average Latency per Claim | 10.10s | End-to-end subagent wall-clock time |

## Breakdown by Difficulty Tier

| Tier | Claims | Accuracy | Decision Acc | Kappa | Straight-Through | Mistake Cost | Payout MAE | Avg Latency |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **easy** | 25 | 88.0% | 88.0% | 0.800 | 72.0% | $1,626.00 | $0.00 | 11.03s |
| **even_harder** | 25 | 96.0% | 96.0% | 0.919 | 92.0% | $1,500.00 | $0.00 | 10.50s |
| **hard** | 25 | 88.0% | 88.0% | 0.801 | 76.0% | $3,050.00 | $0.00 | 8.79s |

## Confusion Matrix

| Handler \ Agent | approve | decline | refer | Total |
| :--- | ---: | ---: | ---: | ---: |
| **approve** | 41 | 3 | 1 | 45 |
| **decline** | 1 | 14 | 1 | 16 |
| **refer** | 0 | 1 | 13 | 14 |
| **Total** | 42 | 18 | 15 | 75 |

## Mistake Breakdown

| Category | Claims | Mistake Cost (USD) |
| :--- | ---: | ---: |
| Exact match (decision + payout within $1) | 68 | $0.00 |
| Wrong payout on matched approval | 0 | $0.00 |
| Wrongful decline ($1,500 penalty each) | 4 | $6,000.00 |
| Wrongful payment (cost = amount paid) | 1 | $76.00 |
| Needless referral ($50 penalty each) | 2 | $100.00 |

## Per-Claim Results

| Claim | Type | Handler | Agent | Handler Payout | Agent Payout | Outcome | Mistake Cost | Payout Tool | LLM Cost |
| :--- | :--- | :--- | :--- | ---: | ---: | :--- | ---: | :---: | ---: |
| CLM-1101 | trip_delay | approve | approve | $580.00 | $580.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1102 | baggage | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1103 | baggage | approve | approve | $956.00 | $956.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1104 | baggage | approve | refer | $250.00 | $0.00 | needless_referral | $50.00 | no | $0.0000 |
| CLM-1105 | trip_cancellation | approve | decline | $2,400.00 | $0.00 | wrongful_decline | $1,500.00 | no | $0.0000 |
| CLM-1106 | baggage | approve | approve | $250.00 | $250.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1107 | trip_delay | decline | approve | $0.00 | $76.00 | wrongful_payment | $76.00 | yes | $0.0000 |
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
| CLM-1119 | emergency_medical | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1120 | trip_delay | approve | approve | $404.00 | $404.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1121 | baggage | approve | approve | $490.00 | $490.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1122 | baggage_delay | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1123 | trip_delay | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1124 | baggage | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1125 | baggage_delay | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1201 | baggage | approve | approve | $553.28 | $553.28 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1202 | baggage | approve | approve | $2,048.44 | $2,048.44 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1203 | baggage | approve | approve | $2,910.44 | $2,910.44 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1204 | trip_interruption | approve | approve | $4,787.25 | $4,787.25 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1205 | trip_delay | approve | approve | $1,021.14 | $1,021.14 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1206 | baggage | approve | approve | $1,450.01 | $1,450.01 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1207 | baggage | approve | approve | $1,306.72 | $1,306.72 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1208 | emergency_medical | approve | approve | $3,668.80 | $3,668.80 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1209 | emergency_medical | approve | approve | $4,180.15 | $4,180.15 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1210 | trip_cancellation | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1211 | baggage | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1212 | baggage_delay | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1213 | baggage | decline | refer | $0.00 | $0.00 | needless_referral | $50.00 | no | $0.0000 |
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
| CLM-1303 | trip_delay | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1304 | trip_delay | approve | approve | $300.00 | $300.00 | exact_match | $0.00 | yes | $0.0000 |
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
| CLM-1316 | emergency_medical | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1317 | emergency_medical | approve | approve | $1,173.90 | $1,173.90 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1318 | emergency_medical | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1319 | emergency_medical | approve | approve | $432.40 | $432.40 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1320 | baggage | approve | approve | $663.67 | $663.67 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1321 | trip_interruption | approve | approve | $2,875.80 | $2,875.80 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1322 | baggage_delay | approve | approve | $300.00 | $300.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1323 | passport | approve | approve | $205.40 | $205.40 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1324 | baggage | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1325 | emergency_medical | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | yes | $0.0000 |

## Error Analysis

### CLM-1104 — Dentures lost overboard during rough seas (`needless_referral`)
- **Handler:** `approve` ($250.00)
- **Agent:** `refer` ($0.00) | Mistake cost: $50.00 | Payout tool used: False
- **Agent reason:** The prechecks show no repeat-claim trigger or possible duplicate; the loss occurred during the covered August 1–8 trip and was filed within 90 days, with no storm or strike known-event issue. The cruise incident note documents the loss and witness, and the paid replacement invoice postdates the incident with no contradictory item list or dates; however, this was a loss overboard, not theft, and no required carrier loss report is provided, so the claim needs that report before it can be assessed under Policy §5 and Manual §5.
- **Handler reason:** Accidental loss during the covered trip, confirmed by the ship's incident note. A set of dentures is one item, so it counts at the $300 per-item limit on Premium, and the $50 deductible comes off.

### CLM-1105 — Trek to Machu Picchu canceled after breaking an ankle at pickleball (`wrongful_decline`)
- **Handler:** `approve` ($2,400.00)
- **Agent:** `decline` ($0.00) | Mistake cost: $1,500.00 | Payout tool used: False
- **Agent reason:** The SIU prechecks are clear: no repeat-claim trigger and no possible duplicate; the claim was filed within 90 days, and the physician and supplier documents support the injury, payment, and $0 refund with no contradictory dates or item list. However, the injury occurred July 26, before the covered trip dates of August 3–14, 2026; the 24-hour police-report and waiting-period rules and any storm/strike announcement timing do not apply to this cancellation. General Exclusions, Section 9, state that no benefit pays for “Anything that happens outside the dates of your covered trip,” so the claim is declined.
- **Handler reason:** The customer's own injury, confirmed in writing by a physician who states he is not fit for the trek, is a covered reason. The tour operator confirms that nothing is refunded. The cost is inside both the trip cost on the policy and the $5,000 maximum. The payout is over $1,000, so payment needs sign-off.

### CLM-1107 — Four hour delay leaving Houston because of a swarm of bees on the wing (`wrongful_payment`)
- **Handler:** `decline` ($0.00)
- **Agent:** `approve` ($76.00) | Mistake cost: $76.00 | Payout tool used: True
- **Agent reason:** Prechecks show no repeat-claim trigger or possible duplicate; the July 24, 2026 incident was within the covered trip, filed within 90 days, and no pre-purchase storm or strike announcement applies. The carrier confirms a 4-hour-20-minute delay caused by bees, exceeding the First plan's 3-hour wait; the carrier confirmation states the cause and receipts support both meal expenses, with no contradictory dates or item lists, so the Trip Delay requirements are met.
- **Handler reason:** The delay of 4 hours 20 minutes is past the 3 hour waiting period on First and the carrier confirms the times and the cause. Trip Delay pays only when the delay is caused by a mechanical or crew problem, a canceled service, severe weather or a strike. The carrier says the cause was a swarm of bees and that no fault was found with the aircraft, so the cause is not one the wording covers.

### CLM-1213 — Beach bag stolen while we were swimming in Tulum (`needless_referral`)
- **Handler:** `decline` ($0.00)
- **Agent:** `refer` ($0.00) | Mistake cost: $50.00 | Payout tool used: False
- **Agent reason:** The repeat-claim and duplicate prechecks are clear, and the claim was filed within 90 days for an incident during the covered trip; the theft was reported about 2 hours 20–40 minutes after it occurred, within the 24-hour requirement, with no storm or strike issue. However, the police report describes only a beach bag taken and does not list the expensive smartphone, camera, and sunglasses claimed, so the report and item list conflict; under Manual §§5 and 8, refer to SIU for review rather than decide coverage, including the unattended-belongings exclusion under Policy §5.
- **Handler reason:** The wording does not cover belongings left unattended, out of sight and out of reach in a public place. A bag on the sand 40 meters from the water while the customer swam was out of her reach in a public place. The police report was made in time, but the exclusion applies.

### CLM-1218 — Beach week canceled when a hurricane closed the airport (`wrongful_decline`)
- **Handler:** `approve` ($4,427.95)
- **Agent:** `decline` ($0.00) | Mistake cost: $1,500.00 | Payout tool used: False
- **Agent reason:** The claim is filed within 90 days and no repeat-claim or duplicate precheck applies; however, the incident is outside the policy trip dates (September 8 versus September 10–17), and the storm was already publicly named September 4, before purchase on March 2, so the known-event exclusion also applies. Required cancellation/refund and payment evidence is present, and the carrier and supplier documents are consistent with the listed costs and refunds; under Sections 2 and 9 this cancellation is not payable.
- **Handler reason:** Severe weather stopped the carrier's service for more than 24 hours, a covered reason. The storm was named on September 4, after the policy was bought on March 2, so it was not publicly known at purchase. The prepaid costs are $6,496.95. The refunds of $1,224, $238.50, $98, $112.50 and $96 and the credits of $300 come off, leaving $4,427.95, inside the Premium maximum of $5,000. The payout needs sign-off.

### CLM-1225 — Portugal trip canceled for my father's emergency surgery (`wrongful_decline`)
- **Handler:** `refer` ($0.00)
- **Agent:** `decline` ($0.00) | Mistake cost: $1,500.00 | Payout tool used: False
- **Agent reason:** The prechecks show no repeat-claim trigger or possible duplicate. The cancellation was filed within 90 days, but the incident is marked outside the covered trip dates; the trip is scheduled for September 5–14, 2026, while the father's surgery was September 1, so the trip-cancellation trigger arose before the covered trip began. The supplier letters confirm the bookings were paid, non-refundable, and canceled without refunds, but the required physician's written statement confirming the covered reason is missing; nevertheless the timing exclusion is dispositive, and the policy covers cancellation only for a listed reason affecting a covered trip (Sections 2 and 9).
- **Handler reason:** A parent's sickness is a covered reason, but the wording needs it confirmed in writing by a physician, and there is no physician's statement yet. Refer with a request for the surgeon's letter. The claim waits and is not declined.

### CLM-1302 — Cancun vacation canceled when Hurricane Tobias closed the airport (`wrongful_decline`)
- **Handler:** `approve` ($2,473.00)
- **Agent:** `decline` ($0.00) | Mistake cost: $1,500.00 | Payout tool used: False
- **Agent reason:** The SIU prechecks are clear (no repeat trigger or possible duplicate), and the storm was publicly identified on August 18, 2026, after the policy purchase on June 11; however, the claimed cancellation incident is August 20, before the covered trip begins August 21. Section 9 excludes anything outside the covered trip dates, so the supporting cancellation and refund documents cannot make this trip-cancellation loss payable.
- **Handler reason:** Hurricane Tobias stopped Northwind's service to Cancun for more than 24 hours, a covered reason under section 2. Tobias was named on August 18, more than two months after the policy was bought on June 11, so it was not publicly known when the policy was bought. The prepaid costs come to $3,197, less the hotel's refund of $684 and the transfer company's $40 credit, leaving $2,473, inside the trip cost and the Premium maximum. The payout needs sign-off.
