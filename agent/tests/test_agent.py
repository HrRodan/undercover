"""Unit tests for the UnderCover Claim Subagent, tools, middleware, and config."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain.agents.middleware import ModelResponse
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, ToolMessage

from agent import main
from agent import tools as agent_tools
from backend.main import app


class StubModel(GenericFakeChatModel):
    """A chat model that gives scripted replies in place of a real model."""

    def bind_tools(self, tools: Any, **kwargs: Any) -> "StubModel":
        """Return self when tools are bound."""
        return self


@pytest.fixture
def isolated_backend(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Configure an isolated SQLite database and patch agent.main.backend."""
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / "agent_test.db"))
    monkeypatch.setattr(main, "backend", lambda: TestClient(app))
    return TestClient(app)


def test_check_backend(isolated_backend: TestClient) -> None:
    """Verify check_backend tool calls /api/health."""
    assert main.check_backend.invoke({}) == "ok"


def test_run_approve_under_limit_and_read_sections(
    isolated_backend: TestClient,
) -> None:
    """Verify subagent reads sections, approves, and pays a claim under $1,000."""
    replies = [
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "get_claim",
                    "args": {"claim_id": "CLM-1001"},
                    "id": "call-1",
                }
            ],
        ),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "get_policy",
                    "args": {"policy_id": "POL-2001"},
                    "id": "call-2",
                }
            ],
        ),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "get_customer",
                    "args": {"customer_id": "CUS-3001"},
                    "id": "call-3",
                }
            ],
        ),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "list_document_sections",
                    "args": {"doc_name": "policy_wording"},
                    "id": "call-4a",
                },
                {
                    "name": "search_documents",
                    "args": {"query": "Trip Delay waiting period"},
                    "id": "call-4b",
                },
                {
                    "name": "read_document_section",
                    "args": {
                        "doc_name": "policy_wording",
                        "section_id": "Trip Delay",
                    },
                    "id": "call-4c",
                },
                {
                    "name": "read_document_section",
                    "args": {
                        "doc_name": "claims_manual",
                        "section_id": "7",
                    },
                    "id": "call-4d",
                },
            ],
        ),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "decide_claim",
                    "args": {
                        "claim_id": "CLM-1001",
                        "decision": "approve",
                        "payout": 420.0,
                        "policy_section": "Section 3: Trip Delay",
                        "reason": (
                            "Flight MA 611 was canceled due to crew availability, "
                            "causing a 19-hour delay exceeding the 6-hour Premium "
                            "waiting period. Hotel, meal, and taxi receipts total "
                            "$420.00 within the $800.00 Trip Delay maximum."
                        ),
                    },
                    "id": "call-5",
                }
            ],
        ),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "pay_claim",
                    "args": {"claim_id": "CLM-1001", "amount": 420.0},
                    "id": "call-6",
                }
            ],
        ),
        AIMessage(content="CLM-1001: approve ($420.00)"),
    ]
    reply = main.run("CLM-1001", "thread-1", StubModel(messages=iter(replies)))
    assert reply == "CLM-1001: approve ($420.00)"

    claim = isolated_backend.get("/api/claims/CLM-1001").json()
    assert claim["status"] == "decided"
    assert claim["decision"] == "approve"
    assert claim["payout"] == 420.0
    assert claim["payment_status"] == "paid"
    assert claim["amount_paid"] == 420.0
    assert "Policy Wording — 3. Trip Delay" in claim["sections_read"]
    assert "Claims Manual — 7. Interpretation notes" in claim["sections_read"]


def test_run_approve_over_limit_holds_payment_pending_sign_off(
    isolated_backend: TestClient,
) -> None:
    """Verify agent payout over $1,000 is blocked pending handler sign-off."""
    replies = [
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "get_claim",
                    "args": {"claim_id": "CLM-1003"},
                    "id": "call-1",
                }
            ],
        ),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "decide_claim",
                    "args": {
                        "claim_id": "CLM-1003",
                        "decision": "approve",
                        "payout": 3750.0,
                        "policy_section": "Section 7: Emergency Medical",
                        "reason": (
                            "Emergency treatment for a fractured wrist in Lisbon is "
                            "covered under Section 7. After the $50.00 Premium "
                            "deductible, the payable amount is $3,750.00."
                        ),
                    },
                    "id": "call-2",
                }
            ],
        ),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "pay_claim",
                    "args": {"claim_id": "CLM-1003", "amount": 3750.0},
                    "id": "call-3",
                }
            ],
        ),
        AIMessage(
            content="Claim CLM-1003 approved for $3,750.00; awaiting handler sign-off."
        ),
    ]
    reply = main.run("CLM-1003", "thread-3", StubModel(messages=iter(replies)))
    assert "awaiting handler sign-off" in reply

    claim = isolated_backend.get("/api/claims/CLM-1003").json()
    assert claim["status"] == "waiting_for_sign_off"
    assert claim["decision"] == "approve"
    assert claim["payout"] == 3750.0
    assert claim["payment_status"] == "pending_sign_off"
    assert claim["amount_paid"] == 0.0
    step_messages = [s["message"] for s in claim["steps"]]
    assert "Payment of $3,750.00 held pending handler sign-off" in step_messages


def test_model_configuration_and_reasoning_efforts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify queue (medium) and claim (low) model configurations and overrides."""
    with main.backend() as client:
        assert str(client.base_url).startswith("http://localhost:8000")

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    monkeypatch.delenv("QUEUE_MODEL_NAME", raising=False)
    monkeypatch.delenv("CLAIM_MODEL_NAME", raising=False)
    monkeypatch.delenv("QUEUE_REASONING_EFFORT", raising=False)
    monkeypatch.delenv("CLAIM_REASONING_EFFORT", raising=False)

    q_model = main.model("queue")
    c_model = main.model("claim")
    assert q_model.model_name == "openai/gpt-6-luna"
    assert q_model.reasoning_effort == "medium"
    assert c_model.model_name == "openai/gpt-6-luna"
    assert c_model.reasoning_effort == "low"

    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    assert main.model("queue").model_name == "openrouter/free"
    assert main.model("queue").reasoning_effort is None
    assert main.model("claim").model_name == "openrouter/free"
    assert main.model("claim").reasoning_effort is None

    monkeypatch.setenv("QUEUE_REASONING_EFFORT", "high")
    assert main.model("queue").reasoning_effort == "high"
    monkeypatch.setenv("QUEUE_REASONING_EFFORT", "none")
    assert main.model("queue").reasoning_effort == "none"
    monkeypatch.setenv("QUEUE_REASONING_EFFORT", "default")
    assert main.model("queue").reasoning_effort is None


def test_tools_recover_from_wrong_id_and_prevent_double_decision(
    isolated_backend: TestClient,
) -> None:
    """Verify tool error recovery on 404 and duplicate decision/pay guards."""
    assert "error" in main.get_policy.invoke({"policy_id": "CLM-1001"})
    assert "error" in main.get_customer.invoke({"customer_id": "CLM-1001"})
    assert "error" in main.list_document_sections.invoke({"doc_name": "invalid"})[0]
    assert "error" in main.read_document_section.invoke(
        {"doc_name": "claims_manual", "section_id": "999"}
    )
    assert "error" in main.calculate_payout.invoke(
        {
            "policy_id": "POL-9999",
            "benefit": "baggage",
            "lines": [],
            "paid_by_others": 0.0,
        }
    )
    both_refunds = main.calculate_payout.invoke(
        {
            "policy_id": "POL-2001",
            "benefit": "trip_delay",
            "lines": [
                {
                    "description": "Taxi",
                    "amount": 150.0,
                    "quantity": 1,
                    "kind": "expense",
                }
            ],
            "paid_by_others": 20.0,
            "other_payments": [30.0, 50.0],
        }
    )
    assert "error" in both_refunds
    calc = main.calculate_payout.invoke(
        {
            "policy_id": "POL-2001",
            "benefit": "trip_delay",
            "lines": [
                {
                    "description": "Taxi",
                    "amount": 150.0,
                    "quantity": 1,
                    "kind": "expense",
                }
            ],
            "other_payments": [20.0, 30.0, 50.0, 0.0],
        }
    )
    assert calc["payout"] == 50.0
    assert "version" in main.get_policy_wording.invoke({})

    invalid_dec = main.decide_claim.invoke(
        {
            "claim_id": "CLM-1001",
            "reason": "Zero payout cannot be approved.",
            "policy_section": "Section 3: Trip Delay",
            "decision": "approve",
            "payout": 0.0,
        }
    )
    assert invalid_dec["status"] == "invalid_payout"

    dec = main.decide_claim.invoke(
        {
            "claim_id": "CLM-1001",
            "reason": "Covered delay.",
            "policy_section": "Section 3: Trip Delay",
            "decision": "approve",
            "payout": 420.0,
        }
    )
    assert dec["decision"] == "approve"
    assert dec["status"] == "decided"

    dup_dec = main.decide_claim.invoke(
        {
            "claim_id": "CLM-1001",
            "decision": "decline",
            "payout": 0.0,
            "policy_section": "Section 3: Trip Delay",
            "reason": "Duplicate.",
        }
    )
    assert dup_dec["status"] == "already_decided"

    paid = main.pay_claim.invoke({"claim_id": "CLM-1001", "amount": 420.0})
    assert paid["payment_status"] == "paid"

    dup_paid = main.pay_claim.invoke({"claim_id": "CLM-1001", "amount": 420.0})
    assert dup_paid["status"] == "conflict"


def test_middleware_model_retry_and_tool_error_boundary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify model_retry_middleware and tool_error_boundary_middleware."""
    monkeypatch.setenv("MODEL_MAX_RETRIES", "3")
    attempts = 0

    def flaky_handler(_req: Any) -> str:
        nonlocal attempts
        attempts += 1
        if attempts < 2:
            raise RuntimeError("Transient OpenRouter 502")
        return "recovered"

    res = main.model_retry_middleware.wrap_model_call(None, flaky_handler)  # type: ignore[arg-type]
    assert res == "recovered"
    assert attempts == 2

    def always_failing_handler(_req: Any) -> str:
        raise RuntimeError("Permanent failure")

    with pytest.raises(RuntimeError, match="Permanent failure"):
        main.model_retry_middleware.wrap_model_call(None, always_failing_handler)  # type: ignore[arg-type]

    class DummyToolReq:
        tool_call = {"name": "get_claim", "id": "tc-99"}

    def failing_tool_handler(_req: Any) -> ToolMessage:
        raise ValueError("Bad tool input")

    err_msg = main.tool_error_boundary_middleware.wrap_tool_call(
        DummyToolReq(),  # type: ignore[arg-type]
        failing_tool_handler,
    )
    assert isinstance(err_msg, ToolMessage)
    assert "Error in get_claim: Bad tool input" in str(err_msg.content)


def test_stop_after_decision_middleware_and_fast_harness_helpers(
    isolated_backend: TestClient,
) -> None:
    """Verify stop_after_decision_middleware, completeness guard, and prompt bundle."""

    class DummyModelReq:
        def __init__(self, messages: list[Any]) -> None:
            self.messages = messages

    called = False

    def next_handler(_req: Any) -> ModelResponse[Any]:
        nonlocal called
        called = True
        return ModelResponse(result=[AIMessage(content="continued")])

    # Decline stops immediately without calling the model
    decline_msg = ToolMessage(
        content=(
            '{"claim_id": "CLM-1002", "decision": "decline", '
            '"status": "decided", "payout": 0.0}'
        ),
        name="decide_claim",
        tool_call_id="tc-1",
    )
    res_dec = main.stop_after_decision_middleware.wrap_model_call(
        DummyModelReq([decline_msg]),  # type: ignore[arg-type]
        next_handler,
    )
    assert isinstance(res_dec, AIMessage)
    assert res_dec.content == "CLM-1002: decline ($0.00)"
    assert called is False

    # Approve over $1,000 stops immediately with sign-off message
    over_msg = ToolMessage(
        content=(
            '{"claim_id": "CLM-1003", "decision": "approve", '
            '"status": "waiting_for_sign_off", "payout": 3750.0}'
        ),
        name="decide_claim",
        tool_call_id="tc-2",
    )
    res_over = main.stop_after_decision_middleware.wrap_model_call(
        DummyModelReq([over_msg]),  # type: ignore[arg-type]
        next_handler,
    )
    assert isinstance(res_over, AIMessage)
    assert "awaiting handler sign-off" in str(res_over.content)

    # Approve <= $1,000 continues so pay_claim runs, then stops after pay_claim
    under_msg = ToolMessage(
        content=(
            '{"claim_id": "CLM-1001", "decision": "approve", '
            '"status": "decided", "payout": 420.0}'
        ),
        name="decide_claim",
        tool_call_id="tc-3",
    )
    res_under = main.stop_after_decision_middleware.wrap_model_call(
        DummyModelReq([under_msg]),  # type: ignore[arg-type]
        next_handler,
    )
    assert called is True
    assert isinstance(res_under, ModelResponse)
    assert res_under.result[0].content == "continued"

    paid_msg = ToolMessage(
        content=(
            '{"claim_id": "CLM-1001", "decision": "approve", '
            '"status": "decided", "payout": 420.0, "payment_status": "paid"}'
        ),
        name="pay_claim",
        tool_call_id="tc-4",
    )
    res_paid = main.stop_after_decision_middleware.wrap_model_call(
        DummyModelReq([paid_msg]),  # type: ignore[arg-type]
        next_handler,
    )
    assert isinstance(res_paid, AIMessage)
    assert res_paid.content == "CLM-1001: approve ($420.00)"

    # Completeness guard flags unmapped items from active claim
    token = agent_tools._ACTIVE_CLAIM_ITEMS.set(
        [
            {"description": "Taxi", "category": "transport", "amount": 50.0},
            {"description": "Power bank", "category": "electronics", "amount": 49.99},
        ]
    )
    try:
        calc = main.calculate_payout.invoke(
            {
                "policy_id": "POL-2001",
                "benefit": "trip_delay",
                "lines": [
                    {
                        "description": "Taxi",
                        "amount": 50.0,
                        "quantity": 1,
                        "kind": "expense",
                    }
                ],
                "paid_by_others": 0.0,
            }
        )
        assert calc["unmapped_claim_items"] == ["Power bank ($49.99)"]
    finally:
        agent_tools._ACTIVE_CLAIM_ITEMS.reset(token)

    # Prompt-cached system prompt and bundled user prompt include wording and prechecks
    sys_prompt = main.fetch_claim_system_prompt()
    assert "Policy Wording" in sys_prompt
    assert "Claims Handling Manual" in sys_prompt
    user_prompt, items = main._build_claim_user_prompt("CLM-1001", preload_context=True)
    assert '"prechecks"' in user_prompt
    assert len(items) == 3


def test_calculate_payout_blocks_double_deduction_and_matches_one_to_one(
    isolated_backend: TestClient,
) -> None:
    """Verify pre-netted lines are blocked and similar item names stay 1-to-1."""
    token = agent_tools._ACTIVE_CLAIM_ITEMS.set(
        [
            {
                "description": "Hotel, seven nights, prepaid",
                "category": "trip_cost",
                "amount": 2394.0,
            },
            {
                "description": "Airport transfers",
                "category": "trip_cost",
                "amount": 85.0,
            },
        ]
    )
    try:
        err = main.calculate_payout.invoke(
            {
                "policy_id": "POL-2001",
                "benefit": "trip_cancellation",
                "lines": [
                    {
                        "description": "Hotel, seven nights, prepaid",
                        "amount": 1710.0,
                        "quantity": 1,
                        "kind": "expense",
                    },
                    {
                        "description": "Airport transfers",
                        "amount": 85.0,
                        "quantity": 1,
                        "kind": "expense",
                    },
                ],
                "other_payments": [684.0, 40.0],
            }
        )
        assert "error" in err
        assert "Double deduction detected" in err["error"]

        ok = main.calculate_payout.invoke(
            {
                "policy_id": "POL-2001",
                "benefit": "trip_cancellation",
                "lines": [
                    {
                        "description": "Hotel, seven nights, prepaid",
                        "amount": 2394.0,
                        "quantity": 1,
                        "kind": "expense",
                    },
                    {
                        "description": "Airport transfers",
                        "amount": 85.0,
                        "quantity": 1,
                        "kind": "expense",
                    },
                ],
                "other_payments": [684.0, 40.0],
            }
        )
        assert "error" not in ok
        assert ok["payout"] == 1755.0
    finally:
        agent_tools._ACTIVE_CLAIM_ITEMS.reset(token)

    med_token = agent_tools._ACTIVE_CLAIM_ITEMS.set(
        [
            {
                "description": "Urgent care visit and stitches",
                "category": "medical",
                "amount": 385.0,
            },
            {
                "description": "Visit to remove the stitches",
                "category": "medical",
                "amount": 95.0,
            },
        ]
    )
    try:
        med_calc = main.calculate_payout.invoke(
            {
                "policy_id": "POL-2001",
                "benefit": "emergency_medical",
                "lines": [
                    {
                        "description": "Urgent care visit and stitches",
                        "amount": 385.0,
                        "quantity": 1,
                        "kind": "expense",
                    }
                ],
                "paid_by_others": 0.0,
            }
        )
        assert med_calc["unmapped_claim_items"] == [
            "Visit to remove the stitches ($95.00)"
        ]
    finally:
        agent_tools._ACTIVE_CLAIM_ITEMS.reset(med_token)
