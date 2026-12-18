"""Langfuse evaluation harness for the UnderCover agentic claim handler."""

import argparse
import asyncio
import json
import os
import sys
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType
from typing import Any

from dotenv import load_dotenv
from fastapi.testclient import TestClient
from langchain_core.language_models import BaseChatModel
from langfuse import Langfuse, get_client
from langgraph.checkpoint.memory import InMemorySaver

from agent import main as agent_main
from agent.config import get_agent_config
from agent.eval_metrics import (
    EvalReportMeta,
    build_score_rows,
    compute_confusion_matrix,
    compute_run_scores,
    format_confusion_matrix_md,
    format_eval_report_md,
    is_right,
    score_claim_item,
    score_experiment_run,
)
from agent.memory import close_memory_reader, get_memory_reader
from agent.tracing import flush_traces
from backend import db as backend_db
from backend.config import DEFAULT_DATA_DIR, get_backend_config
from backend.main import app as backend_app

load_dotenv(override=True)

DEFAULT_DATASET_NAME = "harder-claims"
DEFAULT_SPLIT = "harder"
DEFAULT_MAX_CONCURRENCY = 25


@dataclass(frozen=True)
class EvalRunOptions:
    """Configuration for executing an evaluation experiment in Langfuse."""

    experiment_name: str = "baseline-luna-low-payout-tool"
    description: str = (
        "UnderCover Claim Subagent (gpt-6-luna, reasoning=low) with "
        "deterministic payout calculation tool on harder claims"
    )
    dataset_name: str = DEFAULT_DATASET_NAME
    split: str = DEFAULT_SPLIT
    tiny: bool = False
    claim_ids: tuple[str, ...] = ()
    failed_from: Path | None = None
    max_concurrency: int = DEFAULT_MAX_CONCURRENCY
    skip_sync: bool = False
    report_path: Path | None = None
    json_path: Path | None = None


@dataclass(frozen=True)
class EvalRunResult:
    """Structured summary returned after completing a Langfuse evaluation run."""

    meta: EvalReportMeta
    rows: list[dict[str, Any]]
    scores: dict[str, float]
    report_markdown: str
    dataset_run_id: str | None = None


def _load_json_list(path: Path) -> list[dict[str, Any]]:
    """Read a JSON array of records from disk."""
    data: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
    return data


def _tag_tier(claims: list[dict[str, Any]], tier: str) -> list[dict[str, Any]]:
    """Return shallow copies of claims annotated with an evaluation tier."""
    return [{**claim, "_eval_tier": tier} for claim in claims]


def load_eval_split(
    split: str = DEFAULT_SPLIT,
    data_dir: Path = DEFAULT_DATA_DIR,
) -> tuple[
    list[dict[str, Any]],
    dict[str, dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
]:
    """Load claims, decisions, policies, and customers for an eval split."""
    if split == "held_out":
        claims = _tag_tier(
            _load_json_list(data_dir / "evals" / "held_out_claims.json"), "easy"
        )
        decisions_list = _load_json_list(data_dir / "evals" / "held_out_decisions.json")
        policies = _load_json_list(data_dir / "policies.json")
        customers = _load_json_list(data_dir / "customers.json")
    elif split == "combined":
        easy_c, easy_d, easy_p, easy_cu = load_eval_split("held_out", data_dir)
        hard_c, hard_d, hard_p, hard_cu = load_eval_split("harder", data_dir)
        return (
            easy_c + hard_c,
            {**easy_d, **hard_d},
            easy_p + hard_p,
            easy_cu + hard_cu,
        )
    elif split == "all":
        easy_c, easy_d, easy_p, easy_cu = load_eval_split("held_out", data_dir)
        hard_c, hard_d, hard_p, hard_cu = load_eval_split("harder", data_dir)
        eh_c, eh_d, eh_p, eh_cu = load_eval_split("even_harder", data_dir)
        return (
            easy_c + hard_c + eh_c,
            {**easy_d, **hard_d, **eh_d},
            easy_p + hard_p + eh_p,
            easy_cu + hard_cu + eh_cu,
        )
    else:
        split_dir = data_dir / "evals" / split
        tier = "hard" if split == "harder" else split
        claims = _tag_tier(_load_json_list(split_dir / "claims.json"), tier)
        decisions_list = _load_json_list(split_dir / "decisions.json")
        policies = _load_json_list(split_dir / "policies.json")
        customers = _load_json_list(split_dir / "customers.json")

    decisions = {str(d["claim_id"]): d for d in decisions_list}
    return claims, decisions, policies, customers


def sync_langfuse_dataset(
    client: Langfuse,
    dataset_name: str,
    claims: list[dict[str, Any]],
    decisions: dict[str, dict[str, Any]],
) -> int:
    """Create or update the Langfuse dataset items without duplicating existing IDs."""
    client.create_dataset(
        name=dataset_name,
        description=f"UnderCover claims evaluation dataset ({len(claims)} claims)",
        metadata={"dataset": dataset_name, "claim_count": len(claims)},
    )
    existing_ids: dict[str, str] = {}
    try:
        existing_ds = client.get_dataset(dataset_name)
        for existing_item in existing_ds.items:
            existing_ids[_item_claim_id(existing_item)] = str(existing_item.id)
    except Exception:
        existing_ids = {}

    for raw_claim in claims:
        tier = str(raw_claim.get("_eval_tier", "hard"))
        claim = {k: v for k, v in raw_claim.items() if k != "_eval_tier"}
        claim_id = str(claim["claim_id"])
        label = decisions[claim_id]
        default_id = (
            claim_id
            if dataset_name == DEFAULT_DATASET_NAME
            else f"{dataset_name}:{claim_id}"
        )
        item_id = existing_ids.get(claim_id, default_id)
        client.create_dataset_item(
            dataset_name=dataset_name,
            id=item_id,
            input=claim,
            expected_output={
                "decision": label["decision"],
                "payout": float(label["payout"]),
                "reason": label["reason"],
                "reference": label.get("reference", ""),
                "calculation": label.get("calculation", []),
                "needs": label.get("needs", []),
            },
            metadata={
                "tiny": bool(label.get("tiny", False)),
                "tier": tier,
                "claim_type": claim.get("claim_type", ""),
                "policy_id": claim.get("policy_id", ""),
                "item_count": len(claim.get("items", [])),
                "amount_claimed": float(claim.get("amount_claimed", 0.0)),
                "difficulty": label.get("difficulty", tier),
            },
        )
    return len(claims)


class IsolatedEvalBackend:
    """Context manager running the real backend API on an isolated eval SQLite DB."""

    def __init__(self, split: str = DEFAULT_SPLIT) -> None:
        """Store the split name and placeholders for restored state."""
        self._split = split
        self._temp_dir: tempfile.TemporaryDirectory[str] | None = None
        self._saved_env: dict[str, str | None] = {}
        self._saved_backend_factory: Any = None
        self._db_url: str | None = None

    def __enter__(self) -> "IsolatedEvalBackend":
        """Provision a fresh eval SQLite database and patch agent.main.backend."""
        self._temp_dir = tempfile.TemporaryDirectory(prefix="undercover_eval_")
        tmp_root = Path(self._temp_dir.name)
        db_path = tmp_root / f"eval_{self._split}.db"

        raw_claims, _decisions, policies, customers = load_eval_split(self._split)
        clean_claims = [
            {k: v for k, v in c.items() if k != "_eval_tier"} for c in raw_claims
        ]
        claims_file = tmp_root / "claims.json"
        policies_file = tmp_root / "policies.json"
        customers_file = tmp_root / "customers.json"
        claims_file.write_text(json.dumps(clean_claims), encoding="utf-8")
        policies_file.write_text(json.dumps(policies), encoding="utf-8")
        customers_file.write_text(json.dumps(customers), encoding="utf-8")

        overrides = {
            "UNDERCOVER_DB_PATH": str(db_path),
            "UNDERCOVER_CLAIMS_FILE": str(claims_file),
            "UNDERCOVER_POLICIES_FILE": str(policies_file),
            "UNDERCOVER_CUSTOMERS_FILE": str(customers_file),
            "UNDERCOVER_INCLUDE_EXTRA_TIERS": "0",
        }
        if not os.environ.get("UNDERCOVER_API_KEY", "").strip():
            overrides["UNDERCOVER_API_KEY"] = "eval-isolated-api-key-0123456789abcdef"
        for key, value in overrides.items():
            self._saved_env[key] = os.environ.get(key)
            os.environ[key] = value

        self._db_url = f"sqlite:///{db_path.resolve()}"
        backend_db.init_db()
        self._saved_backend_factory = agent_main.backend
        agent_main.backend = lambda: TestClient(backend_app)
        return self

    def __exit__(
        self,
        _exc_type: type[BaseException] | None,
        _exc_val: BaseException | None,
        _exc_tb: TracebackType | None,
    ) -> None:
        """Restore environment variables, backend factory, and clean up temp DB."""
        if self._saved_backend_factory is not None:
            agent_main.backend = self._saved_backend_factory
        for key, prev in self._saved_env.items():
            if prev is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev
        if self._db_url is not None:
            engine = backend_db._ENGINES.pop(self._db_url, None)
            if engine is not None:
                engine.dispose()
        if self._temp_dir is not None:
            self._temp_dir.cleanup()


def _evaluate_one_claim(
    item: Any,
    session_id: str,
    options: EvalRunOptions,
    llm: BaseChatModel | None = None,
) -> dict[str, Any]:
    """Run the real claim subagent on one dataset item and collect telemetry."""
    claim_input: dict[str, Any] = (
        item.get("input", {}) if isinstance(item, dict) else item.input
    )
    expected: dict[str, Any] = (
        item.get("expected_output", {})
        if isinstance(item, dict)
        else getattr(item, "expected_output", None) or {}
    )
    claim_id = str(claim_input["claim_id"])
    customer_id = str(claim_input.get("customer_id") or "") or None
    thread_id = f"{session_id}-{claim_id}"
    trace_opts = agent_main.ClaimTraceOptions(
        session_id=session_id,
        user_id=customer_id,
        tags=["eval", options.dataset_name, options.experiment_name],
        extra_metadata={
            "dataset": options.dataset_name,
            "experiment": options.experiment_name,
            "split": options.split,
        },
        is_nested=True,
    )

    try:
        metrics = agent_main.run_claim_with_metrics(
            claim_id,
            thread_id,
            llm=llm,
            trace_options=trace_opts,
            checkpointer=InMemorySaver(),
        )
        claim = metrics.claim or {}
        decision = str(claim.get("decision") or "refer")
        payout = float(claim.get("payout") or 0.0)
        reason = str(claim.get("reason") or "Nothing recorded")
        output: dict[str, Any] = {
            "claim_id": claim_id,
            "decision": decision,
            "payout": payout,
            "status": str(claim.get("status") or "left_for_handler"),
            "policy_section": str(claim.get("policy_section") or ""),
            "reason": reason,
            "sections_read": list(claim.get("sections_read") or []),
            "used_payout_tool": "calculate_payout" in metrics.tool_names,
            "used_memory_search": "qdrant-find" in metrics.tool_names,
            "retrieved": metrics.retrieved_memory,
            "tool_calls": metrics.tool_names,
            "llm_cost": float(metrics.usage.get("llm_cost") or 0.0),
            "input_tokens": int(metrics.usage.get("input_tokens") or 0),
            "output_tokens": int(metrics.usage.get("output_tokens") or 0),
            "total_tokens": int(metrics.usage.get("total_tokens") or 0),
            "model_calls": int(metrics.usage.get("model_calls") or 0),
            "latency_seconds": metrics.latency_seconds,
            "reply": metrics.reply,
        }
    except Exception as exc:
        output = {
            "claim_id": claim_id,
            "decision": "refer",
            "payout": 0.0,
            "status": "error",
            "policy_section": "",
            "reason": f"Agent error: {exc}",
            "sections_read": [],
            "used_payout_tool": False,
            "used_memory_search": False,
            "retrieved": "",
            "tool_calls": [],
            "llm_cost": 0.0,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "model_calls": 0,
            "latency_seconds": 0.0,
            "reply": "",
        }

    status_tag = "OK" if is_right(output, expected) else "MISS"
    print(
        f"[{claim_id}] agent={output['decision']} ${output['payout']:,.2f} | "
        f"handler={expected.get('decision')} "
        f"${float(expected.get('payout') or 0.0):,.2f} | "
        f"tool={output['used_payout_tool']} | {output['latency_seconds']:.1f}s "
        f"[{status_tag}]",
        flush=True,
    )
    return output


def load_failed_claim_ids(json_path: Path) -> tuple[str, ...]:
    """Extract failed claim IDs (`not row['right']`) from a prior eval JSON report."""
    data = json.loads(json_path.read_text(encoding="utf-8"))
    rows = data.get("rows", []) if isinstance(data, dict) else []
    return tuple(
        str(row["claim_id"])
        for row in rows
        if isinstance(row, dict) and not row.get("right", False) and row.get("claim_id")
    )


def _item_claim_id(item: Any) -> str:
    """Return the claim ID for a Langfuse DatasetItem or dict item."""
    item_input = (
        item.get("input", {})
        if isinstance(item, dict)
        else getattr(item, "input", None) or {}
    )
    if isinstance(item_input, dict) and item_input.get("claim_id"):
        return str(item_input["claim_id"])
    return str(item.get("id") if isinstance(item, dict) else getattr(item, "id", ""))


def _resolve_dataset_items(
    client: Langfuse,
    options: EvalRunOptions,
) -> list[Any]:
    """Fetch Langfuse dataset items and apply optional tiny/claim-ID filters."""
    if not options.skip_sync:
        claims, decisions, _policies, _customers = load_eval_split(options.split)
        sync_langfuse_dataset(client, options.dataset_name, claims, decisions)
    dataset = client.get_dataset(options.dataset_name)
    items = list(dataset.items)

    target_ids: set[str] = set(options.claim_ids)
    if options.failed_from is not None:
        target_ids.update(load_failed_claim_ids(options.failed_from))
    if target_ids:
        return [item for item in items if _item_claim_id(item) in target_ids]
    if options.tiny:
        return [
            item
            for item in items
            if isinstance(item.metadata, dict) and item.metadata.get("tiny")
        ]
    return items


def run_evaluation(
    options: EvalRunOptions,
    client: Langfuse | None = None,
    llm: BaseChatModel | None = None,
) -> EvalRunResult:
    """Execute the Langfuse evaluation experiment against the real agent harness."""
    lf_client = client or get_client()
    if client is None and not lf_client.auth_check():
        raise RuntimeError(
            "Langfuse authentication failed. Verify LANGFUSE_PUBLIC_KEY, "
            "LANGFUSE_SECRET_KEY, and LANGFUSE_BASE_URL in .env."
        )

    items = _resolve_dataset_items(lf_client, options)
    timestamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    run_name = f"{options.experiment_name}-{timestamp}"
    session_id = f"eval-{run_name}"

    a_cfg = get_agent_config()
    b_cfg = get_backend_config()
    reasoning_label = a_cfg.claim_reasoning_effort or "none"
    exp_metadata = {
        "session_id": session_id,
        "dataset": options.dataset_name,
        "split": options.split,
        "model": a_cfg.claim_model_name,
        "reasoning_effort": reasoning_label,
        "policy_wording_file": b_cfg.policy_wording_file,
        "claims_manual_file": b_cfg.claims_manual_file,
        "payout_tool": "enabled",
        "claim_count": str(len(items)),
    }

    async def task(*, item: Any, **_kwargs: Any) -> dict[str, Any]:
        return await asyncio.to_thread(
            _evaluate_one_claim, item, session_id, options, llm
        )

    if a_cfg.memory_enabled and llm is None:
        get_memory_reader()

    try:
        with IsolatedEvalBackend(split=options.split):
            experiment = lf_client.run_experiment(
                name=options.experiment_name,
                run_name=run_name,
                description=options.description,
                data=items,
                task=task,
                evaluators=[score_claim_item],
                run_evaluators=[score_experiment_run],
                max_concurrency=options.max_concurrency,
                metadata=exp_metadata,
            )
    finally:
        if a_cfg.memory_enabled and llm is None:
            close_memory_reader()

    lf_client.flush()
    flush_traces()

    rows = build_score_rows(list(experiment.item_results))
    scores = compute_run_scores(rows)
    meta = EvalReportMeta(
        experiment_name=options.experiment_name,
        run_name=experiment.run_name,
        session_id=session_id,
        dataset_name=options.dataset_name,
        model_name=a_cfg.claim_model_name,
        reasoning_effort=reasoning_label,
        policy_wording_file=b_cfg.policy_wording_file,
        claims_manual_file=b_cfg.claims_manual_file,
        dataset_run_url=experiment.dataset_run_url,
    )
    report_md = format_eval_report_md(meta, rows, scores)

    if options.report_path is not None:
        options.report_path.parent.mkdir(parents=True, exist_ok=True)
        options.report_path.write_text(report_md, encoding="utf-8")
    if options.json_path is not None:
        options.json_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "meta": {
                "experiment_name": meta.experiment_name,
                "run_name": meta.run_name,
                "session_id": meta.session_id,
                "dataset_name": meta.dataset_name,
                "model_name": meta.model_name,
                "reasoning_effort": meta.reasoning_effort,
                "policy_wording_file": meta.policy_wording_file,
                "claims_manual_file": meta.claims_manual_file,
                "dataset_run_url": meta.dataset_run_url,
                "dataset_run_id": experiment.dataset_run_id,
            },
            "scores": scores,
            "confusion_matrix": compute_confusion_matrix(rows),
            "rows": rows,
        }
        options.json_path.write_text(
            json.dumps(payload, indent=2),
            encoding="utf-8",
        )

    return EvalRunResult(
        meta=meta,
        rows=rows,
        scores=scores,
        report_markdown=report_md,
        dataset_run_id=experiment.dataset_run_id,
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for the Langfuse evaluation runner."""
    parser = argparse.ArgumentParser(
        description="Run Langfuse evaluation on UnderCover claims."
    )
    parser.add_argument(
        "--name",
        type=str,
        default="baseline-luna-low-payout-tool",
        help="Experiment name in Langfuse.",
    )
    parser.add_argument(
        "--description",
        type=str,
        default=(
            "UnderCover Claim Subagent (gpt-6-luna, reasoning=low) with "
            "deterministic payout calculation tool on harder claims"
        ),
        help="Experiment description stored in Langfuse.",
    )
    parser.add_argument(
        "--dataset",
        type=str,
        default=DEFAULT_DATASET_NAME,
        help="Langfuse dataset name.",
    )
    parser.add_argument(
        "--split",
        type=str,
        default=DEFAULT_SPLIT,
        help="Eval split folder under data/evals/.",
    )
    parser.add_argument(
        "--tiny",
        action="store_true",
        help="Run only the 5 tiny subset claims.",
    )
    parser.add_argument(
        "--claims",
        type=str,
        default="",
        help="Comma-separated claim IDs to evaluate (e.g., CLM-1207,CLM-1209).",
    )
    parser.add_argument(
        "--failed-from",
        type=Path,
        default=None,
        help="Re-run only claims marked not right in a prior evaluation JSON file.",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=DEFAULT_MAX_CONCURRENCY,
        help="Maximum concurrent claims in Langfuse run_experiment (default: 25).",
    )
    parser.add_argument(
        "--skip-sync",
        action="store_true",
        help="Skip uploading/updating dataset items in Langfuse.",
    )
    parser.add_argument(
        "--report-path",
        type=Path,
        default=None,
        help="Optional Markdown file path to save the evaluation report.",
    )
    parser.add_argument(
        "--json-path",
        type=Path,
        default=None,
        help="Optional JSON file path to save structured evaluation outputs.",
    )
    return parser.parse_args(argv)


def main_cli(argv: list[str] | None = None) -> int:
    """Run the evaluation from the CLI and print headline results."""
    args = parse_args(argv)
    claim_ids = tuple(cid.strip() for cid in str(args.claims).split(",") if cid.strip())
    options = EvalRunOptions(
        experiment_name=args.name,
        description=args.description,
        dataset_name=args.dataset,
        split=args.split,
        tiny=args.tiny,
        claim_ids=claim_ids,
        failed_from=args.failed_from,
        max_concurrency=max(1, args.concurrency),
        skip_sync=args.skip_sync,
        report_path=args.report_path,
        json_path=args.json_path,
    )
    result = run_evaluation(options)
    matrix = compute_confusion_matrix(result.rows)
    print("\n" + "=" * 60)
    print(f"Experiment: {result.meta.run_name}")
    print(f"Session ID: {result.meta.session_id}")
    if result.meta.dataset_run_url:
        print(f"Langfuse URL: {result.meta.dataset_run_url}")
    print("-" * 60)
    for key, val in result.scores.items():
        print(f"  {key}: {val}")
    print("\nConfusion Matrix:")
    print(format_confusion_matrix_md(matrix))
    print("=" * 60)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main_cli())
