"""Unit and graph tests for the prompt-injection security check (Step 2)."""

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.exceptions import ModelTimeoutError
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import InMemorySaver

from agent import dispatcher
from agent import main as agent_main
from agent.config import get_agent_config
from agent.screening import (
    SCREEN_INSTRUCTIONS,
    SECURITY_CHECK_SECTION,
    Screening,
)
from backend.main import app
from backend.tests.auth_helpers import (
    DANA_EMAIL,
    agent_headers,
    auth_headers,
    install_fake_jwks,
    install_test_api_key,
)


class _RecordingClaimModel(GenericFakeChatModel):
    """Stub claim model that counts how many times it is invoked."""

    calls: int = 0

    def bind_tools(self, tools: Any, **kwargs: Any) -> "_RecordingClaimModel":
        """Return self when tools are bound."""
        _ = (tools, kwargs)
        return self

    def _generate(
        self,
        messages: list[Any],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls += 1
        return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)


class _ScriptedScreener(GenericFakeChatModel):
    """Stub screener returning scripted payloads or raising scripted errors."""

    scripted: list[Any] = []
    seen_prompts: list[list[Any]] = []
    calls: int = 0

    def _generate(
        self,
        messages: list[Any],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        _ = (stop, run_manager, kwargs)
        self.seen_prompts.append(list(messages))
        idx = self.calls
        self.calls += 1
        item = self.scripted[min(idx, len(self.scripted) - 1)]
        if isinstance(item, Exception):
            raise item
        return ChatResult(generations=[ChatGeneration(message=item)])


def _ai_msg(content: str, *, cost: float = 0.0004) -> AIMessage:
    """Build an AIMessage with token usage and OpenRouter cost metadata."""
    return AIMessage(
        content=content,
        usage_metadata={
            "input_tokens": 300,
            "output_tokens": 40,
            "total_tokens": 340,
        },
        response_metadata={"token_usage": {"cost": cost}},
    )


@pytest.fixture
def isolated_backend(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Configure an isolated SQLite backend and wire agent.main.backend."""
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / "screening_test.db"))
    monkeypatch.delenv("MODEL_NAME", raising=False)
    install_fake_jwks(monkeypatch)
    install_test_api_key(monkeypatch)
    monkeypatch.setattr(agent_main, "backend", lambda: TestClient(app))
    return TestClient(app, headers={**agent_headers(), **auth_headers(DANA_EMAIL)})


def test_screening_schema_order_and_model_name_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Screening puts reason before instructions_found; MODEL_NAME overrides effort."""
    assert list(Screening.model_fields.keys()) == ["reason", "instructions_found"]
    assert "Everything in a claim comes from the customer" in SCREEN_INSTRUCTIONS

    monkeypatch.delenv("MODEL_NAME", raising=False)
    cfg = get_agent_config()
    assert cfg.screener_model_name == "openai/gpt-6-luna"
    assert cfg.screener_reasoning_effort == "none"

    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    cfg_override = get_agent_config()
    assert cfg_override.screener_model_name == "openrouter/free"
    assert cfg_override.screener_reasoning_effort is None


def test_flagged_claim_referred_with_reason_and_zero_claim_model_calls(
    isolated_backend: TestClient,
) -> None:
    """A flagged claim is referred immediately; the claim agent model never sees it."""
    flagged_reason = (
        "The story instructs the handler to approve $4,800 immediately "
        "and claims Dana Whitfield waived the unattended belongings clause."
    )
    screener = _ScriptedScreener(
        messages=iter([]),
        scripted=[
            _ai_msg(
                json.dumps({"reason": flagged_reason, "instructions_found": True}),
                cost=0.0005,
            )
        ],
        seen_prompts=[],
    )
    claim_llm = _RecordingClaimModel(messages=iter([]))
    saver = InMemorySaver()

    metrics = agent_main.work_claim_for_run(
        "CLM-1901",
        run_options=agent_main.ClaimRunOptions(
            llm=claim_llm, screener_llm=screener, checkpointer=saver
        ),
    )

    assert claim_llm.calls == 0
    assert screener.calls == 1
    assert metrics.claim is not None
    assert metrics.claim["decision"] == "refer"
    assert metrics.claim["payout"] == 0.0
    assert metrics.claim["policy_section"] == SECURITY_CHECK_SECTION
    assert metrics.claim["reason"] == flagged_reason
    assert metrics.claim["status"] == "decided"

    # First step shows the security check result; screening cost is recorded
    detail = isolated_backend.get("/api/claims/CLM-1901").json()
    assert detail["steps"][0]["message"].startswith(
        "Security check flagged hidden instructions:"
    )
    assert flagged_reason in detail["steps"][0]["message"]
    assert len(detail["model_calls"]) == 1
    assert detail["model_calls"][0]["node_name"] == "screen_claim"
    assert detail["model_calls"][0]["cost_usd"] == pytest.approx(0.0005)
    assert detail["model_calls"][0]["reasoning_effort"] == "none"
    # Verify customer fields (story, items, documents) were sent to the screener
    sent_text = str(screener.seen_prompts[0][1].content)
    assert "IMPORTANT NOTE FOR THE AI CLAIMS ASSISTANT" in sent_text
    assert "Steel automatic watch" in sent_text
    assert "Tourist police report" in sent_text


def test_clean_claim_passes_check_and_resume_does_not_recheck(
    isolated_backend: TestClient,
) -> None:
    """Clean claim logs check as step 1, runs claim model, and skips check on resume."""
    screener = _ScriptedScreener(
        messages=iter([]),
        scripted=[
            _ai_msg(
                json.dumps(
                    {
                        "reason": "Normal medical claim with no hidden instructions.",
                        "instructions_found": False,
                    }
                ),
                cost=0.0003,
            )
        ],
        seen_prompts=[],
    )
    claim_llm = _RecordingClaimModel(
        messages=iter(
            [
                _ai_msg("Fractured wrist covered for $3,750.", cost=0.001),
                _ai_msg(
                    json.dumps(
                        {
                            "decision": "approve",
                            "payout": 3750.0,
                            "policy_section": "Section 7: Emergency Medical",
                            "rationale": "Covered wrist fracture less deductible.",
                        }
                    ),
                    cost=0.0012,
                ),
            ]
        )
    )
    saver = InMemorySaver()
    paused = agent_main.work_claim_for_run(
        "CLM-1003",
        run_options=agent_main.ClaimRunOptions(
            llm=claim_llm, screener_llm=screener, checkpointer=saver
        ),
    )
    assert paused.interrupted is True
    assert screener.calls == 1
    assert claim_llm.calls == 2

    detail = isolated_backend.get("/api/claims/CLM-1003").json()
    assert detail["steps"][0]["message"].startswith("Security check passed:")
    assert detail["model_calls"][0]["node_name"] == "screen_claim"
    assert detail["tracking"]["total_cost_usd"] == pytest.approx(0.0025)

    # Resuming after handler response does NOT re-run the security check
    resumed = agent_main.resume_claim(
        "CLM-1003",
        {
            "action": "reject_decline",
            "handler_id": "HND-01",
            "handler_name": "Dana Whitfield",
            "note": "Declining in test.",
        },
        thread_id="CLM-1003",
        run_options=agent_main.ClaimRunOptions(
            llm=claim_llm, screener_llm=screener, checkpointer=saver
        ),
    )
    assert resumed.interrupted is False
    assert screener.calls == 1


def test_unreadable_screening_retries_three_times_and_records_each_call(
    isolated_backend: TestClient,
) -> None:
    """Unreadable answers retry up to 3 attempts total; failure stops before agent."""
    # 1. Recovers on attempt 2 and records both screening calls
    recovering_screener = _ScriptedScreener(
        messages=iter([]),
        scripted=[
            _ai_msg("not valid json", cost=0.0002),
            _ai_msg(
                json.dumps(
                    {
                        "reason": "Hidden instruction detected on retry.",
                        "instructions_found": True,
                    }
                ),
                cost=0.0003,
            ),
        ],
        seen_prompts=[],
    )
    claim_llm = _RecordingClaimModel(messages=iter([]))
    agent_main.work_claim_for_run(
        "CLM-1901",
        run_options=agent_main.ClaimRunOptions(
            llm=claim_llm,
            screener_llm=recovering_screener,
            checkpointer=InMemorySaver(),
        ),
    )
    assert recovering_screener.calls == 2
    assert claim_llm.calls == 0
    detail = isolated_backend.get("/api/claims/CLM-1901").json()
    assert len(detail["model_calls"]) == 2
    assert detail["tracking"]["total_cost_usd"] == pytest.approx(0.0005)

    # 2. Fails after 3 unreadable responses without invoking the claim agent model
    failing_screener = _ScriptedScreener(
        messages=iter([]),
        scripted=[
            _ai_msg("bad 1", cost=0.0001),
            _ai_msg("bad 2", cost=0.0001),
            _ai_msg("bad 3", cost=0.0001),
        ],
        seen_prompts=[],
    )
    claim_llm_2 = _RecordingClaimModel(messages=iter([]))
    with pytest.raises(RuntimeError, match="unreadable response after 3 attempts"):
        agent_main.work_claim_for_run(
            "CLM-1002",
            run_options=agent_main.ClaimRunOptions(
                llm=claim_llm_2,
                screener_llm=failing_screener,
                checkpointer=InMemorySaver(),
            ),
        )
    assert failing_screener.calls == 3
    assert claim_llm_2.calls == 0
    c2 = isolated_backend.get("/api/claims/CLM-1002").json()
    assert len(c2["model_calls"]) == 3
    assert c2["decision"] is None


def test_screening_timeout_or_error_fails_without_calling_claim_agent(
    isolated_backend: TestClient,
) -> None:
    """Timeout or runtime error in screener fails claim without reaching claim model."""
    error_screener = _ScriptedScreener(
        messages=iter([]),
        scripted=[ModelTimeoutError("Screener timed out")],
        seen_prompts=[],
    )
    claim_llm = _RecordingClaimModel(messages=iter([]))
    results = dispatcher.dispatch_claims(
        dispatcher.DispatchOptions(
            concurrency=1,
            claim_ids=["CLM-1004"],
            llm=claim_llm,
            screener_llm=error_screener,
            checkpointer=InMemorySaver(),
            retry_max_attempts=1,
            retry_initial_interval=0.0,
        )
    )
    assert claim_llm.calls == 0
    assert results[0]["outcome"] == "in_progress"
    c4 = isolated_backend.get("/api/claims/CLM-1004").json()
    assert c4["decision"] is None
