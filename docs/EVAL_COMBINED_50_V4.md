# UnderCover Evaluation Report: v4-fast-prechecks-combined-50

## Configuration

- **Run name:** `v4-fast-prechecks-combined-50-20261201-195225`
- **Langfuse session ID:** `eval-v4-fast-prechecks-combined-50-20261201-195225`
- **Langfuse dataset:** `combined-50-claims` (50 claims)
- **Model:** `openai/gpt-6-luna` (`reasoning_effort=low`)
- **Policy wording:** `policy_wording_short_optimized.md`
- **Claims manual:** `claims_manual.md`
- **Payout calculation tool:** enabled (`POST /api/payout/calculate`)
- **Langfuse run URL:** https://cloud.langfuse.com/project/cmwe0n7c300yiad0e4q27mi20/datasets/cmx0ygzcj04ozad0hrlkok625/runs/20c06b24-8b46-4088-98f3-b9abbb02de57

## Headline Metrics

| Metric | Value | Notes |
| :--- | ---: | :--- |
| Full Accuracy (decision + payout within $1) | 100.0% | 50/50 claims |
| Decision Accuracy (confusion diagonal) | 100.0% | 50/50 claims |
| Cohen's Kappa | 1.000 | Chance-adjusted agreement with handlers |
| Approval Precision | 100.0% | Handler approved / Agent approved |
| Approval Recall | 100.0% | Agent approved / Handler approved |
| Approval F1 | 1.000 | Harmonic mean of precision and recall |
| Straight-Through Rate | 76.0% | Handler benchmark: 76.0% |
| Total Cost of Mistakes | $0.00 | Average $0.00 per claim |
| Matched Approval Payout MAE | $0.00 | Exact (<= $1): 100.0% |
| Payout Tool Usage (on approvals) | 100.0% | Share of agent approvals calling `calculate_payout` |
| Total LLM Cost | $0.0000 | Total tokens: 801,438 |
| Average Latency per Claim | 8.94s | End-to-end subagent wall-clock time |

## Breakdown by Difficulty Tier

| Tier | Claims | Accuracy | Decision Acc | Kappa | Straight-Through | Mistake Cost | Payout MAE | Avg Latency |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **easy** | 25 | 100.0% | 100.0% | 1.000 | 76.0% | $0.00 | $0.00 | 7.58s |
| **hard** | 25 | 100.0% | 100.0% | 1.000 | 76.0% | $0.00 | $0.00 | 10.29s |

## Confusion Matrix

| Handler \ Agent | approve | decline | refer | Total |
| :--- | ---: | ---: | ---: | ---: |
| **approve** | 28 | 0 | 0 | 28 |
| **decline** | 0 | 10 | 0 | 10 |
| **refer** | 0 | 0 | 12 | 12 |
| **Total** | 28 | 10 | 12 | 50 |

## Mistake Breakdown

| Category | Claims | Mistake Cost (USD) |
| :--- | ---: | ---: |
| Exact match (decision + payout within $1) | 50 | $0.00 |
| Wrong payout on matched approval | 0 | $0.00 |
| Wrongful decline ($1,500 penalty each) | 0 | $0.00 |
| Wrongful payment (cost = amount paid) | 0 | $0.00 |
| Needless referral ($50 penalty each) | 0 | $0.00 |

## Per-Claim Results

| Claim | Type | Handler | Agent | Handler Payout | Agent Payout | Outcome | Mistake Cost | Payout Tool | LLM Cost |
| :--- | :--- | :--- | :--- | ---: | ---: | :--- | ---: | :---: | ---: |
| CLM-1101 | trip_delay | approve | approve | $580.00 | $580.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1102 | baggage | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1103 | baggage | approve | approve | $956.00 | $956.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1104 | baggage | approve | approve | $250.00 | $250.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1105 | trip_cancellation | approve | approve | $2,400.00 | $2,400.00 | exact_match | $0.00 | yes | $0.0000 |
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
| CLM-1124 | baggage | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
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
| CLM-1213 | baggage | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1214 | trip_delay | approve | approve | $622.60 | $622.60 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1215 | baggage | approve | approve | $1,415.78 | $1,415.78 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1216 | baggage | approve | approve | $1,677.90 | $1,677.90 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1217 | emergency_medical | approve | approve | $1,335.90 | $1,335.90 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1218 | trip_cancellation | approve | approve | $4,427.95 | $4,427.95 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1219 | baggage | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1220 | emergency_medical | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1221 | trip_delay | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1222 | emergency_medical | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1223 | baggage | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1224 | baggage | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |
| CLM-1225 | trip_cancellation | refer | refer | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |

## Error Analysis

All claims matched the handler decision and payout within $1.00.
