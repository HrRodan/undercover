"""Evaluation metrics, Langfuse evaluators, and report formatting for UnderCover."""

from dataclasses import dataclass
from typing import Any

from langfuse import Evaluation

DECISIONS: tuple[str, str, str] = ("approve", "decline", "refer")
WRONGFUL_DECLINE_COST = 1500.0
NEEDLESS_REFERRAL_COST = 50.0
PAYOUT_TOLERANCE = 1.0


@dataclass(frozen=True)
class EvalReportMeta:
    """Metadata describing an evaluation run for report generation."""

    experiment_name: str
    run_name: str
    session_id: str
    dataset_name: str
    model_name: str
    reasoning_effort: str
    policy_wording_file: str
    claims_manual_file: str
    dataset_run_url: str | None = None


def is_right(answer: dict[str, Any], expected: dict[str, Any]) -> bool:
    """Return True when decision matches and payout is within $1.00."""
    ans_dec = str(answer.get("decision", ""))
    exp_dec = str(expected.get("decision", ""))
    ans_pay = float(answer.get("payout") or 0.0)
    exp_pay = float(expected.get("payout") or 0.0)
    return ans_dec == exp_dec and abs(ans_pay - exp_pay) <= PAYOUT_TOLERANCE


def mistake_cost(answer: dict[str, Any], expected: dict[str, Any]) -> float:
    """Calculate the dollar cost of an agent mistake against the handler decision."""
    ans_dec = str(answer.get("decision", "refer"))
    exp_dec = str(expected.get("decision", ""))
    ans_pay = float(answer.get("payout") or 0.0)
    exp_pay = float(expected.get("payout") or 0.0)
    if ans_dec == exp_dec:
        return round(abs(ans_pay - exp_pay), 2) if ans_dec == "approve" else 0.0
    if ans_dec == "decline":
        return WRONGFUL_DECLINE_COST
    if ans_dec == "approve":
        return round(ans_pay, 2)
    return NEEDLESS_REFERRAL_COST


def mistake_category(answer: dict[str, Any], expected: dict[str, Any]) -> str:
    """Classify the outcome into exact_match or a specific business mistake type."""
    ans_dec = str(answer.get("decision", "refer"))
    exp_dec = str(expected.get("decision", ""))
    if is_right(answer, expected):
        return "exact_match"
    if ans_dec == exp_dec:
        return "wrong_payout"
    if ans_dec == "decline":
        return "wrongful_decline"
    if ans_dec == "approve":
        return "wrongful_payment"
    return "needless_referral"


_INTERNAL_NEEDS: frozenset[str] = frozenset({"manual", "history", "policy", "wording"})


def found_fact(answer: dict[str, Any], expected: dict[str, Any]) -> bool | None:
    """Return whether qdrant-find retrieved every required external fact, or None."""
    needs = expected.get("needs")
    if not needs or not isinstance(needs, list):
        return None
    external_needs = [
        str(fact) for fact in needs if str(fact).strip().lower() not in _INTERNAL_NEEDS
    ]
    if not external_needs:
        return None
    retrieved = str(answer.get("retrieved") or "")
    return all(fact in retrieved for fact in external_needs)


def build_score_rows(item_results: list[Any]) -> list[dict[str, Any]]:
    """Build normalized per-claim comparison rows from Langfuse item results."""
    rows: list[dict[str, Any]] = []
    for result in item_results:
        item = result.item
        expected: dict[str, Any] = (
            item.get("expected_output", {})
            if isinstance(item, dict)
            else getattr(item, "expected_output", None) or {}
        )
        item_input: dict[str, Any] = (
            item.get("input", {})
            if isinstance(item, dict)
            else getattr(item, "input", None) or {}
        )
        item_meta: dict[str, Any] = (
            item.get("metadata", {})
            if isinstance(item, dict)
            else getattr(item, "metadata", None) or {}
        )
        claim_id = str(
            item_input.get("claim_id")
            or (item.get("id") if isinstance(item, dict) else getattr(item, "id", ""))
        )
        default_tier = "easy" if claim_id.startswith(("CLM-10", "CLM-11")) else "hard"
        tier = str(item_meta.get("tier") or default_tier)
        answer: dict[str, Any] = (
            result.output if isinstance(result.output, dict) else {}
        )
        agent_dec = str(answer.get("decision") or "refer")
        agent_pay = float(answer.get("payout") or 0.0)
        handler_dec = str(expected.get("decision") or "")
        handler_pay = float(expected.get("payout") or 0.0)
        rows.append(
            {
                "claim_id": claim_id,
                "tier": tier,
                "claim_type": str(item_input.get("claim_type", "")),
                "summary": str(item_input.get("summary", "")),
                "handler": handler_dec,
                "agent": agent_dec,
                "handler_payout": handler_pay,
                "agent_payout": agent_pay,
                "payout_diff": round(agent_pay - handler_pay, 2),
                "decision_match": agent_dec == handler_dec,
                "right": is_right(answer, expected),
                "mistake_type": mistake_category(answer, expected),
                "mistake_cost": mistake_cost(answer, expected),
                "straight_through": agent_dec != "refer",
                "used_payout_tool": bool(answer.get("used_payout_tool", False)),
                "used_memory_search": bool(answer.get("used_memory_search", False)),
                "found_fact": found_fact(answer, expected),
                "llm_cost": float(answer.get("llm_cost") or 0.0),
                "total_tokens": int(answer.get("total_tokens") or 0),
                "latency_seconds": float(answer.get("latency_seconds") or 0.0),
                "sections_read": list(answer.get("sections_read") or []),
                "agent_reason": str(answer.get("reason") or ""),
                "handler_reason": str(expected.get("reason") or ""),
                "trace_id": getattr(result, "trace_id", None),
            }
        )
    rows.sort(key=lambda r: r["claim_id"])
    return rows


def compute_confusion_matrix(
    rows: list[dict[str, Any]],
) -> dict[str, dict[str, int]]:
    """Build a 3x3 confusion matrix indexed by [handler_decision][agent_decision]."""
    matrix: dict[str, dict[str, int]] = {
        h: dict.fromkeys(DECISIONS, 0) for h in DECISIONS
    }
    for row in rows:
        h = str(row["handler"])
        a = str(row["agent"])
        if h in matrix and a in matrix[h]:
            matrix[h][a] += 1
    return matrix


def cohens_kappa(rows: list[dict[str, Any]]) -> float:
    """Compute Cohen's kappa for agent vs. handler decisions."""
    total = len(rows)
    if total == 0:
        return 0.0
    observed = sum(1 for r in rows if r["agent"] == r["handler"]) / total
    expected = 0.0
    for decision in DECISIONS:
        agent_share = sum(1 for r in rows if r["agent"] == decision) / total
        handler_share = sum(1 for r in rows if r["handler"] == decision) / total
        expected += agent_share * handler_share
    if expected >= 1.0:
        return 1.0 if observed >= 1.0 else 0.0
    return (observed - expected) / (1.0 - expected)


def _safe_ratio(numerator: int | float, denominator: int | float) -> float:
    """Return numerator / denominator or 0.0 when denominator is zero."""
    return float(numerator) / float(denominator) if denominator else 0.0


def compute_run_scores(rows: list[dict[str, Any]]) -> dict[str, float]:
    """Compute all aggregate evaluation metrics for a completed experiment run."""
    total = len(rows)
    agent_approvals = [r for r in rows if r["agent"] == "approve"]
    handler_approvals = [r for r in rows if r["handler"] == "approve"]
    matched_approvals = [
        r for r in rows if r["agent"] == "approve" and r["handler"] == "approve"
    ]

    precision = _safe_ratio(
        sum(1 for r in agent_approvals if r["handler"] == "approve"),
        len(agent_approvals),
    )
    recall = _safe_ratio(
        sum(1 for r in handler_approvals if r["agent"] == "approve"),
        len(handler_approvals),
    )
    f1 = (
        (2.0 * precision * recall / (precision + recall))
        if (precision + recall) > 0
        else 0.0
    )
    total_mistake_cost = sum(float(r["mistake_cost"]) for r in rows)
    payout_mae = _safe_ratio(
        sum(abs(float(r["payout_diff"])) for r in matched_approvals),
        len(matched_approvals),
    )
    payout_exact = _safe_ratio(
        sum(1 for r in matched_approvals if abs(float(r["payout_diff"])) <= 1.0),
        len(matched_approvals),
    )

    fact_rows = [r for r in rows if r.get("found_fact") is not None]
    scores: dict[str, float] = {
        "decision_accuracy": round(
            _safe_ratio(sum(1 for r in rows if r["decision_match"]), total), 4
        ),
        "accuracy": round(_safe_ratio(sum(1 for r in rows if r["right"]), total), 4),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1_approve": round(f1, 4),
        "kappa": round(cohens_kappa(rows), 4),
        "cost_of_mistakes": round(total_mistake_cost, 2),
        "avg_mistake_cost": round(_safe_ratio(total_mistake_cost, total), 2),
        "straight_through": round(
            _safe_ratio(sum(1 for r in rows if r["straight_through"]), total), 4
        ),
        "handler_straight_through": round(
            _safe_ratio(sum(1 for r in rows if r["handler"] != "refer"), total), 4
        ),
        "payout_mae_on_matched_approvals": round(payout_mae, 2),
        "payout_exact_rate_on_matched_approvals": round(payout_exact, 4),
        "payout_tool_usage_on_approvals": round(
            _safe_ratio(
                sum(1 for r in agent_approvals if r["used_payout_tool"]),
                len(agent_approvals),
            ),
            4,
        ),
        "llm_cost": round(sum(float(r["llm_cost"]) for r in rows), 6),
        "total_tokens": float(sum(int(r["total_tokens"]) for r in rows)),
        "avg_latency_seconds": round(
            _safe_ratio(sum(float(r["latency_seconds"]) for r in rows), total), 2
        ),
    }
    if fact_rows:
        scores["found_fact"] = round(
            _safe_ratio(sum(1 for r in fact_rows if r["found_fact"]), len(fact_rows)),
            4,
        )
    return scores


def score_claim_item(
    *,
    output: Any,
    expected_output: Any,
    **_kwargs: Any,
) -> list[Evaluation]:
    """Langfuse item evaluator scoring one claim against the handler decision."""
    answer = output if isinstance(output, dict) else {}
    expected = expected_output if isinstance(expected_output, dict) else {}
    category = mistake_category(answer, expected)
    cost = mistake_cost(answer, expected)
    payout_err = round(
        abs(float(answer.get("payout") or 0.0) - float(expected.get("payout") or 0.0)),
        2,
    )
    decision_match = int(
        str(answer.get("decision") or "refer") == str(expected.get("decision") or "")
    )
    right = int(is_right(answer, expected))
    straight_through = int(str(answer.get("decision") or "refer") != "refer")
    used_tool = int(bool(answer.get("used_payout_tool", False)))

    evaluations = [
        Evaluation(
            name="right",
            value=right,
            comment=(
                f"{category}: agent={answer.get('decision')} "
                f"(${float(answer.get('payout') or 0.0):,.2f}) vs "
                f"handler={expected.get('decision')} "
                f"(${float(expected.get('payout') or 0.0):,.2f})"
            ),
        ),
        Evaluation(name="decision_match", value=decision_match),
        Evaluation(name="payout_error", value=payout_err),
        Evaluation(name="mistake_cost", value=cost),
        Evaluation(name="mistake_type", value=category, data_type="CATEGORICAL"),
        Evaluation(name="straight_through", value=straight_through),
        Evaluation(name="used_payout_tool", value=used_tool),
    ]
    fact_hit = found_fact(answer, expected)
    if fact_hit is not None:
        evaluations.append(Evaluation(name="found_fact", value=int(fact_hit)))
    return evaluations


def score_experiment_run(
    *,
    item_results: list[Any],
    **_kwargs: Any,
) -> list[Evaluation]:
    """Langfuse run evaluator recording aggregate metrics on the dataset run."""
    rows = build_score_rows(item_results)
    scores = compute_run_scores(rows)
    return [Evaluation(name=name, value=float(value)) for name, value in scores.items()]


def format_confusion_matrix_md(matrix: dict[str, dict[str, int]]) -> str:
    """Render the 3x3 confusion matrix as a GitHub-flavored Markdown table."""
    lines = [
        "| Handler \\ Agent | approve | decline | refer | Total |",
        "| :--- | ---: | ---: | ---: | ---: |",
    ]
    for h_dec in DECISIONS:
        row_total = sum(matrix[h_dec].values())
        lines.append(
            f"| **{h_dec}** | {matrix[h_dec]['approve']} | "
            f"{matrix[h_dec]['decline']} | {matrix[h_dec]['refer']} | {row_total} |"
        )
    col_totals = {
        a_dec: sum(matrix[h_dec][a_dec] for h_dec in DECISIONS) for a_dec in DECISIONS
    }
    grand_total = sum(col_totals.values())
    lines.append(
        f"| **Total** | {col_totals['approve']} | {col_totals['decline']} | "
        f"{col_totals['refer']} | {grand_total} |"
    )
    return "\n".join(lines)


def _format_mistake_breakdown_md(rows: list[dict[str, Any]]) -> str:
    """Summarize counts and costs by mistake category."""
    categories = (
        ("exact_match", "Exact match (decision + payout within $1)"),
        ("wrong_payout", "Wrong payout on matched approval"),
        ("wrongful_decline", "Wrongful decline ($1,500 penalty each)"),
        ("wrongful_payment", "Wrongful payment (cost = amount paid)"),
        ("needless_referral", "Needless referral ($50 penalty each)"),
    )
    lines = [
        "| Category | Claims | Mistake Cost (USD) |",
        "| :--- | ---: | ---: |",
    ]
    for key, label in categories:
        matched = [r for r in rows if r["mistake_type"] == key]
        cost = sum(float(r["mistake_cost"]) for r in matched)
        lines.append(f"| {label} | {len(matched)} | ${cost:,.2f} |")
    return "\n".join(lines)


def _format_tier_breakdown_md(rows: list[dict[str, Any]]) -> str:
    """Summarize headline metrics per difficulty tier when multiple tiers exist."""
    tiers = sorted({str(r.get("tier", "")) for r in rows if r.get("tier")})
    if len(tiers) <= 1:
        return ""
    lines = [
        "\n## Breakdown by Difficulty Tier\n",
        "| Tier | Claims | Accuracy | Decision Acc | Kappa | Straight-Through | "
        "Mistake Cost | Payout MAE | Avg Latency |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for tier in tiers:
        tier_rows = [r for r in rows if r.get("tier") == tier]
        t_scores = compute_run_scores(tier_rows)
        lines.append(
            f"| **{tier}** | {len(tier_rows)} | {t_scores['accuracy']:.1%} | "
            f"{t_scores['decision_accuracy']:.1%} | {t_scores['kappa']:.3f} | "
            f"{t_scores['straight_through']:.1%} | "
            f"${t_scores['cost_of_mistakes']:,.2f} | "
            f"${t_scores['payout_mae_on_matched_approvals']:,.2f} | "
            f"{t_scores['avg_latency_seconds']:.2f}s |"
        )
    return "\n".join(lines)


def _format_error_details_md(rows: list[dict[str, Any]]) -> str:
    """Format detailed comparison entries for claims the agent did not get right."""
    misses = [r for r in rows if not r["right"]]
    if not misses:
        return "All claims matched the handler decision and payout within $1.00."
    blocks: list[str] = []
    for row in misses:
        heading = f"### {row['claim_id']} — {row['summary']} (`{row['mistake_type']}`)"
        handler_line = (
            f"- **Handler:** `{row['handler']}` (${row['handler_payout']:,.2f})"
        )
        blocks.append(
            "\n".join(
                [
                    heading,
                    handler_line,
                    f"- **Agent:** `{row['agent']}` (${row['agent_payout']:,.2f}) | "
                    f"Mistake cost: ${row['mistake_cost']:,.2f} | "
                    f"Payout tool used: {row['used_payout_tool']}",
                    f"- **Agent reason:** {row['agent_reason'] or 'None recorded'}",
                    f"- **Handler reason:** {row['handler_reason']}",
                ]
            )
        )
    return "\n\n".join(blocks)


def format_eval_report_md(
    meta: EvalReportMeta,
    rows: list[dict[str, Any]],
    scores: dict[str, float],
) -> str:
    """Build a Markdown evaluation report with confusion matrix and breakdown."""
    matrix = compute_confusion_matrix(rows)
    model_line = (
        f"- **Model:** `{meta.model_name}` (`reasoning_effort={meta.reasoning_effort}`)"
    )
    header_lines = [
        f"# UnderCover Evaluation Report: {meta.experiment_name}",
        "",
        "## Configuration",
        "",
        f"- **Run name:** `{meta.run_name}`",
        f"- **Langfuse session ID:** `{meta.session_id}`",
        f"- **Langfuse dataset:** `{meta.dataset_name}` ({len(rows)} claims)",
        model_line,
        f"- **Policy wording:** `{meta.policy_wording_file}`",
        f"- **Claims manual:** `{meta.claims_manual_file}`",
        "- **Payout calculation tool:** enabled (`POST /api/payout/calculate`)",
    ]
    if meta.dataset_run_url:
        header_lines.append(f"- **Langfuse run URL:** {meta.dataset_run_url}")

    kpi_lines = [
        "",
        "## Headline Metrics",
        "",
        "| Metric | Value | Notes |",
        "| :--- | ---: | :--- |",
        f"| Full Accuracy (decision + payout within $1) | "
        f"{scores['accuracy']:.1%} | "
        f"{sum(1 for r in rows if r['right'])}/{len(rows)} claims |",
        f"| Decision Accuracy (confusion diagonal) | "
        f"{scores['decision_accuracy']:.1%} | "
        f"{sum(1 for r in rows if r['decision_match'])}/{len(rows)} claims |",
        f"| Cohen's Kappa | {scores['kappa']:.3f} | "
        "Chance-adjusted agreement with handlers |",
        f"| Approval Precision | {scores['precision']:.1%} | "
        "Handler approved / Agent approved |",
        f"| Approval Recall | {scores['recall']:.1%} | "
        "Agent approved / Handler approved |",
        f"| Approval F1 | {scores['f1_approve']:.3f} | "
        "Harmonic mean of precision and recall |",
        f"| Straight-Through Rate | {scores['straight_through']:.1%} | "
        f"Handler benchmark: {scores['handler_straight_through']:.1%} |",
        f"| Total Cost of Mistakes | ${scores['cost_of_mistakes']:,.2f} | "
        f"Average ${scores['avg_mistake_cost']:,.2f} per claim |",
        f"| Matched Approval Payout MAE | "
        f"${scores['payout_mae_on_matched_approvals']:,.2f} | "
        f"Exact (<= $1): {scores['payout_exact_rate_on_matched_approvals']:.1%} |",
        f"| Payout Tool Usage (on approvals) | "
        f"{scores['payout_tool_usage_on_approvals']:.1%} | "
        "Share of agent approvals calling `calculate_payout` |",
    ]
    if "found_fact" in scores:
        fact_total = sum(1 for r in rows if r.get("found_fact") is not None)
        fact_hits = sum(1 for r in rows if r.get("found_fact") is True)
        kpi_lines.append(
            f"| Found Fact (RAG Recall) | {scores['found_fact']:.1%} | "
            f"{fact_hits}/{fact_total} claims needing external facts |"
        )
    kpi_lines.extend(
        [
            f"| Total LLM Cost | ${scores['llm_cost']:.4f} | "
            f"Total tokens: {int(scores['total_tokens']):,} |",
            f"| Average Latency per Claim | {scores['avg_latency_seconds']:.2f}s | "
            "End-to-end subagent wall-clock time |",
        ]
    )

    claim_lines = [
        "",
        "## Per-Claim Results",
        "",
        "| Claim | Type | Handler | Agent | Handler Payout | Agent Payout | "
        "Outcome | Mistake Cost | Payout Tool | LLM Cost |",
        "| :--- | :--- | :--- | :--- | ---: | ---: | :--- | ---: | :---: | ---: |",
    ]
    for row in rows:
        tool_flag = "yes" if row["used_payout_tool"] else "no"
        claim_lines.append(
            f"| {row['claim_id']} | {row['claim_type']} | {row['handler']} | "
            f"{row['agent']} | ${row['handler_payout']:,.2f} | "
            f"${row['agent_payout']:,.2f} | {row['mistake_type']} | "
            f"${row['mistake_cost']:,.2f} | {tool_flag} | ${row['llm_cost']:.4f} |"
        )

    sections = [
        "\n".join(header_lines),
        "\n".join(kpi_lines),
    ]
    tier_md = _format_tier_breakdown_md(rows)
    if tier_md:
        sections.append(tier_md)
    sections.extend(
        [
            "\n## Confusion Matrix\n\n" + format_confusion_matrix_md(matrix),
            "\n## Mistake Breakdown\n\n" + _format_mistake_breakdown_md(rows),
            "\n".join(claim_lines),
            "\n## Error Analysis\n\n" + _format_error_details_md(rows),
        ]
    )
    return "\n".join(sections) + "\n"
