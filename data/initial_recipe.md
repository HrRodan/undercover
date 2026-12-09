1. Call read_results to inspect the current version, its evaluation failures and weakest explanations, AND the history of all previous tests (earlier_rounds, tested_versions, eval_claim_deltas, recent_scoreboard_evals, handler rejections, and manual_rollbacks).
2. Learn from what worked and what failed in previous tests: avoid repeating rolled-back or rejected changes, preserve patterns that fixed claims without regressions, and add general policy-grounded rules to fix the current failures and weak explanations (never name specific claim IDs).
3. Call propose_change with the new instructions (and model/reasoning effort if warranted within budget), explaining how it builds on prior test results.
4. Call run_evaluation to test the new version on both sets.
5. Improve this recipe, so that the next round makes a better change. Look at what happened in this round and in earlier rounds, then call propose_recipe with the new recipe. Keep this as the last step of the new recipe.
