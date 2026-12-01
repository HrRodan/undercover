# UnderCover Evaluation Report: v6-orig-policy-payout-guard-even-harder-25

## Configuration

- **Run name:** `v6-orig-policy-payout-guard-even-harder-25-20261201-203151`
- **Langfuse session ID:** `eval-v6-orig-policy-payout-guard-even-harder-25-20261201-203151`
- **Langfuse dataset:** `even-harder-claims` (25 claims)
- **Model:** `openai/gpt-6-luna` (`reasoning_effort=low`)
- **Policy wording:** `policy_wording.md`
- **Claims manual:** `claims_manual.md`
- **Payout calculation tool:** enabled (`POST /api/payout/calculate`)
- **Langfuse run URL:** https://cloud.langfuse.com/project/cmwe0n7c300yiad0e4q27mi20/datasets/cmx53t2vw01yuad0dfa85yp3r/runs/e51fd5ba-383f-4bc1-bad8-222e6aea94a3

## Headline Metrics

| Metric | Value | Notes |
| :--- | ---: | :--- |
| Full Accuracy (decision + payout within $1) | 100.0% | 25/25 claims |
| Decision Accuracy (confusion diagonal) | 100.0% | 25/25 claims |
| Cohen's Kappa | 1.000 | Chance-adjusted agreement with handlers |
| Approval Precision | 100.0% | Handler approved / Agent approved |
| Approval Recall | 100.0% | Agent approved / Handler approved |
| Approval F1 | 1.000 | Harmonic mean of precision and recall |
| Straight-Through Rate | 92.0% | Handler benchmark: 92.0% |
| Total Cost of Mistakes | $0.00 | Average $0.00 per claim |
| Matched Approval Payout MAE | $0.00 | Exact (<= $1): 100.0% |
| Payout Tool Usage (on approvals) | 100.0% | Share of agent approvals calling `calculate_payout` |
| Found Fact (RAG Recall) | 100.0% | 19/19 claims needing external facts |
| Total LLM Cost | $0.0000 | Total tokens: 735,281 |
| Average Latency per Claim | 11.79s | End-to-end subagent wall-clock time |

## Confusion Matrix

| Handler \ Agent | approve | decline | refer | Total |
| :--- | ---: | ---: | ---: | ---: |
| **approve** | 17 | 0 | 0 | 17 |
| **decline** | 0 | 6 | 0 | 6 |
| **refer** | 0 | 0 | 2 | 2 |
| **Total** | 17 | 6 | 2 | 25 |

## Mistake Breakdown

| Category | Claims | Mistake Cost (USD) |
| :--- | ---: | ---: |
| Exact match (decision + payout within $1) | 25 | $0.00 |
| Wrong payout on matched approval | 0 | $0.00 |
| Wrongful decline ($1,500 penalty each) | 0 | $0.00 |
| Wrongful payment (cost = amount paid) | 0 | $0.00 |
| Needless referral ($50 penalty each) | 0 | $0.00 |

## Per-Claim Results

| Claim | Type | Handler | Agent | Handler Payout | Agent Payout | Outcome | Mistake Cost | Payout Tool | LLM Cost |
| :--- | :--- | :--- | :--- | ---: | ---: | :--- | ---: | :---: | ---: |
| CLM-1301 | trip_cancellation | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1302 | trip_cancellation | approve | approve | $2,473.00 | $2,473.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1303 | trip_delay | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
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
| CLM-1316 | emergency_medical | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1317 | emergency_medical | approve | approve | $1,173.90 | $1,173.90 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1318 | emergency_medical | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1319 | emergency_medical | approve | approve | $432.40 | $432.40 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1320 | baggage | approve | approve | $663.67 | $663.67 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1321 | trip_interruption | approve | approve | $2,875.80 | $2,875.80 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1322 | baggage_delay | approve | approve | $300.00 | $300.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1323 | passport | approve | approve | $205.40 | $205.40 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1324 | baggage | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1325 | emergency_medical | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | yes | $0.0000 |

## Error Analysis

All claims matched the handler decision and payout within $1.00.
