"""The UnderCover Improver Agent (6th part of the agent) with HITL & Auto Mode."""

import contextvars
import json
import logging
import os
import time
import uuid
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
from langchain.agents import create_agent
from langchain.agents.middleware import (
    HumanInTheLoopMiddleware,
    ModelCallLimitMiddleware,
)
from langchain.agents.middleware.human_in_the_loop import InterruptOnConfig
from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool, tool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.types import Command
from pydantic import SecretStr

from agent import dispatcher, improver_api
from agent.cancellation import RunCancellationToken
from agent.checkpointer import delete_thread, new_checkpointer
from agent.config import get_agent_config
from agent.tracing import (
    TraceSpec,
    attach_langfuse_callback,
    extract_llm_usage,
    flush_traces,
    traced_span,
)

logger = logging.getLogger(__name__)

_IMPROVER_TIMEOUT_SECONDS = 300
_IMPROVER_MAX_RETRIES = 5
_IMPROVER_THREAD_MODEL_LIMIT = 24
_IMPROVER_RUN_MODEL_LIMIT = 12
_BUDGET_POLL_INTERVAL_SECONDS = 1.5
_HTTP_CONFLICT = 409
_THREE_RUN_PLAN: tuple[str, str, str] = ("eval", "held_out", "held_out")
_ROUND_START_MESSAGE = (
    "Run one improvement round now. Follow your recipe step by step, starting by "
    "calling read_results to inspect the current configuration, scores, and "
    "evaluation-set diagnostics."
)


class RoundStoppedError(Exception):
    """Raised when an improvement round was stopped by a handler or budget cutoff."""


@dataclass(frozen=True)
class ImproverRunDeps:
    """Injectable dependencies for executing an improvement round (or tests)."""

    improver_llm: BaseChatModel | None = None
    claim_llm: BaseChatModel | None = None
    improver_checkpointer: BaseCheckpointSaver[Any] | None = None
    claim_checkpointer: BaseCheckpointSaver[Any] | None = None
    on_claim_start: Callable[[str], None] | None = None
    on_claim_finish: Callable[[str], None] | None = None


def build_improver_model() -> ChatOpenAI:
    """Build the Improver LLM (openai/gpt-6.1-terra at medium, or MODEL_NAME)."""
    cfg = get_agent_config()
    api_key = os.getenv("OPENROUTER_API_KEY", "")
    kwargs: dict[str, Any] = {
        "model": cfg.improver_model_name,
        "base_url": cfg.openrouter_base_url,
        "api_key": SecretStr(api_key) if api_key else None,
        "timeout": _IMPROVER_TIMEOUT_SECONDS,
        "max_retries": _IMPROVER_MAX_RETRIES,
        "extra_body": {"usage": {"include": True}},
        "model_kwargs": {"parallel_tool_calls": False},
    }
    if cfg.improver_reasoning_effort:
        kwargs["reasoning_effort"] = cfg.improver_reasoning_effort
    return ChatOpenAI(**kwargs)


def build_improver_system_prompt(recipe: str) -> str:
    """Build the goal-oriented system prompt describing our full Claim Agent."""
    return (
        "You improve the configuration of UnderCover's Claim Agent, a LangGraph AI "
        "agent that decides travel insurance claims.\n\n"
        "# What the Claim Agent sees and uses\n"
        "- Its configurable system instructions (which you can improve) and its "
        "configured model and reasoning effort.\n"
        "- The full contractual policy wording (policy_wording.md) and internal "
        "claims handling manual (claims_manual.md), plus deterministic rule "
        "pre-checks computed from the claim, policy, and customer history.\n"
        "- The claim record (story, itemized losses, documents), the customer's "
        "policy (plan limits, add-ons, trip dates, deductible), and the customer's "
        "previous claims history.\n"
        "- Tools: `calculate_payout` (deterministic payout calculator), `qdrant-find` "
        "(case memory search), and `ask_handler` (disabled during evaluations).\n"
        "- Output: structured `ClaimDecision` containing `decision` "
        "(approve/decline/refer), `payout`, `policy_section`, and `reason`.\n\n"
        "# What read_results gives you\n"
        "- The active configuration (`current_version`), its scores, and full "
        "evaluation-set diagnostics (`wrong_claims`, `weakest_right_claims`, "
        "`failure_patterns`, `decision_confusion`).\n"
        "- Full history of previous tests so you learn from every experiment: "
        "`earlier_rounds` (exact `candidate_diff`, eval & held-out before/after "
        "scores, `eval_claim_deltas` showing which eval claims were fixed or "
        "regressed, verdict reasons, and handler-rejected proposals with feedback), "
        "`tested_versions` (every version tried, its diff from parent, scores, "
        "and per-claim eval deltas), `recent_scoreboard_evals` (including manual "
        "Scoreboard evaluations), and `manual_rollbacks` (human overrides and why).\n\n"
        "# Strict principles\n"
        "- Follow your recipe one step at a time, making one tool call per turn.\n"
        "- Study all prior tests (`earlier_rounds`, `tested_versions`, "
        "`recent_scoreboard_evals`, `manual_rollbacks`) before proposing a change. "
        "Never repeat an already-tried or handler-rejected diff or model choice "
        "without addressing why it failed or was rolled back; build on rules that "
        "fixed claims and improved grades without causing regressions.\n"
        "- Make general, policy-grounded improvements that help across all claims. "
        "NEVER mention specific claim IDs (such as CLM-xxxx), customer names, or "
        "memorized answers in the Claim Agent's instructions.\n"
        "- Explain clearly why your proposed change should improve held-out scores.\n\n"
        "# Your recipe\n\n"
        f"{recipe.strip()}\n"
    )


@dataclass(frozen=True)
class _RoundStateUpdate:
    """Payload fields for posting a round state update."""

    status: str
    stage: str
    stage_detail: str
    add_cost: float = 0.0
    error_message: str | None = None
    pending_proposal: dict[str, Any] | None = None


@dataclass(frozen=True)
class AutoRoundSpec:
    """Parameters for running one complete Auto Mode round."""

    round_id: str
    allow_auto_recipe: bool
    handler_id: str
    handler_name: str
    deps: ImproverRunDeps
    cancel_token: RunCancellationToken | None = None


def _safe_update_state(round_id: str, update: _RoundStateUpdate) -> dict[str, Any]:
    """Post a round state update; raise RoundStoppedError on 409 conflict."""
    try:
        return improver_api.update_round_state(
            round_id,
            {
                "status": update.status,
                "stage": update.stage,
                "stage_detail": update.stage_detail,
                "add_improver_cost_usd": round(max(0.0, float(update.add_cost)), 6),
                "error_message": update.error_message,
                "pending_proposal": update.pending_proposal,
            },
        )
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == _HTTP_CONFLICT:
            raise RoundStoppedError(f"Round {round_id} was stopped.") from exc
        raise


def _make_budget_stop_checker(
    round_id: str,
    model_name: str,
    cancel_token: RunCancellationToken | None,
) -> Callable[[], bool]:
    """Create a throttled callback that stops starting new claims over budget."""
    state: dict[str, Any] = {"last_check": 0.0, "stop": False}

    def _should_stop() -> bool:
        if state["stop"]:
            return True
        if cancel_token is not None and cancel_token.is_cancelled():
            state["stop"] = True
            return True
        now = time.monotonic()
        if now - float(state["last_check"]) < _BUDGET_POLL_INTERVAL_SECONDS:
            return False
        state["last_check"] = now
        try:
            check = improver_api.check_eval_budget(round_id, model_name, 0)
            if check.get("stopped") or not check.get("allowed", True):
                state["stop"] = True
                return True
        except Exception:  # noqa: BLE001
            return False
        return False

    return _should_stop


@dataclass(frozen=True)
class _SingleEvalSpec:
    """Parameters for executing one whole-set round evaluation."""

    round_id: str
    version: int
    dataset: str
    concurrency: int
    stage: str
    step_label: str


def _run_one_round_eval(
    spec: _SingleEvalSpec,
    deps: ImproverRunDeps,
    cancel_token: RunCancellationToken | None,
) -> tuple[str, dict[str, Any]]:
    """Run one whole-set evaluation inside a fresh contextvars.Context."""
    runtime_cfg = improver_api.get_runtime_config(spec.version)
    model_name = str(runtime_cfg.get("model") or "")
    effort = str(runtime_cfg.get("reasoning_effort") or "default")
    eval_run_id = (
        f"EVL-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    )

    _safe_update_state(
        spec.round_id,
        _RoundStateUpdate(
            status="running",
            stage=spec.stage,
            stage_detail=spec.step_label,
        ),
    )

    prep = improver_api.prepare_round_evaluation(
        {
            "run_id": eval_run_id,
            "dataset": spec.dataset,
            "tiny_only": False,
            "concurrency": spec.concurrency,
            "config_version": spec.version,
            "improvement_round_id": spec.round_id,
            "is_round_eval": True,
            "model_name": model_name,
            "reasoning_effort": effort,
        }
    )
    copy_ids = [str(cid) for cid in prep.get("claim_ids", [])]
    should_stop = _make_budget_stop_checker(spec.round_id, model_name, cancel_token)
    eval_status = "completed"

    try:
        if copy_ids and not should_stop():
            dispatch_opts = dispatcher.DispatchOptions(
                concurrency=spec.concurrency,
                run_id=eval_run_id,
                is_eval=True,
                claim_ids=copy_ids,
                llm=deps.claim_llm,
                checkpointer=deps.claim_checkpointer,
                cancel_token=cancel_token,
                on_claim_start=deps.on_claim_start,
                on_claim_finish=deps.on_claim_finish,
                config_version=spec.version,
                runtime_config=runtime_cfg,
                extra_tags=(f"run:{eval_run_id}", f"round:{spec.round_id}"),
                should_stop=should_stop,
            )
            # Run inside a fresh contextvars.Context so the improver's LangGraph
            # checkpointer/runnable context never bleeds into child claim graphs.
            results = contextvars.Context().run(
                dispatcher.dispatch_claims, dispatch_opts
            )
            if should_stop() or any(r.get("outcome") == "cancelled" for r in results):
                eval_status = "stopped"
        elif should_stop():
            eval_status = "stopped"
    finally:
        if copy_ids:
            saver = deps.claim_checkpointer or new_checkpointer()
            for cid in copy_ids:
                with suppress(Exception):
                    delete_thread(cid, checkpointer=saver)
        scored = improver_api.score_round_evaluation(eval_run_id, eval_status)
    return eval_status, scored


def ensure_baseline_evaluations(
    round_record: dict[str, Any],
    deps: ImproverRunDeps,
    cancel_token: RunCancellationToken | None,
) -> bool:
    """Ensure base_version has 1 eval + 2 held_out whole-set round evals."""
    round_id = str(round_record["round_id"])
    base_version = int(round_record["base_version"])
    settings_snap = round_record["settings_snapshot"]
    concurrency = int(settings_snap.get("improver_eval_concurrency") or 25)

    cfg_detail = improver_api.get_config_version(base_version)
    eval_runs = int((cfg_detail.get("eval_scores") or {}).get("runs_counted") or 0)
    ho_runs = int((cfg_detail.get("held_out_scores") or {}).get("runs_counted") or 0)

    missing: list[str] = []
    if eval_runs < 1:
        missing.append("eval")
    for _ in range(max(0, 2 - ho_runs)):
        missing.append("held_out")
    if not missing:
        return True

    total_steps = len(missing)
    for idx, dataset in enumerate(missing, start=1):
        label = (
            f"Baseline evaluation {idx} of {total_steps} (v{base_version} on {dataset})"
        )
        status, _ = _run_one_round_eval(
            _SingleEvalSpec(
                round_id=round_id,
                version=base_version,
                dataset=dataset,
                concurrency=concurrency,
                stage="baseline",
                step_label=label,
            ),
            deps,
            cancel_token,
        )
        if status != "completed":
            return False
    return True


def _is_model_choice_allowed(model: str, reasoning_effort: str) -> bool:
    """Return True when (model, reasoning_effort) is permitted by allowed_models."""
    allowed = improver_api.get_allowed_models()
    return any(
        item.get("model") == model
        and reasoning_effort in (item.get("reasoning_efforts") or [])
        for item in allowed
    )


def _format_allowed_models_hint() -> str:
    """Format allowed models & reasoning efforts as a short hint for the improver."""
    items = improver_api.get_allowed_models()
    parts = [
        f"{m['model']} ({', '.join(m.get('reasoning_efforts') or [])})" for m in items
    ]
    return "; ".join(parts)


def _execute_candidate_evaluation(
    round_id: str,
    deps: ImproverRunDeps,
    cancel_token: RunCancellationToken | None,
) -> str:
    """Run 1 eval + 2 held_out whole-set evals on candidate and apply verdict."""
    rnd = improver_api.get_round(round_id)
    candidate_version = rnd.get("candidate_version")
    if candidate_version is None:
        return "There is no new candidate version. Call propose_change first."
    if rnd.get("kept") is not None:
        return f"Candidate v{candidate_version} was already evaluated in this round."

    runtime_cfg = improver_api.get_runtime_config(int(candidate_version))
    model_name = str(runtime_cfg.get("model") or "")
    budget = improver_api.check_eval_budget(round_id, model_name, 75)
    if budget.get("stopped"):
        raise RoundStoppedError(f"Round {round_id} was stopped.")
    if not budget.get("allowed", False):
        return str(
            budget.get("message")
            or "Refused: evaluation exceeds remaining round spending limit."
        )

    concurrency = int(rnd["settings_snapshot"].get("improver_eval_concurrency") or 25)
    for idx, dataset in enumerate(_THREE_RUN_PLAN, start=1):
        label = f"Candidate evaluation {idx} of 3 (v{candidate_version} on {dataset})"
        status, _ = _run_one_round_eval(
            _SingleEvalSpec(
                round_id=round_id,
                version=int(candidate_version),
                dataset=dataset,
                concurrency=concurrency,
                stage="evaluating",
                step_label=label,
            ),
            deps,
            cancel_token,
        )
        if status != "completed":
            stop_msg = (
                "Stopped: round spending limit reached or handler stopped "
                "candidate evaluation."
            )
            with suppress(Exception):
                improver_api.stop_round_internal(round_id, stop_msg)
            raise RoundStoppedError(stop_msg)

    verdict = improver_api.apply_verdict(round_id)
    label = "Kept" if verdict["kept"] else "Rolled back"
    summary = {
        "held_out_before": verdict.get("held_out_before"),
        "held_out_after": verdict.get("held_out_after"),
        "evaluation_after": verdict.get("eval_after"),
    }
    return (
        f"{label} version {verdict['candidate_version']}: {verdict['why']}. "
        f"Version {verdict['active_version']} is now the current version.\n"
        f"{json.dumps(summary, indent=2)}"
    )


def _build_improver_tools(
    round_id: str,
    deps: ImproverRunDeps,
    cancel_token: RunCancellationToken | None,
) -> list[BaseTool]:
    """Create the 4 lab tools bound to round_id for the Improver Agent."""

    @tool
    def read_results() -> str:
        """Read config, scores, eval failures, prior test diffs/deltas, and budget."""
        ctx = improver_api.get_optimizer_context(round_id)
        return json.dumps(ctx, indent=2, default=str)

    @tool(parse_docstring=True)
    def propose_change(
        instructions: str,
        model: str,
        reasoning_effort: str,
        reason: str,
    ) -> str:
        """Propose a new Claim Agent config; reviewed by a handler before saving.

        Args:
            instructions: The claim agent's complete updated system instructions.
            model: One of the allowed models from models_allowed.
            reasoning_effort: A reasoning effort allowed for that model.
            reason: Why this change should improve held-out scores.
        """
        _ = (instructions, reason)
        if not _is_model_choice_allowed(model, reasoning_effort):
            return (
                f"{model} at {reasoning_effort} isn't allowed. "
                f"Choose from the models allowed: {_format_allowed_models_hint()}."
            )
        rnd = improver_api.get_round(round_id)
        version = rnd.get("candidate_version")
        return f"Saved as version {version}. Run run_evaluation next."

    @tool
    def run_evaluation() -> str:
        """Run candidate once on eval and twice on held_out, then keep or roll back."""
        return _execute_candidate_evaluation(round_id, deps, cancel_token)

    @tool(parse_docstring=True)
    def propose_recipe(recipe: str, reason: str) -> str:
        """Propose an updated Improver recipe; reviewed by a handler before saving.

        Args:
            recipe: The complete updated recipe text.
            reason: What this round showed and why the new recipe should help.
        """
        _ = (recipe, reason)
        rnd = improver_api.get_round(round_id)
        new_ver = rnd.get("new_recipe_version") or rnd.get("recipe_version")
        return f"Saved as recipe version {new_ver}."

    return [read_results, propose_change, run_evaluation, propose_recipe]


def _should_interrupt_config_change(req: Any) -> bool:
    """Pause for handler approval only when proposed (model, effort) is allowed."""
    args = req.tool_call.get("args") or {}
    model = str(args.get("model") or "")
    effort = str(args.get("reasoning_effort") or "")
    return _is_model_choice_allowed(model, effort)


def build_improver_agent(
    round_id: str,
    recipe_text: str,
    deps: ImproverRunDeps,
    cancel_token: RunCancellationToken | None = None,
) -> Any:
    """Compile the LangChain Improver Agent with HITL middleware and checkpointer."""
    llm = deps.improver_llm or build_improver_model()
    saver = deps.improver_checkpointer or new_checkpointer()
    tools = _build_improver_tools(round_id, deps, cancel_token)
    approval = HumanInTheLoopMiddleware(
        interrupt_on={
            "propose_change": InterruptOnConfig(
                allowed_decisions=["approve", "reject"],
                when=_should_interrupt_config_change,
            ),
            "propose_recipe": InterruptOnConfig(
                allowed_decisions=["approve", "reject"],
            ),
        }
    )
    limiter = ModelCallLimitMiddleware(
        thread_limit=_IMPROVER_THREAD_MODEL_LIMIT,
        run_limit=_IMPROVER_RUN_MODEL_LIMIT,
        exit_behavior="end",
    )
    middlewares: list[Any] = [limiter, approval]
    return create_agent(
        model=llm,
        tools=tools,
        system_prompt=build_improver_system_prompt(recipe_text),
        middleware=middlewares,
        checkpointer=saver,
        name="undercover_improver",
    )


def _extract_interrupt_proposal(result: dict[str, Any]) -> dict[str, Any] | None:
    """Extract a PendingProposalInput dict from an HITL __interrupt__ payload."""
    interrupts = result.get("__interrupt__")
    if not interrupts:
        return None
    raw_val = getattr(interrupts[0], "value", interrupts[0])
    if not isinstance(raw_val, dict):
        return None
    actions = raw_val.get("action_requests") or []
    if not actions:
        return None
    req = actions[0]
    name = str(req.get("name") or "")
    args = req.get("args") or {}
    tool_call_id = str(req.get("id") or "")
    if name == "propose_change":
        return {
            "kind": "config",
            "tool_call_id": tool_call_id,
            "proposed_model": str(args.get("model") or ""),
            "proposed_reasoning_effort": str(args.get("reasoning_effort") or ""),
            "proposed_text": str(args.get("instructions") or ""),
            "reason": str(args.get("reason") or ""),
        }
    if name == "propose_recipe":
        return {
            "kind": "recipe",
            "tool_call_id": tool_call_id,
            "proposed_model": None,
            "proposed_reasoning_effort": None,
            "proposed_text": str(args.get("recipe") or ""),
            "reason": str(args.get("reason") or ""),
        }
    return None


def _invoke_improver_stretch(
    agent_graph: Any,
    round_record: dict[str, Any],
    invoke_input: Any,
) -> tuple[dict[str, Any], float]:
    """Run one traced stretch of the Improver Agent and return (result, added_cost)."""
    round_id = str(round_record["round_id"])
    thread_id = str(round_record["thread_id"])
    run_cfg: RunnableConfig = {"configurable": {"thread_id": thread_id}}
    prior_state = agent_graph.get_state(run_cfg)
    prior_msgs = (
        list(prior_state.values.get("messages") or [])
        if prior_state and isinstance(prior_state.values, dict)
        else []
    )
    prior_cost = float(extract_llm_usage(prior_msgs)["llm_cost"])

    spec = TraceSpec(
        name=f"improver-round: {round_id}",
        as_type="agent",
        session_id=f"round-{round_id}",
        user_id=str(round_record.get("started_by") or "improver"),
        tags=["undercover", "improver", f"round:{round_id}"],
        metadata={
            "round_id": round_id,
            "round_number": round_record.get("round_number"),
            "mode": round_record.get("mode"),
        },
        trace_name=f"improver-round: {round_id}",
    )
    attach_langfuse_callback(run_cfg)
    with traced_span(spec):
        result: dict[str, Any] = agent_graph.invoke(
            invoke_input, run_cfg, durability="sync"
        )
    flush_traces()

    new_msgs = list(result.get("messages") or [])
    new_cost = float(extract_llm_usage(new_msgs)["llm_cost"])
    delta_cost = round(max(0.0, new_cost - prior_cost), 6)
    return result, delta_cost


def _recipe_text_for_round(round_record: dict[str, Any]) -> str:
    """Resolve the recipe markdown text for an improvement round."""
    rec = improver_api.get_current_recipe()
    _ = round_record
    return str(rec.get("content") or "")


def execute_interactive_stretch(
    round_id: str,
    invoke_input: Any,
    *,
    run_baseline: bool,
    deps: ImproverRunDeps,
    cancel_token: RunCancellationToken | None = None,
) -> dict[str, Any]:
    """Execute one stretch of an interactive round until HITL pause or completion."""
    rnd = improver_api.get_round(round_id)
    try:
        if run_baseline:
            ok = ensure_baseline_evaluations(rnd, deps, cancel_token)
            if not ok:
                raise RoundStoppedError("Baseline evaluation was stopped.")

        _safe_update_state(
            round_id,
            _RoundStateUpdate(
                status="running",
                stage="analyzing",
                stage_detail="Improver analyzing scores and evaluation failures",
            ),
        )
        recipe_text = _recipe_text_for_round(rnd)
        graph = build_improver_agent(round_id, recipe_text, deps, cancel_token)
        result, added_cost = _invoke_improver_stretch(graph, rnd, invoke_input)
        proposal = _extract_interrupt_proposal(result)

        if proposal is not None:
            stage = (
                "waiting_config_approval"
                if proposal["kind"] == "config"
                else "waiting_recipe_approval"
            )
            detail = (
                "Waiting for senior handler approval on proposed Claim Agent config"
                if proposal["kind"] == "config"
                else "Waiting for senior handler approval on proposed Improver recipe"
            )
            return _safe_update_state(
                round_id,
                _RoundStateUpdate(
                    status="waiting_approval",
                    stage=stage,
                    stage_detail=detail,
                    add_cost=added_cost,
                    pending_proposal=proposal,
                ),
            )

        return _safe_update_state(
            round_id,
            _RoundStateUpdate(
                status="completed",
                stage="completed",
                stage_detail="Improvement round completed",
                add_cost=added_cost,
            ),
        )
    except RoundStoppedError as exc:
        logger.info("Improvement round %s stopped: %s", round_id, exc)
        return improver_api.get_round(round_id)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Improvement round %s failed", round_id)
        with suppress(Exception):
            return _safe_update_state(
                round_id,
                _RoundStateUpdate(
                    status="failed",
                    stage="failed",
                    stage_detail=f"Round failed: {exc}",
                    error_message=str(exc),
                ),
            )
        return improver_api.get_round(round_id)


def run_auto_round(spec: AutoRoundSpec) -> dict[str, Any]:
    """Run one complete Auto Mode round, auto-approving valid interrupts with diffs."""
    round_id = spec.round_id
    rnd = improver_api.get_round(round_id)
    auto_actor = f"Auto (started by {spec.handler_name})"
    try:
        if not ensure_baseline_evaluations(rnd, spec.deps, spec.cancel_token):
            raise RoundStoppedError("Baseline evaluation stopped.")

        _safe_update_state(
            round_id,
            _RoundStateUpdate(
                status="running",
                stage="analyzing",
                stage_detail="Auto Mode: Improver analyzing evaluation failures",
            ),
        )
        recipe_text = _recipe_text_for_round(rnd)
        graph = build_improver_agent(
            round_id, recipe_text, spec.deps, spec.cancel_token
        )
        next_input: Any = {
            "messages": [{"role": "user", "content": _ROUND_START_MESSAGE}]
        }

        for _ in range(8):
            if spec.cancel_token is not None and spec.cancel_token.is_cancelled():
                raise RoundStoppedError("Auto Mode stopped by handler.")
            result, added_cost = _invoke_improver_stretch(graph, rnd, next_input)
            proposal = _extract_interrupt_proposal(result)
            if proposal is None:
                return _safe_update_state(
                    round_id,
                    _RoundStateUpdate(
                        status="completed",
                        stage="completed",
                        stage_detail="Auto Mode round completed",
                        add_cost=added_cost,
                    ),
                )

            updated = _safe_update_state(
                round_id,
                _RoundStateUpdate(
                    status="waiting_approval",
                    stage=(
                        "waiting_config_approval"
                        if proposal["kind"] == "config"
                        else "waiting_recipe_approval"
                    ),
                    stage_detail=f"Auto Mode reviewing {proposal['kind']} proposal",
                    add_cost=added_cost,
                    pending_proposal=proposal,
                ),
            )
            pending = updated.get("pending_proposal")
            if not pending:
                raise RoundStoppedError("Missing pending proposal record.")
            prop_id = int(pending["id"])

            approve = proposal["kind"] == "config" or spec.allow_auto_recipe
            if approve:
                improver_api.decide_proposal(
                    round_id,
                    prop_id,
                    {
                        "decision": "approve",
                        "handler_id": spec.handler_id,
                        "handler_name": auto_actor,
                        "note": "Approved automatically in Auto Mode.",
                    },
                )
                next_input = Command(resume={"decisions": [{"type": "approve"}]})
            else:
                reason = "Auto Mode is configured not to auto-approve recipe updates."
                improver_api.decide_proposal(
                    round_id,
                    prop_id,
                    {
                        "decision": "reject",
                        "handler_id": spec.handler_id,
                        "handler_name": auto_actor,
                        "note": reason,
                    },
                )
                next_input = Command(
                    resume={"decisions": [{"type": "reject", "message": reason}]}
                )

        return _safe_update_state(
            round_id,
            _RoundStateUpdate(
                status="completed",
                stage="completed",
                stage_detail="Auto Mode round reached max proposal turns",
            ),
        )
    except RoundStoppedError:
        return improver_api.get_round(round_id)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Auto Mode round %s failed", round_id)
        with suppress(Exception):
            return _safe_update_state(
                round_id,
                _RoundStateUpdate(
                    status="failed",
                    stage="failed",
                    stage_detail=f"Auto round failed: {exc}",
                    error_message=str(exc),
                ),
            )
        return improver_api.get_round(round_id)
