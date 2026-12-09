"""Unit tests for Langfuse tracing, evaluation metrics, and the eval runner."""

import asyncio
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from agent import eval_metrics, evals, tracing


class StubEvalModel(GenericFakeChatModel):
    """Scripted model stub for deterministic evaluation runner tests."""

    def bind_tools(self, tools: Any, **kwargs: Any) -> "StubEvalModel":
        """Return self when tools are bound."""
        return self


def test_tracing_config_and_usage_extraction(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify tracing enablement resolution and LLM usage/cost extraction."""
    monkeypatch.delenv("LANGFUSE_TRACING_ENABLED", raising=False)
    assert tracing.is_tracing_enabled() is False
    assert tracing.get_langfuse_client() is None
    assert tracing.build_langfuse_callback() is None

    # No-op span works cleanly when disabled
    with tracing.traced_span(tracing.TraceSpec(name="noop")) as obs:
        obs.update(output={"ok": True})
    tracing.flush_traces()

    ai_msg_1 = AIMessage(
        content="step 1",
        response_metadata={
            "token_usage": {
                "prompt_tokens": 100,
                "completion_tokens": 25,
                "total_tokens": 125,
                "cost": 0.0012,
            }
        },
    )
    ai_msg_2 = AIMessage(
        content="step 2",
        usage_metadata={
            "input_tokens": 200,
            "output_tokens": 50,
            "total_tokens": 250,
        },
        response_metadata={"token_usage": {"cost": 0.0023}},
    )
    usage = tracing.extract_llm_usage([ai_msg_1, ai_msg_2])
    assert usage == {
        "llm_cost": 0.0035,
        "input_tokens": 300,
        "output_tokens": 75,
        "reasoning_tokens": 0,
        "cached_tokens": 0,
        "total_tokens": 375,
        "model_calls": 2,
    }


def test_openrouter_byok_cost_extraction() -> None:
    """Verify OpenRouter BYOK upstream_inference_cost and fee handling."""
    # 1. Free-allowance BYOK: cost=0, actual cost in upstream_inference_cost
    byok_free = AIMessage(
        content="ok",
        response_metadata={
            "token_usage": {
                "prompt_tokens": 1000,
                "completion_tokens": 200,
                "total_tokens": 1200,
                "cost": 0,
                "is_byok": True,
                "cost_details": {
                    "upstream_inference_cost": 0.0042,
                    "upstream_inference_prompt_cost": 0.0012,
                    "upstream_inference_completions_cost": 0.003,
                },
            }
        },
    )
    assert tracing.extract_message_usage(byok_free)["cost_usd"] == pytest.approx(0.0042)

    # 2. BYOK above free tier: OpenRouter 5% fee + upstream provider charge
    byok_overage = AIMessage(
        content="ok",
        response_metadata={
            "token_usage": {
                "cost": 0.0002,
                "is_byok": True,
                "cost_details": {"upstream_inference_cost": 0.004},
            }
        },
    )
    assert tracing.extract_message_usage(byok_overage)["cost_usd"] == pytest.approx(
        0.0042
    )

    # 3. BYOK fallback summing prompt + completions when upstream_inference_cost absent
    byok_parts = AIMessage(
        content="ok",
        response_metadata={
            "token_usage": {
                "cost": 0,
                "is_byok": True,
                "cost_details": {
                    "upstream_inference_cost": None,
                    "upstream_inference_prompt_cost": 0.0011,
                    "upstream_inference_completions_cost": 0.0029,
                },
            }
        },
    )
    assert tracing.extract_message_usage(byok_parts)["cost_usd"] == pytest.approx(0.004)

    # 4. Non-BYOK must NOT double-count cost + upstream_inference_cost
    non_byok = AIMessage(
        content="ok",
        response_metadata={
            "token_usage": {
                "cost": 0.0015,
                "is_byok": False,
                "cost_details": {"upstream_inference_cost": 0.0015},
            }
        },
    )
    assert tracing.extract_message_usage(non_byok)["cost_usd"] == pytest.approx(0.0015)

    # 5. Edge case: cost=0 without is_byok flag still falls back to upstream cost
    implicit_byok = AIMessage(
        content="ok",
        response_metadata={
            "token_usage": {
                "cost": 0,
                "cost_details": {"upstream_inference_cost": 0.0008},
            }
        },
    )
    assert tracing.extract_message_usage(implicit_byok)["cost_usd"] == pytest.approx(
        0.0008
    )

    total = tracing.extract_llm_usage([byok_free, byok_overage, byok_parts])
    assert total["llm_cost"] == pytest.approx(0.0124)


def test_tracing_span_and_callback_when_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify traced_span propagates session/user/tags and deduplicates callbacks."""
    recorded: dict[str, Any] = {"updates": [], "flushed": False}

    class FakeObservation:
        def update(self, **kwargs: Any) -> None:
            recorded["updates"].append(kwargs)

    class FakeLangfuse:
        @contextmanager
        def start_as_current_observation(self, **kwargs: Any) -> Any:
            recorded["observation_kwargs"] = kwargs
            yield FakeObservation()

        def flush(self) -> None:
            recorded["flushed"] = True

    @contextmanager
    def fake_propagate(**kwargs: Any) -> Any:
        recorded["propagated"] = kwargs
        yield None

    class FakeCallbackHandler:
        pass

    monkeypatch.setenv("LANGFUSE_TRACING_ENABLED", "true")
    monkeypatch.setenv("LANGFUSE_TRACING_ENVIRONMENT", "staging")
    monkeypatch.setattr(tracing, "get_client", FakeLangfuse)
    monkeypatch.setattr(tracing, "propagate_attributes", fake_propagate)
    monkeypatch.setattr(tracing, "CallbackHandler", FakeCallbackHandler)

    spec = tracing.TraceSpec(
        name="claim-subagent: CLM-1001",
        as_type="agent",
        session_id="sess-123",
        user_id="CUS-3001",
        tags=["undercover", "claim-subagent"],
        metadata={"claim_id": "CLM-1001", "ignored": None},
        trace_name="claim-handling: CLM-1001",
        input_data={"claim_id": "CLM-1001"},
    )
    with tracing.traced_span(spec) as obs:
        obs.update(output={"decision": "approve"})
    tracing.flush_traces()

    assert recorded["observation_kwargs"]["name"] == "claim-subagent: CLM-1001"
    assert recorded["propagated"]["session_id"] == "sess-123"
    assert recorded["propagated"]["user_id"] == "CUS-3001"
    assert recorded["propagated"]["environment"] == "staging"
    assert recorded["propagated"]["metadata"] == {"claim_id": "CLM-1001"}
    assert recorded["updates"] == [{"output": {"decision": "approve"}}]
    assert recorded["flushed"] is True

    cfg1: dict[str, Any] = {}
    tracing.attach_langfuse_callback(cfg1)  # type: ignore[arg-type]
    assert len(cfg1["callbacks"]) == 1

    # Passing parent_config with an existing CallbackHandler does not duplicate it
    cfg2: dict[str, Any] = {}
    tracing.attach_langfuse_callback(cfg2, parent_config=cfg1)  # type: ignore[arg-type]
    assert len(cfg2["callbacks"]) == 1


def test_eval_metrics_confusion_kappa_and_report() -> None:
    """Verify confusion matrix, kappa, mistake costs, and Markdown report."""
    assert eval_metrics.is_right(
        {"decision": "approve", "payout": 100.5},
        {"decision": "approve", "payout": 100.0},
    )
    assert not eval_metrics.is_right(
        {"decision": "approve", "payout": 105.0},
        {"decision": "approve", "payout": 100.0},
    )
    assert (
        eval_metrics.mistake_cost(
            {"decision": "decline", "payout": 0.0},
            {"decision": "approve", "payout": 500.0},
        )
        == 1500.0
    )
    assert (
        eval_metrics.mistake_cost(
            {"decision": "approve", "payout": 420.0},
            {"decision": "decline", "payout": 0.0},
        )
        == 420.0
    )
    assert (
        eval_metrics.mistake_cost(
            {"decision": "refer", "payout": 0.0},
            {"decision": "approve", "payout": 500.0},
        )
        == 50.0
    )
    assert (
        eval_metrics.mistake_category(
            {"decision": "approve", "payout": 120.0},
            {"decision": "approve", "payout": 100.0},
        )
        == "wrong_payout"
    )

    @dataclass
    class FakeItem:
        id: str
        input: dict[str, Any]
        expected_output: dict[str, Any]
        metadata: dict[str, Any]

    @dataclass
    class FakeItemResult:
        item: FakeItem
        output: dict[str, Any]
        trace_id: str

    item_results = [
        FakeItemResult(
            item=FakeItem(
                id="CLM-1201",
                input={
                    "claim_id": "CLM-1201",
                    "claim_type": "baggage",
                    "summary": "S1",
                },
                expected_output={
                    "decision": "approve",
                    "payout": 500.0,
                    "reason": "OK",
                },
                metadata={"tiny": True},
            ),
            output={
                "decision": "approve",
                "payout": 500.0,
                "used_payout_tool": True,
                "llm_cost": 0.002,
                "total_tokens": 1000,
                "latency_seconds": 3.0,
                "reason": "Approved.",
            },
            trace_id="t1",
        ),
        FakeItemResult(
            item=FakeItem(
                id="CLM-1210",
                input={
                    "claim_id": "CLM-1210",
                    "claim_type": "trip_cancellation",
                    "summary": "S2",
                },
                expected_output={"decision": "decline", "payout": 0.0, "reason": "No"},
                metadata={"tiny": True},
            ),
            output={
                "decision": "refer",
                "payout": 0.0,
                "used_payout_tool": False,
                "llm_cost": 0.001,
                "total_tokens": 500,
                "latency_seconds": 2.0,
                "reason": "Referred.",
            },
            trace_id="t2",
        ),
    ]

    rows = eval_metrics.build_score_rows(item_results)
    scores = eval_metrics.compute_run_scores(rows)
    assert scores["accuracy"] == 0.5
    assert scores["decision_accuracy"] == 0.5
    assert scores["cost_of_mistakes"] == 50.0
    assert scores["straight_through"] == 0.5
    assert scores["payout_tool_usage_on_approvals"] == 1.0

    # Approve-everything kappa equals 0.0
    approve_all = [
        {"handler": "approve", "agent": "approve"},
        {"handler": "decline", "agent": "approve"},
        {"handler": "refer", "agent": "approve"},
    ]
    assert eval_metrics.cohens_kappa(approve_all) == 0.0
    assert eval_metrics.cohens_kappa([]) == 0.0

    item_evals = eval_metrics.score_claim_item(
        output=item_results[0].output,
        expected_output=item_results[0].item.expected_output,
    )
    assert {e.name: e.value for e in item_evals}["right"] == 1
    run_evals = eval_metrics.score_experiment_run(item_results=item_results)
    assert any(e.name == "kappa" for e in run_evals)

    meta = eval_metrics.EvalReportMeta(
        experiment_name="baseline",
        run_name="baseline-1",
        session_id="eval-baseline-1",
        dataset_name="undercover-harder-claims",
        model_name="openai/gpt-6-luna",
        reasoning_effort="low",
        policy_wording_file="policy_wording_short_optimized.md",
        claims_manual_file="claims_manual.md",
        dataset_run_url="https://cloud.langfuse.com/run/1",
    )
    report = eval_metrics.format_eval_report_md(meta, rows, scores)
    assert "## Confusion Matrix" in report
    assert "Cohen's Kappa" in report
    assert "CLM-1210" in report


@dataclass
class _FakeDatasetItem:
    id: str
    input: dict[str, Any]
    expected_output: dict[str, Any]
    metadata: dict[str, Any]


@dataclass
class _FakeDataset:
    items: list[_FakeDatasetItem]


@dataclass
class _FakeItemResult:
    item: _FakeDatasetItem
    output: Any
    evaluations: list[Any]
    trace_id: str | None = "trace-1"


@dataclass
class _FakeExperimentResult:
    name: str
    run_name: str
    item_results: list[_FakeItemResult]
    run_evaluations: list[Any]
    dataset_run_id: str = "run-id-1"
    dataset_run_url: str = "https://cloud.langfuse.com/datasets/1/runs/1"


class _FakeLangfuseClient:
    """In-memory stub of the Langfuse client for evaluation pipeline tests."""

    def __init__(self) -> None:
        self.items: list[_FakeDatasetItem] = []
        self.flushed = False

    def auth_check(self) -> bool:
        return True

    def create_dataset(self, **_kwargs: Any) -> None:
        return None

    def create_dataset_item(
        self,
        *,
        id: str,
        input: dict[str, Any],
        expected_output: dict[str, Any],
        metadata: dict[str, Any],
        **_kwargs: Any,
    ) -> None:
        self.items.append(
            _FakeDatasetItem(
                id=id,
                input=input,
                expected_output=expected_output,
                metadata=metadata,
            )
        )

    def get_dataset(self, _name: str) -> _FakeDataset:
        return _FakeDataset(items=self.items[:1])

    def run_experiment(self, **kwargs: Any) -> _FakeExperimentResult:
        item_results: list[_FakeItemResult] = []
        for item in kwargs["data"]:
            raw_out = kwargs["task"](item=item)
            out = asyncio.run(raw_out) if asyncio.iscoroutine(raw_out) else raw_out
            evals_out: list[Any] = []
            for ev in kwargs["evaluators"]:
                evals_out.extend(
                    ev(
                        input=item.input,
                        output=out,
                        expected_output=item.expected_output,
                    )
                )
            item_results.append(
                _FakeItemResult(item=item, output=out, evaluations=evals_out)
            )
        run_evals_out: list[Any] = []
        for rev in kwargs["run_evaluators"]:
            run_evals_out.extend(rev(item_results=item_results))
        return _FakeExperimentResult(
            name=kwargs["name"],
            run_name=kwargs["run_name"],
            item_results=item_results,
            run_evaluations=run_evals_out,
        )

    def flush(self) -> None:
        self.flushed = True


def test_run_evaluation_with_fake_langfuse_and_isolated_backend(
    tmp_path: Path,
) -> None:
    """Verify full evaluation pipeline runs isolated against harder claims."""
    replies = [
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "calculate_payout",
                    "args": {
                        "policy_id": "POL-2201",
                        "benefit": "baggage",
                        "lines": [
                            {
                                "description": "Suitcase",
                                "amount": 250.0,
                                "quantity": 1,
                                "kind": "item",
                            }
                        ],
                        "paid_by_others": 0.0,
                    },
                    "id": "c-1",
                }
            ],
        ),
        AIMessage(content="Calculated payout $553.28 for CLM-1201."),
        AIMessage(
            content=(
                '{"decision": "approve", "payout": 553.28, '
                '"policy_section": "Section 5: Baggage", '
                '"rationale": "Covered baggage loss."}'
            )
        ),
    ]

    report_path = tmp_path / "report.md"
    json_path = tmp_path / "results.json"
    fake_client = _FakeLangfuseClient()
    options = evals.EvalRunOptions(
        experiment_name="unit-test-eval",
        report_path=report_path,
        json_path=json_path,
    )
    result = evals.run_evaluation(
        options,
        client=fake_client,  # type: ignore[arg-type]
        llm=StubEvalModel(messages=iter(replies)),
    )

    assert fake_client.flushed is True
    assert len(result.rows) == 1
    assert result.rows[0]["claim_id"] == "CLM-1201"
    assert result.rows[0]["used_payout_tool"] is True
    assert result.scores["accuracy"] == 1.0
    assert report_path.exists()
    assert json_path.exists()
    assert "CLM-1201" in report_path.read_text(encoding="utf-8")


def test_eval_claim_id_and_failed_from_filters(tmp_path: Path) -> None:
    """Verify --claims and --failed-from select only the targeted claims."""
    prior_json = tmp_path / "prior_eval.json"
    prior_json.write_text(
        '{"rows": ['
        '{"claim_id": "CLM-1201", "right": true},'
        '{"claim_id": "CLM-1207", "right": false},'
        '{"claim_id": "CLM-1209", "right": false}'
        "]}",
        encoding="utf-8",
    )
    assert evals.load_failed_claim_ids(prior_json) == ("CLM-1207", "CLM-1209")

    items = [
        _FakeDatasetItem(
            id=cid,
            input={"claim_id": cid},
            expected_output={"decision": "approve", "payout": 100.0},
            metadata={"tiny": False},
        )
        for cid in ("CLM-1201", "CLM-1207", "CLM-1209", "CLM-1215")
    ]

    class StubClient:
        def get_dataset(self, _name: str) -> _FakeDataset:
            return _FakeDataset(items=items)

    by_failed = evals._resolve_dataset_items(
        StubClient(),  # type: ignore[arg-type]
        evals.EvalRunOptions(skip_sync=True, failed_from=prior_json),
    )
    assert [i.id for i in by_failed] == ["CLM-1207", "CLM-1209"]

    by_ids = evals._resolve_dataset_items(
        StubClient(),  # type: ignore[arg-type]
        evals.EvalRunOptions(skip_sync=True, claim_ids=("CLM-1215",)),
    )
    assert [i.id for i in by_ids] == ["CLM-1215"]

    parsed = evals.parse_args(
        ["--claims", "CLM-1207, CLM-1209", "--failed-from", str(prior_json)]
    )
    assert parsed.claims == "CLM-1207, CLM-1209"
    assert parsed.failed_from == prior_json


def test_combined_50_claim_split_and_tier_breakdown() -> None:
    """Verify combined split loads 25 easy + 25 hard claims with zero collisions."""
    claims, decisions, policies, customers = evals.load_eval_split("combined")
    assert len(claims) == 50
    assert len(decisions) == 50
    assert len(policies) == 75
    assert len(customers) == 74
    tiers = [c["_eval_tier"] for c in claims]
    assert tiers.count("easy") == 25
    assert tiers.count("hard") == 25

    tier_rows = [
        {
            "claim_id": "CLM-1101",
            "tier": "easy",
            "claim_type": "baggage",
            "summary": "E",
            "handler": "approve",
            "agent": "approve",
            "handler_payout": 100.0,
            "agent_payout": 100.0,
            "payout_diff": 0.0,
            "decision_match": True,
            "right": True,
            "mistake_type": "exact_match",
            "mistake_cost": 0.0,
            "straight_through": True,
            "used_payout_tool": True,
            "llm_cost": 0.0,
            "total_tokens": 1000,
            "latency_seconds": 5.0,
            "sections_read": [],
            "agent_reason": "OK",
            "handler_reason": "OK",
        },
        {
            "claim_id": "CLM-1201",
            "tier": "hard",
            "claim_type": "baggage",
            "summary": "H",
            "handler": "decline",
            "agent": "decline",
            "handler_payout": 0.0,
            "agent_payout": 0.0,
            "payout_diff": 0.0,
            "decision_match": True,
            "right": True,
            "mistake_type": "exact_match",
            "mistake_cost": 0.0,
            "straight_through": True,
            "used_payout_tool": False,
            "llm_cost": 0.0,
            "total_tokens": 1200,
            "latency_seconds": 8.0,
            "sections_read": [],
            "agent_reason": "OK",
            "handler_reason": "OK",
        },
    ]
    md = eval_metrics._format_tier_breakdown_md(tier_rows)
    assert "## Breakdown by Difficulty Tier" in md
    assert "| **easy** |" in md
    assert "| **hard** |" in md
