"""Unit and integration tests for per-claim and aggregated tracking telemetry."""

import json
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from agent import main as agent_main
from backend import agent_client
from backend.main import app
from backend.tests.auth_helpers import (
    DANA_EMAIL,
    agent_headers,
    auth_headers,
    install_fake_jwks,
    install_test_api_key,
)


class TelemetryStubModel(GenericFakeChatModel):
    """Scripted chat model stub supporting bind_tools and usage metadata."""

    def bind_tools(self, tools: Any, **kwargs: Any) -> "TelemetryStubModel":
        """Return self when tools are bound."""
        return self


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Create an isolated SQLite backend TestClient wired into agent.main."""
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / "telemetry_test.db"))
    install_fake_jwks(monkeypatch)
    install_test_api_key(monkeypatch)
    monkeypatch.setattr(agent_main, "backend", lambda: TestClient(app))
    monkeypatch.setattr(
        agent_client, "notify_resume_claim", lambda _cid, _payload: True
    )
    return TestClient(app, headers={**agent_headers(), **auth_headers(DANA_EMAIL)})


def _ai_msg(
    content: str,
    *,
    cost: float,
    tokens: tuple[int, int] = (100, 20),
    detail_tokens: tuple[int, int] = (0, 0),
) -> AIMessage:
    """Build an AIMessage carrying OpenRouter usage.cost and token details."""
    input_tokens, output_tokens = tokens
    reasoning_tokens, cached_tokens = detail_tokens
    return AIMessage(
        content=content,
        usage_metadata={
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
            "input_token_details": {"cache_read": cached_tokens},
            "output_token_details": {"reasoning": reasoning_tokens},
        },
        response_metadata={
            "token_usage": {
                "prompt_tokens": input_tokens,
                "completion_tokens": output_tokens,
                "total_tokens": input_tokens + output_tokens,
                "cost": cost,
            }
        },
    )


def test_record_model_calls_work_segments_and_global_summary(
    client: TestClient,
) -> None:
    """Verify per-claim aggregates, granular calls, global summary, and reset."""
    res1 = client.post(
        "/api/claims/CLM-1001/model-calls",
        json={
            "run_id": "DSP-001",
            "attempt_number": 1,
            "node_name": "agent",
            "phase": "run",
            "model_name": "openai/gpt-6-luna",
            "reasoning_effort": "low",
            "input_tokens": 1000,
            "output_tokens": 200,
            "reasoning_tokens": 80,
            "cached_tokens": 400,
            "total_tokens": 1200,
            "cost_usd": 0.002,
            "duration_seconds": 1.2,
        },
    )
    assert res1.status_code == 200

    res2 = client.post(
        "/api/claims/CLM-1001/model-calls",
        json={
            "run_id": "DSP-001",
            "attempt_number": 1,
            "node_name": "decide",
            "phase": "run",
            "model_name": "openai/gpt-6-luna",
            "reasoning_effort": "low",
            "input_tokens": 1200,
            "output_tokens": 100,
            "reasoning_tokens": 20,
            "cached_tokens": 800,
            "total_tokens": 1300,
            "cost_usd": 0.004,
            "duration_seconds": 0.8,
        },
    )
    assert res2.status_code == 200

    seg = client.post(
        "/api/claims/CLM-1001/work-segments",
        json={
            "run_id": "DSP-001",
            "attempt_number": 1,
            "phase": "run",
            "outcome": "completed",
            "started_at": "2026-12-07T20:00:00+00:00",
            "finished_at": "2026-12-07T20:00:02.500000+00:00",
            "duration_seconds": 2.5,
            "model_calls_count": 2,
            "tool_calls_count": 3,
            "cost_usd": 0.006,
            "total_tokens": 2500,
        },
    )
    assert seg.status_code == 200

    # Record a second claim in the hard tier to verify min/avg/max & by_tier
    client.post(
        "/api/claims/CLM-1201/model-calls",
        json={
            "run_id": "DSP-001",
            "attempt_number": 1,
            "node_name": "agent",
            "phase": "run",
            "model_name": "openai/gpt-6-luna",
            "reasoning_effort": "low",
            "input_tokens": 500,
            "output_tokens": 100,
            "reasoning_tokens": 10,
            "cached_tokens": 0,
            "total_tokens": 600,
            "cost_usd": 0.001,
            "duration_seconds": 0.5,
        },
    )
    client.post(
        "/api/claims/CLM-1201/work-segments",
        json={
            "run_id": "DSP-001",
            "attempt_number": 1,
            "phase": "run",
            "outcome": "completed",
            "started_at": "2026-12-07T20:00:01+00:00",
            "finished_at": "2026-12-07T20:00:01.700000+00:00",
            "duration_seconds": 0.7,
            "model_calls_count": 1,
            "tool_calls_count": 1,
            "cost_usd": 0.001,
            "total_tokens": 600,
        },
    )

    detail = client.get("/api/claims/CLM-1001").json()
    tracking = detail["tracking"]
    assert tracking["last_run_id"] == "DSP-001"
    assert tracking["model_name"] == "openai/gpt-6-luna"
    assert tracking["reasoning_effort"] == "low"
    assert tracking["model_calls_count"] == 2
    assert tracking["tool_calls_count"] == 3
    assert tracking["input_tokens"] == 2200
    assert tracking["output_tokens"] == 300
    assert tracking["reasoning_tokens"] == 100
    assert tracking["cached_tokens"] == 1200
    assert tracking["total_tokens"] == 2500
    assert tracking["total_cost_usd"] == pytest.approx(0.006)
    assert tracking["avg_call_cost_usd"] == pytest.approx(0.003)
    assert tracking["max_call_cost_usd"] == pytest.approx(0.004)
    assert tracking["work_duration_seconds"] == pytest.approx(2.5)
    assert tracking["avg_call_duration_seconds"] == pytest.approx(1.0)
    assert tracking["max_call_duration_seconds"] == pytest.approx(1.2)
    assert len(detail["model_calls"]) == 2
    assert len(client.get("/api/claims/CLM-1001/model-calls").json()) == 2

    summary = client.get("/api/metrics/summary").json()
    assert summary["total_claims"] == 76
    assert summary["tracked_claims"] == 2
    assert summary["total_model_calls"] == 3
    assert summary["max_model_calls"] == 2
    assert summary["total_cost_usd"] == pytest.approx(0.007)
    assert summary["avg_cost_usd"] == pytest.approx(0.0035)
    assert summary["min_cost_usd"] == pytest.approx(0.001)
    assert summary["max_cost_usd"] == pytest.approx(0.006)
    assert summary["total_work_seconds"] == pytest.approx(3.2)
    assert summary["min_work_seconds"] == pytest.approx(0.7)
    assert summary["max_work_seconds"] == pytest.approx(2.5)
    tiers = {row["tier"]: row for row in summary["by_tier"]}
    assert tiers["standard"]["tracked_claims"] == 1
    assert tiers["hard"]["tracked_claims"] == 1

    # Resetting CLM-1001 clears all its tracking fields and model calls
    client.post("/api/claims/CLM-1001/reset", headers=auth_headers(DANA_EMAIL))
    after_reset = client.get("/api/claims/CLM-1001").json()
    assert after_reset["tracking"]["model_calls_count"] == 0
    assert after_reset["tracking"]["total_cost_usd"] == 0.0
    assert after_reset["tracking"]["work_duration_seconds"] == 0.0
    assert after_reset["model_calls"] == []


def test_agent_records_cost_tokens_and_excludes_sign_off_wait(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify agent+decide calls are persisted and human wait is excluded from time."""
    saver = InMemorySaver()
    llm = TelemetryStubModel(
        messages=iter(
            [
                _ai_msg(
                    "Medical fracture covered for $3,750.",
                    cost=0.0032,
                    tokens=(1500, 250),
                    detail_tokens=(90, 600),
                ),
                _ai_msg(
                    json.dumps(
                        {
                            "decision": "approve",
                            "payout": 3750.0,
                            "policy_section": "Section 7: Emergency Medical",
                            "rationale": "Covered fracture less $50 deductible.",
                        }
                    ),
                    cost=0.0018,
                    tokens=(1700, 80),
                    detail_tokens=(15, 1200),
                ),
            ]
        )
    )
    t0 = time.perf_counter()
    paused = agent_main.run_claim_with_metrics(
        "CLM-1003",
        "CLM-1003",
        llm=llm,
        checkpointer=saver,
        trace_options=agent_main.ClaimTraceOptions(run_id="DSP-PAUSE-1"),
    )
    assert paused.interrupted is True

    # Simulate human sign-off wait that must NOT be counted in work_duration_seconds
    time.sleep(0.6)

    item_id = client.get("/api/claims/CLM-1003").json()["pending_inbox_item"]["id"]
    client.post(
        f"/api/inbox/{item_id}/respond",
        json={"action": "approve", "note": "Verified."},
        headers=auth_headers(DANA_EMAIL),
    )
    resumed = agent_main.resume_claim(
        "CLM-1003",
        resume_payload={
            "action": "approve",
            "handler_id": "HND-01",
            "handler_name": "Dana Whitfield",
            "note": "Verified.",
        },
        thread_id="CLM-1003",
        run_options=agent_main.ClaimRunOptions(llm=llm, checkpointer=saver),
    )
    wall_elapsed = time.perf_counter() - t0
    assert resumed.interrupted is False
    detail = client.get("/api/claims/CLM-1003").json()
    tracking = detail["tracking"]
    assert tracking["last_run_id"] == "DSP-PAUSE-1"
    assert tracking["model_name"] == "openai/gpt-6-luna"
    assert tracking["reasoning_effort"] == "low"
    assert tracking["model_calls_count"] == 3
    assert tracking["total_cost_usd"] == pytest.approx(0.005)
    assert tracking["avg_call_cost_usd"] == pytest.approx(0.005 / 3, abs=1e-6)
    assert tracking["max_call_cost_usd"] == pytest.approx(0.0032)
    assert tracking["reasoning_tokens"] == 105
    assert tracking["cached_tokens"] == 1800
    # Active compute time excludes the 0.6s human wait
    assert wall_elapsed >= 0.6
    assert tracking["work_duration_seconds"] < wall_elapsed - 0.45

    # Verify MODEL_NAME override records reasoning_effort="none"
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    llm_free = TelemetryStubModel(
        messages=iter(
            [
                _ai_msg("Declined.", cost=0.0, tokens=(100, 20)),
                _ai_msg(
                    json.dumps(
                        {
                            "decision": "decline",
                            "payout": 0.0,
                            "policy_section": "Section 9",
                            "rationale": "Excluded.",
                        }
                    ),
                    cost=0.0,
                    tokens=(120, 30),
                ),
            ]
        )
    )
    agent_main.run_claim_with_metrics(
        "CLM-1004", "CLM-1004", llm=llm_free, checkpointer=InMemorySaver()
    )
    free_detail = client.get("/api/claims/CLM-1004").json()
    assert free_detail["tracking"]["model_name"] == "openrouter/free"
    assert free_detail["tracking"]["reasoning_effort"] == "default"
    assert free_detail["tracking"]["last_run_id"] is None
