"""Unit tests for UnderCover Claim Agent tools, payout guardrails, and config."""

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from agent import main
from agent import tools as agent_tools
from agent.config import get_agent_config
from backend.main import app
from backend.tests.auth_helpers import agent_headers, install_test_api_key


class StubModel(GenericFakeChatModel):
    """Scripted chat model stub supporting bind_tools."""

    def bind_tools(self, tools: Any, **kwargs: Any) -> "StubModel":
        """Return self when tools are bound."""
        return self


@pytest.fixture
def isolated_backend(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Configure an isolated SQLite database and patch agent.main.backend."""
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / "agent_test.db"))
    install_test_api_key(monkeypatch)
    monkeypatch.setattr(main, "backend", lambda: TestClient(app))
    return TestClient(app, headers=agent_headers())


def test_minimal_claim_agent_toolset(isolated_backend: TestClient) -> None:
    """Verify Claim Agent exposes only the strictly required tools."""
    tool_names = [tool.name for tool in main.CLAIM_GRAPH_TOOLS]
    assert tool_names == ["calculate_payout", "qdrant-find", "ask_handler"]
    assert "Queued question" in main.ask_handler.invoke({"question": "Is X covered?"})


def test_calculate_payout_tool_and_guardrails(isolated_backend: TestClient) -> None:
    """Verify calculate_payout double-deduction, unmapped items, and valid calls."""
    token = agent_tools._ACTIVE_CLAIM_ITEMS.set(
        [
            {
                "description": "Non-refundable flight",
                "category": "flight",
                "amount": 500.0,
            },
            {"description": "Prepaid hotel", "category": "hotel", "amount": 300.0},
        ]
    )
    try:
        # Reject passing both paid_by_others and other_payments
        err_both = main.calculate_payout.invoke(
            {
                "policy_id": "POL-2001",
                "benefit": "trip_cancellation",
                "lines": [
                    {
                        "description": "Non-refundable flight",
                        "amount": 500.0,
                        "quantity": 1,
                        "kind": "expense",
                    }
                ],
                "paid_by_others": 100.0,
                "other_payments": [50.0],
            }
        )
        assert "error" in err_both

        # Detect double deduction when submitted line already subtracted refund
        err_double = main.calculate_payout.invoke(
            {
                "policy_id": "POL-2001",
                "benefit": "trip_cancellation",
                "lines": [
                    {
                        "description": "Non-refundable flight",
                        "amount": 400.0,
                        "quantity": 1,
                        "kind": "expense",
                    },
                    {
                        "description": "Prepaid hotel",
                        "amount": 300.0,
                        "quantity": 1,
                        "kind": "expense",
                    },
                ],
                "paid_by_others": 100.0,
            }
        )
        assert "Double deduction detected" in err_double["error"]

        # Valid call with full gross lines + other_payments list
        valid = main.calculate_payout.invoke(
            {
                "policy_id": "POL-2001",
                "benefit": "trip_cancellation",
                "lines": [
                    {
                        "description": "Non-refundable flight",
                        "amount": 500.0,
                        "quantity": 1,
                        "kind": "expense",
                    },
                    {
                        "description": "Prepaid hotel",
                        "amount": 300.0,
                        "quantity": 1,
                        "kind": "expense",
                    },
                ],
                "other_payments": [100.0, 50.0],
            }
        )
        assert valid["payout"] == 650.0
    finally:
        agent_tools._ACTIVE_CLAIM_ITEMS.reset(token)


def test_run_with_tool_error_boundary_and_payout_tool(
    isolated_backend: TestClient,
) -> None:
    """Verify tool errors return ToolMessages instead of crashing the graph."""
    replies = [
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "nonexistent_tool",
                    "args": {},
                    "id": "call-bad",
                },
                {
                    "name": "calculate_payout",
                    "args": {
                        "policy_id": "POL-2001",
                        "benefit": "trip_delay",
                        "lines": [
                            {
                                "description": "Airport hotel",
                                "amount": 285.0,
                                "quantity": 1,
                                "kind": "hotel",
                                "nights": 1,
                            },
                            {
                                "description": "Meals and taxi",
                                "amount": 135.0,
                                "quantity": 1,
                                "kind": "expense",
                            },
                        ],
                    },
                    "id": "call-ok",
                },
            ],
        ),
        AIMessage(content="Ready to decide CLM-1001."),
        AIMessage(
            content=json.dumps(
                {
                    "decision": "approve",
                    "payout": 420.0,
                    "policy_section": "Section 3: Trip Delay",
                    "rationale": "Crew delay exceeded 6 hours; all receipts valid.",
                }
            )
        ),
    ]
    reply = main.run(
        "CLM-1001",
        "CLM-1001",
        llm=StubModel(messages=iter(replies)),
        checkpointer=InMemorySaver(),
    )
    assert reply == "CLM-1001: approve ($420.00)"
    claim = isolated_backend.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "decided"
    assert claim["payment_status"] == "paid"
    assert claim["sections_read"] == []


def test_agent_config_defaults_and_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify agent config resolves model, concurrency, and database defaults."""
    monkeypatch.delenv("MODEL_NAME", raising=False)
    monkeypatch.delenv("CLAIM_MODEL_NAME", raising=False)
    monkeypatch.delenv("CLAIM_REASONING_EFFORT", raising=False)
    cfg = get_agent_config()
    assert cfg.claim_model_name == "openai/gpt-6-luna"
    assert cfg.claim_reasoning_effort == "low"
    assert cfg.max_concurrency == 25
    assert cfg.max_model_calls == 30
    assert cfg.database_url is None

    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    cfg_free = get_agent_config()
    assert cfg_free.claim_model_name == "openrouter/free"
    assert cfg_free.claim_reasoning_effort is None
