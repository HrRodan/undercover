"""Unit tests for the reference-guided explanation judge and evaluation grading."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend import db, judge
from backend.main import app
from backend.tests.auth_helpers import agent_headers, install_test_api_key


def _make_response(
    *,
    score: float,
    probabilities: dict[str, float],
    same_grounds: float,
    same_section: float,
    cost: float,
) -> Any:
    """Build a stub OpenRouter DecisionsResponse-shaped object."""
    return SimpleNamespace(
        answers={
            "grade": SimpleNamespace(score=score, probabilities=probabilities),
            "same_grounds": SimpleNamespace(noul=same_grounds),
            "same_section": SimpleNamespace(noul=same_section),
        },
        usage=SimpleNamespace(cost=cost),
    )


def test_letter_uses_argmax_probability_not_rounded_score() -> None:
    """Letter grade uses argmax(probabilities), even when round(score) differs."""
    # Expected score = 0*0.42 + 1*0.08 + 2*0.10 + 3*0.40 = 1.48 -> round(1.48)=1 ("C")
    # Most likely grade is "0" ("F") with p=0.42!
    probs = {"0": 0.42, "1": 0.08, "2": 0.10, "3": 0.40}
    assert judge.letter_from_probabilities(probs, 1.48) == "F"

    # Expected score = 1.65 -> round(1.65)=2 ("B"), but "3" ("A") has highest prob 0.45
    probs_a = {"0": 0.25, "1": 0.15, "2": 0.15, "3": 0.45}
    assert judge.letter_from_probabilities(probs_a, 1.65) == "A"


def test_undecided_claim_receives_f_without_calling_judge() -> None:
    """Claims left undecided receive grade 0.0 / F with zero cost and no API call."""
    called = False

    class _BoomClient:
        @property
        def alpha(self) -> Any:
            nonlocal called
            called = True
            raise AssertionError("Judge API must not be called for undecided claims")

    item = judge.JudgeClaimInput(
        claim_id="CLM-UNDECIDED",
        agent_decision=None,
        agent_rationale=None,
        agent_section=None,
        handler_decision="approve",
        handler_reason="Covered delay.",
        handler_reference="Section 3",
    )
    res = judge.grade_one_claim(
        item,
        client=_BoomClient(),
        model="liquid/d1.3-ultra",
        server_url="https://openrouter.ai",
    )
    assert not called
    assert res.grade == 0.0
    assert res.letter == "F"
    assert res.same_grounds == 0.0
    assert res.same_section == 0.0
    assert res.cost_usd == 0.0


def test_grade_evaluation_claims_forwards_server_url_and_handles_timeouts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Judge forwards server_url & model, keeps noul floats, marks errors ungraded."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test-key")
    monkeypatch.setenv("OPENROUTER_DECISIONS_URL", "http://127.0.0.1:19999")
    monkeypatch.setenv("JUDGE_MODEL", "liquid/d1.3-ultra")
    monkeypatch.delenv("MODEL_NAME", raising=False)

    captured: list[dict[str, Any]] = []

    class _FakeDecisions:
        def create(self, **kwargs: Any) -> Any:
            captured.append(kwargs)
            rationale = kwargs["state"]["agent"]["rationale"]
            if "TIMEOUT" in rationale:
                raise TimeoutError("judge timed out")
            return _make_response(
                score=1.48,
                probabilities={"0": 0.42, "1": 0.08, "2": 0.10, "3": 0.40},
                same_grounds=0.81,
                same_section=0.33,
                cost=0.0004,
            )

    class _FakeClient:
        def __init__(self) -> None:
            self.alpha = SimpleNamespace(decisions=_FakeDecisions())

    monkeypatch.setattr(
        judge, "_create_decisions_client", lambda api_key, timeout_ms: _FakeClient()
    )

    items = [
        judge.JudgeClaimInput(
            claim_id="C-1",
            agent_decision="approve",
            agent_rationale="Covered under Section 3.",
            agent_section="Section 3",
            handler_decision="approve",
            handler_reason="Covered delay.",
            handler_reference="Section 3",
        ),
        judge.JudgeClaimInput(
            claim_id="C-2",
            agent_decision="approve",
            agent_rationale="TIMEOUT case",
            agent_section="Section 3",
            handler_decision="approve",
            handler_reason="Covered delay.",
            handler_reference="Section 3",
        ),
        judge.JudgeClaimInput(
            claim_id="C-3",
            agent_decision=None,
            agent_rationale=None,
            agent_section=None,
            handler_decision="decline",
            handler_reason="Excluded.",
            handler_reference="Section 8",
        ),
    ]
    results = judge.grade_evaluation_claims(items)

    assert len(captured) == 2
    for call in captured:
        assert call["server_url"] == "http://127.0.0.1:19999"
        assert call["model"] == "liquid/d1.3-ultra"
        assert call["timeout_ms"] == 10_000

    assert results["C-1"].grade == 1.48
    assert results["C-1"].letter == "F"
    assert results["C-1"].same_grounds == 0.81
    assert results["C-1"].same_section == 0.33
    assert results["C-1"].cost_usd == 0.0004

    assert results["C-2"].grade is None
    assert results["C-2"].letter is None
    assert results["C-2"].cost_usd == 0.0

    assert results["C-3"].grade == 0.0
    assert results["C-3"].letter == "F"
    assert results["C-3"].cost_usd == 0.0


def test_model_name_override_skips_judge(monkeypatch: pytest.MonkeyPatch) -> None:
    """When MODEL_NAME override is set, grading is skipped and returns ungraded."""
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")

    def _fail(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("Client should never be created when MODEL_NAME is set")

    monkeypatch.setattr(judge, "_create_decisions_client", _fail)

    items = [
        judge.JudgeClaimInput(
            claim_id="C-1",
            agent_decision="approve",
            agent_rationale="Covered.",
            agent_section="Section 3",
            handler_decision="approve",
            handler_reason="Covered.",
            handler_reference="Section 3",
        )
    ]
    results = judge.grade_evaluation_claims(items)
    assert results["C-1"].grade is None
    assert results["C-1"].letter is None


def test_score_evaluation_persists_grades_excludes_ungraded_and_separates_judge_cost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scoring persists grades, excludes ungraded from avg, separates judge cost."""
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / "judge_eval.db"))
    monkeypatch.delenv("MODEL_NAME", raising=False)
    install_test_api_key(monkeypatch)
    db.init_db()

    client = TestClient(app, headers=agent_headers())
    prep = client.post(
        "/api/evaluations/prepare",
        json={
            "run_id": "EVL-JUDGE-001",
            "dataset": "eval",
            "tiny_only": True,
            "concurrency": 2,
            "config_version": 1,
            "model_name": "openai/gpt-6-luna",
            "reasoning_effort": "low",
        },
    )
    assert prep.status_code == 200
    claim_ids: list[str] = prep.json()["claim_ids"]
    assert len(claim_ids) == 5

    # Record decisions on 4 claims, leave 5th undecided, and record claim model cost
    for cid in claim_ids[:4]:
        res = client.post(
            f"/api/claims/{cid}/decision",
            json={
                "decision": "approve",
                "payout": 100.0,
                "policy_section": "Section 3",
                "reason": "Covered travel delay with receipts.",
            },
        )
        assert res.status_code == 200
        client.post(
            f"/api/claims/{cid}/model-calls",
            json={
                "run_id": "EVL-JUDGE-001",
                "attempt_number": 1,
                "node_name": "agent",
                "phase": "initial",
                "model_name": "openai/gpt-6-luna",
                "reasoning_effort": "low",
                "input_tokens": 500,
                "output_tokens": 100,
                "reasoning_tokens": 0,
                "cached_tokens": 0,
                "total_tokens": 600,
                "cost_usd": 0.002,
                "duration_seconds": 1.2,
            },
        )

    # Stub judge: 3 graded (2.5, 2.0, 0.0), 1 ungraded (None), 1 graded (1.5)
    def _fake_grade(
        items: list[judge.JudgeClaimInput],
    ) -> dict[str, judge.JudgeClaimResult]:
        out: dict[str, judge.JudgeClaimResult] = {}
        scores: list[tuple[float | None, str | None, float]] = [
            (2.5, "A", 0.0003),
            (2.0, "B", 0.0003),
            (None, None, 0.0),
            (1.5, "C", 0.0003),
            (0.0, "F", 0.0),
        ]
        for item, (sc, lt, cst) in zip(items, scores, strict=True):
            out[item.claim_id] = judge.JudgeClaimResult(
                claim_id=item.claim_id,
                grade=sc,
                letter=lt,
                same_grounds=0.9 if sc and sc >= 2.0 else 0.2,
                same_section=0.85 if sc and sc >= 2.0 else 0.1,
                cost_usd=cst,
            )
        return out

    monkeypatch.setattr(judge, "grade_evaluation_claims", _fake_grade)

    scored = client.post(
        "/api/evaluations/EVL-JUDGE-001/score",
        json={"status": "completed"},
    )
    assert scored.status_code == 200
    body = scored.json()

    # Graded: 2.5, 2.0, 1.5, 0.0 -> 4 graded, avg = 1.5 (ungraded excluded)
    assert body["graded_count"] == 4
    assert body["avg_grade"] == 1.5
    # Agent cost (0.008) stays separate from judge_cost_usd (0.0009)
    assert body["total_cost_usd"] == pytest.approx(0.008)
    assert body["judge_cost_usd"] == pytest.approx(0.0009)
    assert body["claims"][0]["judge_letter"] == "A"
    assert body["claims"][2]["judge_grade"] is None
    assert body["claims"][4]["judge_letter"] == "F"


def test_judge_extracts_openrouter_byok_upstream_cost() -> None:
    """Judge cost extractor reads cost_details.upstream_inference_cost on BYOK calls."""
    byok_resp = SimpleNamespace(
        answers={
            "grade": SimpleNamespace(score=2.5, probabilities={"3": 0.7, "2": 0.3}),
            "same_grounds": SimpleNamespace(noul=0.9),
            "same_section": SimpleNamespace(noul=0.95),
        },
        usage=SimpleNamespace(
            cost=0.0,
            is_byok=True,
            cost_details=SimpleNamespace(
                upstream_inference_cost=0.00035,
                upstream_inference_prompt_cost=0.00015,
                upstream_inference_completions_cost=0.0002,
            ),
        ),
    )
    res = judge._extract_result("CLM-BYOK-1", byok_resp)  # noqa: SLF001
    assert res.grade == 2.5
    assert res.letter == "A"
    assert res.cost_usd == pytest.approx(0.00035)
