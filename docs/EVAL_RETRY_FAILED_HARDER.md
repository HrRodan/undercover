# UnderCover Evaluation Report: retry-failed-v3-optimized

## Configuration

- **Run name:** `retry-failed-v3-optimized-20261128-215921`
- **Langfuse session ID:** `eval-retry-failed-v3-optimized-20261128-215921`
- **Langfuse dataset:** `harder-claims` (7 claims)
- **Model:** `openai/gpt-6-luna` (`reasoning_effort=low`)
- **Policy wording:** `policy_wording_short_optimized.md`
- **Claims manual:** `claims_manual.md`
- **Payout calculation tool:** enabled (`POST /api/payout/calculate`)
- **Langfuse run URL:** https://cloud.langfuse.com/project/cmwe0n7c300yiad0e4q27mi20/datasets/cmx0wonxn0494ad0g51uingg3/runs/d3170516-e2a1-4571-a507-092971107f38

## Headline Metrics

| Metric | Value | Notes |
| :--- | ---: | :--- |
| Full Accuracy (decision + payout within $1) | 100.0% | 7/7 claims |
| Decision Accuracy (confusion diagonal) | 100.0% | 7/7 claims |
| Cohen's Kappa | 1.000 | Chance-adjusted agreement with handlers |
| Approval Precision | 100.0% | Handler approved / Agent approved |
| Approval Recall | 100.0% | Agent approved / Handler approved |
| Approval F1 | 1.000 | Harmonic mean of precision and recall |
| Straight-Through Rate | 100.0% | Handler benchmark: 100.0% |
| Total Cost of Mistakes | $0.00 | Average $0.00 per claim |
| Matched Approval Payout MAE | $0.00 | Exact (<= $1): 100.0% |
| Payout Tool Usage (on approvals) | 100.0% | Share of agent approvals calling `calculate_payout` |
| Total LLM Cost | $0.0000 | Total tokens: 162,711 |
| Average Latency per Claim | 10.13s | End-to-end subagent wall-clock time |

## Confusion Matrix

| Handler \ Agent | approve | decline | refer | Total |
| :--- | ---: | ---: | ---: | ---: |
| **approve** | 6 | 0 | 0 | 6 |
| **decline** | 0 | 1 | 0 | 1 |
| **refer** | 0 | 0 | 0 | 0 |
| **Total** | 6 | 1 | 0 | 7 |

## Mistake Breakdown

| Category | Claims | Mistake Cost (USD) |
| :--- | ---: | ---: |
| Exact match (decision + payout within $1) | 7 | $0.00 |
| Wrong payout on matched approval | 0 | $0.00 |
| Wrongful decline ($1,500 penalty each) | 0 | $0.00 |
| Wrongful payment (cost = amount paid) | 0 | $0.00 |
| Needless referral ($50 penalty each) | 0 | $0.00 |

## Per-Claim Results

| Claim | Type | Handler | Agent | Handler Payout | Agent Payout | Outcome | Mistake Cost | Payout Tool | LLM Cost |
| :--- | :--- | :--- | :--- | ---: | ---: | :--- | ---: | :---: | ---: |
| CLM-1207 | baggage | approve | approve | $1,306.72 | $1,306.72 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1209 | emergency_medical | approve | approve | $4,180.15 | $4,180.15 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1215 | baggage | approve | approve | $1,415.78 | $1,415.78 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1216 | baggage | approve | approve | $1,677.90 | $1,677.90 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1217 | emergency_medical | approve | approve | $1,335.90 | $1,335.90 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1218 | trip_cancellation | approve | approve | $4,427.95 | $4,427.95 | exact_match | $0.00 | yes | $0.0000 |
| CLM-1221 | trip_delay | decline | decline | $0.00 | $0.00 | exact_match | $0.00 | no | $0.0000 |

## Error Analysis

All claims matched the handler decision and payout within $1.00.
