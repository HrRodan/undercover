"""Tests for the LangGraph swarm dispatcher, per-claim checkpointer, and retries."""

import json
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.exceptions import ModelRateLimitError, ModelTimeoutError
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver

from agent import __main__ as agent_cli
from agent import checkpointer as cp_mod
from agent import dispatcher
from agent import main as agent_main
from backend.main import app
from backend.tests.auth_helpers import (
    DANA_EMAIL,
    agent_headers,
    auth_headers,
    install_fake_jwks,
    install_test_api_key,
)


class StubModel(GenericFakeChatModel):
    """Scripted chat model stub supporting bind_tools."""

    def bind_tools(self, tools: Any, **kwargs: Any) -> "StubModel":
        """Return self when tools are bound."""
        return self


def _decision_msg(decision: str, payout: float, reason: str) -> AIMessage:
    """Build a structured JSON decision AIMessage for StubModel."""
    return AIMessage(
        content=json.dumps(
            {
                "decision": decision,
                "payout": payout,
                "policy_section": "Section 3: Trip Delay",
                "rationale": reason,
            }
        )
    )


@pytest.fixture
def isolated_backend(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Provide an isolated SQLite DB wired into agent.main.backend."""
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / "dispatcher_test.db"))
    install_fake_jwks(monkeypatch)
    install_test_api_key(monkeypatch)
    monkeypatch.setattr(agent_main, "backend", lambda: TestClient(app))
    return TestClient(app, headers={**agent_headers(), **auth_headers(DANA_EMAIL)})


def test_new_checkpointer_returns_distinct_postgres_savers_on_shared_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify Postgres mode returns a fresh PostgresSaver per call on one pool."""
    cp_mod.close_checkpointer()
    created_pools: list[object] = []

    class FakePool:
        def __init__(self) -> None:
            self.closed = False

        def close(self) -> None:
            self.closed = True

    class FakePostgresSaver:
        def __init__(self, pool: object) -> None:
            self.conn = pool

    def fake_create_pool(url: str, schema: str, pool_size: int) -> Any:
        assert pool_size == 4
        assert schema == "undercover"
        pool = FakePool()
        created_pools.append(pool)
        return pool

    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@localhost:5432/db")
    monkeypatch.setenv("UNDERCOVER_USE_DATABASE_URL", "1")
    monkeypatch.setattr(cp_mod, "_create_postgres_pool", fake_create_pool)
    monkeypatch.setattr(cp_mod, "PostgresSaver", FakePostgresSaver)

    try:
        saver1 = cp_mod.new_checkpointer()
        saver2 = cp_mod.new_checkpointer()
        assert saver1 is not saver2
        assert len(created_pools) == 1
        assert getattr(saver1, "conn", None) is created_pools[0]
        assert getattr(saver2, "conn", None) is created_pools[0]
    finally:
        cp_mod.close_checkpointer()
        assert getattr(created_pools[0], "closed", False) is True


def test_dispatcher_enforces_max_concurrency_and_skips_resuming(
    isolated_backend: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify peak concurrency never exceeds N and skipped claims are untouched."""
    lock = threading.Lock()
    in_flight = 0
    peak_in_flight = 0
    worked: list[str] = []

    def fake_work_claim(
        claim_id: str,
        *,
        run_id: str | None = None,
        is_eval: bool = False,
        run_options: Any = None,
    ) -> agent_main.ClaimRunMetrics:
        nonlocal in_flight, peak_in_flight
        with lock:
            in_flight += 1
            peak_in_flight = max(peak_in_flight, in_flight)
            worked.append(claim_id)
        time.sleep(0.06)
        with lock:
            in_flight -= 1
        return agent_main.ClaimRunMetrics(
            reply=f"{claim_id}: decline ($0.00)",
            usage={"llm_cost": 0.0, "total_tokens": 0, "model_calls": 0},
            tool_names=[],
            latency_seconds=0.06,
            claim={"claim_id": claim_id, "status": "decided", "decision": "decline"},
        )

    monkeypatch.setattr(agent_main, "work_claim_for_run", fake_work_claim)
    claims = ["CLM-1001", "CLM-1002", "CLM-1003", "CLM-1004", "CLM-1005", "CLM-1006"]
    results = dispatcher.dispatch_claims(
        dispatcher.DispatchOptions(
            concurrency=2,
            run_id="DSP-CONC-2",
            claim_ids=claims,
            skip_claim_ids=frozenset({"CLM-1003"}),
        )
    )
    assert peak_in_flight <= 2
    assert peak_in_flight == 2
    assert "CLM-1003" not in worked
    assert len(results) == 5
    assert all(r["outcome"] == "completed" for r in results)


def test_rate_limit_retries_same_attempt_and_exhausted_leaves_in_progress(
    isolated_backend: TestClient,
) -> None:
    """Verify transient errors resume from checkpoint; exhaustion leaves in_progress."""
    saver = InMemorySaver()

    class RateLimitedOnceModel(StubModel):
        """Raises ModelRateLimitError on call 2, then finishes from checkpoint."""

        calls: int = 0

        def _generate(
            self,
            messages: list[Any],
            stop: list[str] | None = None,
            run_manager: Any = None,
            **kwargs: Any,
        ) -> Any:
            self.calls += 1
            if self.calls == 2:
                raise ModelRateLimitError("429 Too Many Requests")
            return super()._generate(
                messages, stop=stop, run_manager=run_manager, **kwargs
            )

    llm_retry = RateLimitedOnceModel(
        messages=iter(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "calculate_payout",
                            "args": {
                                "policy_id": "POL-2001",
                                "benefit": "trip_delay",
                                "lines": [
                                    {
                                        "description": "Hotel and meals",
                                        "amount": 420.0,
                                        "quantity": 1,
                                        "kind": "expense",
                                    }
                                ],
                            },
                            "id": "rl-1",
                        }
                    ],
                ),
                AIMessage(content="Finished after retry."),
                _decision_msg("approve", 420.0, "Approved after rate-limit retry."),
            ]
        )
    )
    res_retry = dispatcher.dispatch_claims(
        dispatcher.DispatchOptions(
            concurrency=1,
            run_id="DSP-RL-1",
            claim_ids=["CLM-1001"],
            llm=llm_retry,
            checkpointer=saver,
            retry_max_attempts=3,
            retry_initial_interval=0.01,
        )
    )
    assert res_retry[0]["outcome"] == "completed"
    claim_1 = isolated_backend.get("/api/claims/CLM-1001").json()
    assert claim_1["status"] == "decided"
    assert claim_1["decision"] == "approve"
    assert claim_1["attempts"] == 0
    assert len(isolated_backend.get("/api/payments").json()) == 1

    # Now test exhausted timeouts on CLM-1002 while sibling CLM-1004 succeeds
    class ExhaustedForOneClaimModel(StubModel):
        """Always times out for CLM-1002, succeeds for CLM-1004."""

        def _generate(
            self,
            messages: list[Any],
            stop: list[str] | None = None,
            run_manager: Any = None,
            **kwargs: Any,
        ) -> Any:
            joined = " ".join(str(getattr(m, "content", "")) for m in messages)
            if "CLM-1002" in joined:
                raise ModelTimeoutError("OpenRouter timeout")
            return super()._generate(
                messages, stop=stop, run_manager=run_manager, **kwargs
            )

    llm_mixed = ExhaustedForOneClaimModel(
        messages=iter(
            [
                AIMessage(content="Declined."),
                _decision_msg("decline", 0.0, "Excluded."),
            ]
        )
    )
    res_mixed = dispatcher.dispatch_claims(
        dispatcher.DispatchOptions(
            concurrency=2,
            run_id="DSP-TO-1",
            claim_ids=["CLM-1002", "CLM-1004"],
            llm=llm_mixed,
            checkpointer=InMemorySaver(),
            retry_max_attempts=2,
            retry_initial_interval=0.01,
        )
    )
    by_id = {r["claim_id"]: r for r in res_mixed}
    assert by_id["CLM-1002"]["outcome"] == "in_progress"
    assert by_id["CLM-1004"]["outcome"] == "completed"
    c2 = isolated_backend.get("/api/claims/CLM-1002").json()
    c4 = isolated_backend.get("/api/claims/CLM-1004").json()
    assert c2["status"] == "in_progress"
    assert c2["attempts"] == 0
    assert c4["status"] == "decided"


def test_non_transient_failure_retries_once_in_same_dispatch(
    isolated_backend: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify a non-transient error fails to waiting and is tried once more."""
    call_counts: dict[str, int] = {"CLM-1001": 0, "CLM-1002": 0}

    def flaky_work(
        claim_id: str,
        *,
        run_id: str | None = None,
        is_eval: bool = False,
        run_options: Any = None,
    ) -> agent_main.ClaimRunMetrics:
        call_counts[claim_id] = call_counts.get(claim_id, 0) + 1
        if claim_id == "CLM-1001" and call_counts[claim_id] == 1:
            raise ValueError("Transient parse bug on first try")
        if claim_id == "CLM-1002":
            raise RuntimeError("Persistent bug on both tries")
        isolated_backend.post(
            f"/api/claims/{claim_id}/decision",
            json={
                "decision": "decline",
                "payout": 0.0,
                "policy_section": "Section 9",
                "reason": "Recovered on retry.",
            },
        )
        return agent_main.ClaimRunMetrics(
            reply=f"{claim_id}: decline ($0.00)",
            usage={"llm_cost": 0.0, "total_tokens": 0, "model_calls": 0},
            tool_names=[],
            latency_seconds=0.01,
            claim=isolated_backend.get(f"/api/claims/{claim_id}").json(),
        )

    monkeypatch.setattr(agent_main, "work_claim_for_run", flaky_work)
    results = dispatcher.dispatch_claims(
        dispatcher.DispatchOptions(
            concurrency=2,
            run_id="DSP-ERR-1",
            claim_ids=["CLM-1001", "CLM-1002"],
        )
    )
    by_id = {r["claim_id"]: r for r in results}
    assert call_counts["CLM-1001"] == 2
    assert call_counts["CLM-1002"] == 2
    assert by_id["CLM-1001"]["outcome"] == "completed"
    assert by_id["CLM-1002"]["outcome"] == "left_for_handler"
    assert isolated_backend.get("/api/claims/CLM-1001").json()["status"] == "decided"
    assert (
        isolated_backend.get("/api/claims/CLM-1002").json()["status"]
        == "left_for_handler"
    )


def test_langfuse_run_tag_and_positional_cli_arg(
    isolated_backend: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify run_id is added to langfuse_tags metadata and positional CLI works."""
    captured_configs: list[dict[str, Any]] = []
    orig_build = agent_main.build_claim_graph

    def spy_build(
        llm: Any, saver: Any, telemetry_ctx: Any = None, **kwargs: Any
    ) -> Any:
        graph: Any = orig_build(llm, saver, telemetry_ctx=telemetry_ctx, **kwargs)
        orig_invoke = graph.invoke

        def wrapped_invoke(
            inp: Any, config: RunnableConfig | None = None, **kwargs: Any
        ) -> Any:
            if isinstance(config, dict):
                captured_configs.append(dict(config))
            return orig_invoke(inp, config=config, **kwargs)

        monkeypatch.setattr(graph, "invoke", wrapped_invoke)
        return graph

    monkeypatch.setattr(agent_main, "build_claim_graph", spy_build)
    llm = StubModel(
        messages=iter(
            [
                AIMessage(content="Declined."),
                _decision_msg("decline", 0.0, "Excluded."),
            ]
        )
    )
    agent_main.work_claim_for_run(
        "CLM-1004",
        run_id="DSP-TAG-42",
        run_options=agent_main.ClaimRunOptions(llm=llm, checkpointer=InMemorySaver()),
    )
    assert len(captured_configs) == 1
    cfg = captured_configs[0]
    assert "DSP-TAG-42" in cfg["tags"]
    assert "DSP-TAG-42" in cfg["metadata"]["langfuse_tags"]
    assert cfg["metadata"]["run_id"] == "DSP-TAG-42"

    parsed = agent_cli.parse_args(["CLM-1001"])
    assert agent_cli._select_target_claims(parsed) == ["CLM-1001"]


def test_eval_dispatch_uses_ephemeral_memory_saver_and_preloads_prompt_once(
    isolated_backend: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Eval batches use InMemorySaver (no Postgres checkpoints) and 1 prompt fetch."""
    prompt_fetches = 0
    orig_fetch = agent_main.fetch_claim_system_prompt

    def spy_fetch(instructions_override: str | None = None) -> str:
        nonlocal prompt_fetches
        prompt_fetches += 1
        return orig_fetch(instructions_override)

    def fail_new_checkpointer() -> Any:
        raise AssertionError("Eval claims must not open PostgresSaver checkpointers")

    flushes = 0

    def spy_flush() -> None:
        nonlocal flushes
        flushes += 1

    monkeypatch.setattr(agent_main, "fetch_claim_system_prompt", spy_fetch)
    monkeypatch.setattr(agent_main, "new_checkpointer", fail_new_checkpointer)
    monkeypatch.setattr(agent_main, "flush_traces", spy_flush)
    monkeypatch.setattr(dispatcher, "flush_traces", spy_flush)

    prep = isolated_backend.post(
        "/api/evaluations/prepare",
        json={
            "run_id": "EVL-FAST-001",
            "dataset": "eval",
            "tiny_only": True,
            "concurrency": 3,
            "config_version": 1,
            "improvement_round_id": None,
            "is_round_eval": False,
            "model_name": "stub-model",
            "reasoning_effort": "low",
        },
    )
    assert prep.status_code == 200
    claim_ids = prep.json()["claim_ids"][:3]

    class _ThreadSafeDeclineModel(StubModel):
        """Thread-safe stub returning agent reply then JSON decision per claim."""

        def _generate(
            self,
            messages: list[Any],
            stop: list[str] | None = None,
            run_manager: Any = None,
            **kwargs: Any,
        ) -> Any:
            _ = (stop, run_manager, kwargs)
            msg = (
                _decision_msg("decline", 0.0, "Excluded.")
                if len(messages) > 2
                else AIMessage(content="Declined.")
            )
            return ChatResult(generations=[ChatGeneration(message=msg)])

    llm = _ThreadSafeDeclineModel(messages=iter([]))
    results = dispatcher.dispatch_claims(
        dispatcher.DispatchOptions(
            concurrency=3,
            run_id="EVL-FAST-001",
            is_eval=True,
            claim_ids=claim_ids,
            llm=llm,
            checkpointer=None,
        )
    )
    assert len(results) == 3
    assert all(r["outcome"] == "completed" for r in results)
    assert prompt_fetches == 1
    assert flushes == 1
