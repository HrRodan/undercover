"""Reference-guided explanation judge via OpenRouter Decisions (liquid/d1.3-ultra)."""

import logging
import os
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from openrouter import OpenRouter
from openrouter.utils import BackoffStrategy, RetryConfig

from backend.config import get_backend_config

logger = logging.getLogger(__name__)

RUBRIC: dict[str, str] = {
    "F": (
        "different grounds from the handler's reason, "
        "or it contradicts the handler's reason"
    ),
    "C": (
        "partly the same as the handler's reason: one of the handler's grounds "
        "or the section is missing, or it adds a ground the handler did not give"
    ),
    "B": (
        "the same grounds and the same section of the policy wording "
        "as the handler's reason"
    ),
    "A": (
        "the same grounds and section as the handler's reason, and clearly "
        "better expressed: clearer for the customer, with the section and the "
        "figures, shorter, and no jargon"
    ),
}
GRADES: list[str] = list(RUBRIC)

JUDGE_QUESTIONS: dict[str, Any] = {
    "grade": {
        "type": "score",
        "instructions": (
            "An expert claims handler decided a travel insurance claim and gave "
            "`handler.reason`, resting on `handler.reference`. Grade how well "
            "`agent.rationale` explains the same decision."
        ),
        "criteria": [f"{letter}: {text}" for letter, text in RUBRIC.items()],
    },
    "same_grounds": {
        "type": "noul",
        "instructions": (
            "`agent.rationale` gives the same main grounds for the decision "
            "as `handler.reason`"
        ),
    },
    "same_section": {
        "type": "noul",
        "instructions": (
            "`agent.rationale` refers to the same section of the policy wording "
            "as `handler.reference`"
        ),
    },
}

_VALID_DECISIONS = frozenset({"approve", "decline", "refer"})
_DEFAULT_TIMEOUT_MS = 10_000
_DEFAULT_MAX_WORKERS = 10
_NO_RETRY = RetryConfig(
    strategy="none",
    backoff=BackoffStrategy(1, 1, 1, 1),
    retry_connection_errors=False,
)


@dataclass(frozen=True)
class JudgeClaimInput:
    """Inputs needed to grade one claim agent explanation against the handler key."""

    claim_id: str
    agent_decision: str | None
    agent_rationale: str | None
    agent_section: str | None
    handler_decision: str
    handler_reason: str
    handler_reference: str


@dataclass(frozen=True)
class JudgeClaimResult:
    """Result of grading one claim rationale; None fields indicate ungraded."""

    claim_id: str
    grade: float | None
    letter: str | None
    same_grounds: float | None
    same_section: float | None
    cost_usd: float


def _ungraded(claim_id: str) -> JudgeClaimResult:
    """Return an ungraded result excluded from average grade."""
    return JudgeClaimResult(
        claim_id=claim_id,
        grade=None,
        letter=None,
        same_grounds=None,
        same_section=None,
        cost_usd=0.0,
    )


def _undecided_f(claim_id: str) -> JudgeClaimResult:
    """Return an automatic F grade (0.0) for claims the agent left undecided."""
    return JudgeClaimResult(
        claim_id=claim_id,
        grade=0.0,
        letter="F",
        same_grounds=0.0,
        same_section=0.0,
        cost_usd=0.0,
    )


def _is_local_url(server_url: str) -> bool:
    """Return True when server_url targets a local stub service."""
    host = (urlparse(server_url).hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "::1")


def letter_from_probabilities(
    probabilities: Mapping[str, float] | None, fallback_score: float
) -> str:
    """Return the argmax rubric letter from probabilities (never round(score))."""
    if probabilities:
        best_key = max(probabilities, key=lambda key: float(probabilities[key]))
        try:
            index = int(best_key)
        except ValueError:
            index = max(0, min(len(GRADES) - 1, round(fallback_score)))
        else:
            index = max(0, min(len(GRADES) - 1, index))
        return GRADES[index]
    index = max(0, min(len(GRADES) - 1, round(fallback_score)))
    return GRADES[index]


def _float_or_zero(value: Any) -> float:
    """Safely coerce a cost value to a non-negative float."""
    try:
        return max(0.0, float(value or 0.0))
    except (TypeError, ValueError):
        return 0.0


def _extract_usage_cost(usage: Any) -> float:
    """Extract true USD cost from OpenRouter usage, including BYOK upstream cost."""
    if usage is None:
        return 0.0
    if isinstance(usage, Mapping):
        openrouter_cost = _float_or_zero(usage.get("cost"))
        is_byok = bool(usage.get("is_byok"))
        details = usage.get("cost_details")
    else:
        openrouter_cost = _float_or_zero(getattr(usage, "cost", None))
        is_byok = bool(getattr(usage, "is_byok", False))
        details = getattr(usage, "cost_details", None)

    upstream_cost = 0.0
    if isinstance(details, Mapping):
        upstream_cost = _float_or_zero(details.get("upstream_inference_cost"))
        if upstream_cost <= 0.0:
            upstream_cost = _float_or_zero(
                details.get("upstream_inference_prompt_cost")
            ) + _float_or_zero(details.get("upstream_inference_completions_cost"))
    elif details is not None:
        upstream_cost = _float_or_zero(
            getattr(details, "upstream_inference_cost", None)
        )
        if upstream_cost <= 0.0:
            upstream_cost = _float_or_zero(
                getattr(details, "upstream_inference_prompt_cost", None)
            ) + _float_or_zero(
                getattr(details, "upstream_inference_completions_cost", None)
            )

    if is_byok:
        return openrouter_cost + upstream_cost
    if openrouter_cost > 0.0:
        return openrouter_cost
    return upstream_cost


def _extract_result(claim_id: str, response: Any) -> JudgeClaimResult:
    """Parse an OpenRouter DecisionsResponse into a JudgeClaimResult."""
    answers = getattr(response, "answers", None)
    if not isinstance(answers, Mapping):
        return _ungraded(claim_id)
    grade_ans = answers.get("grade")
    grounds_ans = answers.get("same_grounds")
    section_ans = answers.get("same_section")
    score = getattr(grade_ans, "score", None)
    if score is None:
        return _ungraded(claim_id)
    score_val = round(float(score), 4)
    probs = getattr(grade_ans, "probabilities", None)
    letter = letter_from_probabilities(probs, score_val)
    same_grounds_raw = getattr(grounds_ans, "noul", None)
    same_section_raw = getattr(section_ans, "noul", None)
    usage = getattr(response, "usage", None)
    cost_val = _extract_usage_cost(usage)
    return JudgeClaimResult(
        claim_id=claim_id,
        grade=score_val,
        letter=letter,
        same_grounds=(
            round(float(same_grounds_raw), 4) if same_grounds_raw is not None else None
        ),
        same_section=(
            round(float(same_section_raw), 4) if same_section_raw is not None else None
        ),
        cost_usd=round(cost_val, 6),
    )


def grade_one_claim(
    item: JudgeClaimInput,
    *,
    client: Any,
    model: str,
    server_url: str,
    timeout_ms: int = _DEFAULT_TIMEOUT_MS,
) -> JudgeClaimResult:
    """Grade one rationale; returns F for undecided claims or ungraded on error."""
    if item.agent_decision not in _VALID_DECISIONS:
        return _undecided_f(item.claim_id)

    state: dict[str, Any] = {
        "handler": {
            "decision": item.handler_decision,
            "reason": item.handler_reason,
            "reference": item.handler_reference,
        },
        "agent": {
            "decision": item.agent_decision,
            "rationale": item.agent_rationale or "",
            "section": item.agent_section or "",
        },
    }
    try:
        response = client.alpha.decisions.create(
            model=model,
            state=state,
            questions=JUDGE_QUESTIONS,
            server_url=server_url,
            timeout_ms=timeout_ms,
            retries=_NO_RETRY,
        )
        return _extract_result(item.claim_id, response)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Judge call failed for %s: %s", item.claim_id, exc)
        return _ungraded(item.claim_id)


def _create_decisions_client(api_key: str, timeout_ms: int) -> Any:
    """Build an OpenRouter SDK client configured for Decisions calls."""
    return OpenRouter(api_key=api_key, timeout_ms=timeout_ms)


def grade_evaluation_claims(
    items: list[JudgeClaimInput],
    *,
    max_workers: int = _DEFAULT_MAX_WORKERS,
    timeout_ms: int = _DEFAULT_TIMEOUT_MS,
) -> dict[str, JudgeClaimResult]:
    """Grade all claims in an evaluation concurrently with a per-call timeout."""
    if not items:
        return {}

    cfg = get_backend_config()
    if cfg.model_name_override:
        return {item.claim_id: _ungraded(item.claim_id) for item in items}

    if (
        os.getenv("PYTEST_CURRENT_TEST")
        and not _is_local_url(cfg.openrouter_decisions_url)
        and not os.getenv("UNDERCOVER_ALLOW_LIVE_JUDGE")
    ):
        return {item.claim_id: _ungraded(item.claim_id) for item in items}

    api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        if _is_local_url(cfg.openrouter_decisions_url):
            api_key = "stub-openrouter-key"
        else:
            logger.info("Skipping explanation judge: OPENROUTER_API_KEY is not set.")
            return {item.claim_id: _ungraded(item.claim_id) for item in items}

    results: dict[str, JudgeClaimResult] = {}
    to_call: list[JudgeClaimInput] = []
    for item in items:
        if item.agent_decision not in _VALID_DECISIONS:
            results[item.claim_id] = _undecided_f(item.claim_id)
        else:
            to_call.append(item)

    if not to_call:
        return results

    client = _create_decisions_client(api_key=api_key, timeout_ms=timeout_ms)
    worker_count = max(1, min(max_workers, len(to_call)))
    with ThreadPoolExecutor(max_workers=worker_count) as pool:
        futures = [
            pool.submit(
                grade_one_claim,
                item,
                client=client,
                model=cfg.judge_model,
                server_url=cfg.openrouter_decisions_url,
                timeout_ms=timeout_ms,
            )
            for item in to_call
        ]
        for fut in futures:
            res = fut.result()
            results[res.claim_id] = res
    return results
