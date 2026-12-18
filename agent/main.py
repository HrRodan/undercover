"""Entry points for the durable LangGraph UnderCover Claim Agent."""

import os
import time
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx
from langchain_core.exceptions import ModelRateLimitError, ModelTimeoutError
from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import RunnableConfig
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from pydantic import SecretStr

from agent.cancellation import ClaimCancelledError, get_cancel_token
from agent.checkpointer import delete_thread, new_checkpointer
from agent.config import get_agent_config
from agent.graph import (
    ClaimDecision,
    RunTelemetryContext,
    build_claim_graph,
    fetch_claim_system_prompt,
)
from agent.screening import PassingScreenerStub
from agent.tools import (
    CLAIM_GRAPH_TOOLS,
    HTTP_CONFLICT,
    MAX_ATTEMPTS_BEFORE_HANDLER,
    ask_handler,
    backend,
    calculate_payout,
    get_backend_client,
    qdrant_find,
)
from agent.tracing import (
    TraceSpec,
    attach_langfuse_callback,
    extract_llm_usage,
    flush_traces,
    traced_span,
)

__all__ = [
    "CLAIM_GRAPH_TOOLS",
    "HTTP_CONFLICT",
    "MAX_ATTEMPTS_BEFORE_HANDLER",
    "ClaimDecision",
    "ClaimRunMetrics",
    "ClaimRunOptions",
    "ClaimTraceOptions",
    "ask_handler",
    "backend",
    "build_claim_graph",
    "calculate_payout",
    "fetch_claim_system_prompt",
    "fetch_instructions",
    "fetch_runtime_config",
    "model",
    "qdrant_find",
    "recover_claim",
    "resume_claim",
    "run",
    "run_claim_with_metrics",
    "screener_model",
    "work_claim_for_run",
]


@dataclass(frozen=True)
class ClaimTraceOptions:
    """Tracing options for a claim agent invocation or resume."""

    session_id: str | None = None
    user_id: str | None = None
    tags: list[str] = field(default_factory=list)
    extra_metadata: dict[str, Any] = field(default_factory=dict)
    is_nested: bool = False
    flush: bool = False
    run_id: str | None = None


@dataclass(frozen=True)
class ClaimRunMetrics:
    """Structured output, interrupt info, and telemetry from one graph invocation."""

    reply: str
    usage: dict[str, Any]
    tool_names: list[str]
    latency_seconds: float
    claim: dict[str, Any] | None
    retrieved_memory: str = ""
    interrupted: bool = False
    interrupt_payload: dict[str, Any] | None = None


def claim_session_id(claim_id: str, thread_id: str) -> str:
    """Build a deterministic Langfuse session ID shared across pause and resume."""
    return f"claim-{claim_id}-{thread_id}"


def fetch_instructions() -> str:
    """Fetch the read-only system prompt for the UnderCover Claim Agent."""
    with get_backend_client() as client:
        response = client.get("/api/instructions")
    response.raise_for_status()
    payload = response.json()
    return str(payload.get("claim_instructions") or payload["instructions"])


def fetch_runtime_config(version: int | None = None) -> dict[str, Any]:
    """Fetch score-free runtime configuration for the active or given version."""
    cfg = get_agent_config()
    path = (
        "/api/agent/config/active"
        if version is None
        else f"/api/agent/config/{version}"
    )
    with get_backend_client() as client:
        response = client.get(path)
        if response.is_success:
            data: dict[str, Any] = response.json()
            return data
    return {
        "version": version or 1,
        "instructions": fetch_instructions(),
        "model": cfg.claim_model_name,
        "reasoning_effort": cfg.claim_reasoning_effort or "default",
    }


def model(
    reasoning_effort: str | None = None,
    http_client: httpx.Client | None = None,
    model_name: str | None = None,
) -> ChatOpenAI:
    """Return the configured OpenRouter ChatOpenAI model for the Claim Agent."""
    cfg = get_agent_config()
    raw_effort = (
        reasoning_effort if reasoning_effort is not None else cfg.claim_reasoning_effort
    )
    effort = None if raw_effort in (None, "", "default") else raw_effort
    return ChatOpenAI(
        model=model_name or cfg.claim_model_name,
        base_url=cfg.openrouter_base_url,
        api_key=SecretStr(os.environ.get("OPENROUTER_API_KEY", "missing-key")),
        reasoning_effort=effort,
        timeout=cfg.model_timeout_seconds,
        max_retries=cfg.model_max_retries,
        http_client=http_client,
        extra_body={"usage": {"include": True}},
    )


def screener_model(http_client: httpx.Client | None = None) -> ChatOpenAI:
    """Return the fixed OpenRouter model for the prompt-injection security check."""
    cfg = get_agent_config()
    return ChatOpenAI(
        model=cfg.screener_model_name,
        base_url=cfg.openrouter_base_url,
        api_key=SecretStr(os.environ.get("OPENROUTER_API_KEY", "missing-key")),
        reasoning_effort=cfg.screener_reasoning_effort,
        timeout=cfg.model_timeout_seconds,
        max_retries=cfg.model_max_retries,
        http_client=http_client,
        extra_body={"usage": {"include": True}},
    )


def _collect_retrieved_memory(messages: list[Any]) -> str:
    """Concatenate all text returned by qdrant-find tool messages."""
    chunks: list[str] = []
    for msg in messages:
        if getattr(msg, "type", None) == "tool" and (
            getattr(msg, "name", None) == "qdrant-find"
        ):
            chunks.append(str(getattr(msg, "content", "")))
    return "\n".join(chunks)


def _fetch_claim_snapshot(claim_id: str) -> dict[str, Any] | None:
    """Fetch the current claim snapshot from the backend, or None on error."""
    with get_backend_client() as client:
        res = client.get(f"/api/claims/{claim_id}")
        if res.is_error:
            return None
        data: dict[str, Any] = res.json()
        return data


def _extract_interrupt_payload(result: dict[str, Any]) -> dict[str, Any] | None:
    """Extract the JSON payload from LangGraph's __interrupt__ result key."""
    interrupts = result.get("__interrupt__")
    if not interrupts:
        return None
    first = interrupts[0]
    value = getattr(first, "value", first)
    return dict(value) if isinstance(value, dict) else {"value": value}


def _format_reply(
    claim_id: str,
    result: dict[str, Any],
    snapshot: dict[str, Any] | None,
    interrupt_payload: dict[str, Any] | None,
) -> str:
    """Format a concise one-line summary for logs, CLI output, and evals."""
    if interrupt_payload is not None:
        kind = str(interrupt_payload.get("kind", "approval"))
        if kind == "question":
            return f"{claim_id}: waiting for handler answer in Inbox."
        payout_val = float(interrupt_payload.get("payout", 0.0))
        return f"{claim_id}: approve (${payout_val:,.2f}); awaiting handler approval."
    decision = str(
        (snapshot or {}).get("decision") or result.get("decision") or "undecided"
    )
    payout_val = float((snapshot or {}).get("payout") or result.get("payout") or 0.0)
    return f"{claim_id}: {decision} (${payout_val:,.2f})"


def _build_trace_spec(
    claim_id: str,
    thread_id: str,
    phase: str,
    options: ClaimTraceOptions,
    runtime_config: dict[str, Any] | None = None,
) -> TraceSpec:
    """Construct a Langfuse TraceSpec grouping all work for one claim session."""
    cfg = get_agent_config()
    model_label = str((runtime_config or {}).get("model") or cfg.claim_model_name)
    effort_label = str(
        (runtime_config or {}).get("reasoning_effort")
        or cfg.claim_reasoning_effort
        or "default"
    )
    config_ver = int((runtime_config or {}).get("version") or 1)
    tags = [
        "undercover",
        "claim-agent",
        phase,
        model_label,
        f"reasoning:{effort_label}",
        f"v{config_ver}",
        *options.tags,
    ]
    if options.run_id and options.run_id not in tags:
        tags.append(options.run_id)
    metadata: dict[str, Any] = {
        "claim_id": claim_id,
        "thread_id": thread_id,
        "phase": phase,
        "model": model_label,
        "reasoning_effort": effort_label,
        "config_version": config_ver,
        **options.extra_metadata,
    }
    if options.run_id:
        metadata["run_id"] = options.run_id
    return TraceSpec(
        name=f"claim-agent ({phase}): {claim_id}",
        as_type="agent",
        session_id=options.session_id or claim_session_id(claim_id, thread_id),
        user_id=options.user_id,
        tags=tags,
        metadata=metadata,
        trace_name=None if options.is_nested else f"claim-handling: {claim_id}",
        input_data={"claim_id": claim_id, "thread_id": thread_id, "phase": phase},
    )


@dataclass(frozen=True)
class ClaimRunOptions:
    """Optional runtime overrides for a claim graph invocation or resume."""

    llm: BaseChatModel | None = None
    screener_llm: BaseChatModel | None = None
    checkpointer: BaseCheckpointSaver[Any] | None = None
    parent_config: RunnableConfig | None = None
    trace_options: ClaimTraceOptions | None = None
    run_id: str | None = None
    is_eval: bool = False
    config_version: int | None = None
    runtime_config: dict[str, Any] | None = None
    system_prompt: str | None = None


def _current_attempt_number(claim_id: str) -> int:
    """Resolve the active 1-based attempt number from the backend claim record."""
    snapshot = _fetch_claim_snapshot(claim_id)
    if snapshot is None:
        return 1
    return max(1, int(snapshot.get("attempts") or 0) + 1)


def _record_work_segment(
    claim_id: str,
    telemetry_ctx: RunTelemetryContext,
    outcome: str,
    started_at: str,
    duration_seconds: float,
) -> None:
    """Persist one active agent execution segment excluding human wait time."""
    finished_at = datetime.now(UTC).isoformat()
    with suppress(Exception), get_backend_client() as client:
        client.post(
            f"/api/claims/{claim_id}/work-segments",
            json={
                "run_id": telemetry_ctx.run_id,
                "attempt_number": telemetry_ctx.attempt_number,
                "phase": telemetry_ctx.phase,
                "outcome": outcome,
                "started_at": started_at,
                "finished_at": finished_at,
                "duration_seconds": round(max(0.0, duration_seconds), 3),
                "model_calls_count": telemetry_ctx.model_calls_count,
                "tool_calls_count": telemetry_ctx.tool_calls_count,
                "cost_usd": round(telemetry_ctx.total_cost_usd, 6),
                "total_tokens": telemetry_ctx.total_tokens,
            },
        )


def _resolve_post_invoke_snapshot(
    claim_id: str, opts: ClaimRunOptions, result: dict[str, Any]
) -> dict[str, Any] | None:
    """Build lightweight eval snapshot from graph output or fetch operational claim."""
    if opts.is_eval and result.get("decision"):
        return {
            "claim_id": claim_id,
            "status": (
                "waiting_for_sign_off" if result.get("needs_sign_off") else "decided"
            ),
            "decision": result.get("decision"),
            "payout": result.get("payout", 0.0),
        }
    return _fetch_claim_snapshot(claim_id)


def _classify_error_outcome(exc: Exception) -> str:
    """Map an invocation exception to a work-segment outcome label."""
    if isinstance(exc, ClaimCancelledError):
        return "cancelled"
    if isinstance(exc, (ModelRateLimitError, ModelTimeoutError)):
        return "rate_limited"
    return "failed"


def _resolve_active_models(
    opts: ClaimRunOptions,
    timeout_seconds: int,
    runtime_config: dict[str, Any],
) -> tuple[BaseChatModel, BaseChatModel, httpx.Client | None]:
    """Return (claim_llm, screener_llm, managed_http_client) bound to cancel_token."""
    if opts.llm is not None:
        active_screener = opts.screener_llm or PassingScreenerStub(messages=iter([]))
        return opts.llm, active_screener, None
    managed_client = httpx.Client(timeout=timeout_seconds)
    cancel_token = get_cancel_token()
    if cancel_token is not None:
        cancel_token.register_client(managed_client)
    claim_llm = model(
        reasoning_effort=str(runtime_config.get("reasoning_effort") or "default"),
        http_client=managed_client,
        model_name=str(runtime_config.get("model") or ""),
    )
    active_screener = opts.screener_llm or screener_model(http_client=managed_client)
    return claim_llm, active_screener, managed_client


def _resolve_trace_options(
    opts: ClaimRunOptions,
) -> tuple[ClaimTraceOptions, str | None]:
    """Merge run_id from ClaimRunOptions and ClaimTraceOptions consistently."""
    base = opts.trace_options or ClaimTraceOptions(
        is_nested=opts.parent_config is not None
    )
    effective_run_id = opts.run_id if opts.run_id is not None else base.run_id
    if base.run_id == effective_run_id:
        return base, effective_run_id
    return (
        ClaimTraceOptions(
            session_id=base.session_id,
            user_id=base.user_id,
            tags=list(base.tags),
            extra_metadata=dict(base.extra_metadata),
            is_nested=base.is_nested,
            flush=base.flush,
            run_id=effective_run_id,
        ),
        effective_run_id,
    )


def _invoke_claim_graph(
    claim_id: str,
    thread_id: str,
    graph_input: Any,
    phase: str,
    run_options: ClaimRunOptions | None = None,
) -> ClaimRunMetrics:
    """Run or resume the compiled claim graph with durability='sync' and tracing."""
    opts = run_options or ClaimRunOptions()
    cfg = get_agent_config()
    runtime_cfg = opts.runtime_config or fetch_runtime_config(opts.config_version)
    saver = opts.checkpointer or new_checkpointer()
    cancel_token = get_cancel_token()
    active_llm, active_screener, managed_http_client = _resolve_active_models(
        opts, cfg.model_timeout_seconds, runtime_cfg
    )
    effective_trace_opts, effective_run_id = _resolve_trace_options(opts)
    eff_model = str(runtime_cfg.get("model") or cfg.claim_model_name)
    eff_effort = str(
        runtime_cfg.get("reasoning_effort") or cfg.claim_reasoning_effort or "default"
    )
    eff_version = int(runtime_cfg.get("version") or opts.config_version or 1)
    attempt_num = (
        1 if (opts.is_eval and phase == "run") else _current_attempt_number(claim_id)
    )
    telemetry_ctx = RunTelemetryContext(
        run_id=effective_run_id,
        attempt_number=attempt_num,
        phase=phase,
        model_name=eff_model,
        reasoning_effort=eff_effort,
        config_version=eff_version,
        instructions_override=str(runtime_cfg["instructions"])
        if "instructions" in runtime_cfg
        else None,
        system_prompt_override=opts.system_prompt,
        is_eval=opts.is_eval,
    )
    graph = build_claim_graph(
        active_llm,
        saver,
        telemetry_ctx=telemetry_ctx,
        screener_llm=active_screener,
    )
    trace_spec = _build_trace_spec(
        claim_id, thread_id, phase, effective_trace_opts, runtime_cfg
    )
    started_at = datetime.now(UTC).isoformat()
    started = time.perf_counter()

    try:
        with traced_span(trace_spec) as observation:
            invoke_metadata: dict[str, Any] = {
                "claim_id": claim_id,
                "thread_id": thread_id,
                "langfuse_tags": list(trace_spec.tags),
            }
            if effective_run_id:
                invoke_metadata["run_id"] = effective_run_id
            invoke_config: RunnableConfig = {
                "run_name": f"undercover_claim_{phase}_{claim_id}",
                "tags": trace_spec.tags,
                "metadata": invoke_metadata,
                "recursion_limit": cfg.recursion_limit,
                "configurable": {"thread_id": thread_id},
            }
            attach_langfuse_callback(invoke_config, parent_config=opts.parent_config)
            try:
                result: dict[str, Any] = graph.invoke(
                    graph_input,
                    config=invoke_config,
                    durability="sync",
                )
            except Exception as exc:
                latency = round(time.perf_counter() - started, 3)
                _record_work_segment(
                    claim_id,
                    telemetry_ctx,
                    _classify_error_outcome(exc),
                    started_at,
                    latency,
                )
                observation.update(level="ERROR", status_message=str(exc))
                raise

            messages = list(result.get("messages") or [])
            usage = extract_llm_usage(messages)
            tool_names = [str(n) for n in (result.get("tool_names") or [])]
            retrieved_memory = _collect_retrieved_memory(messages)
            interrupt_payload = _extract_interrupt_payload(result)
            latency = round(time.perf_counter() - started, 3)
            _record_work_segment(
                claim_id,
                telemetry_ctx,
                "interrupted" if interrupt_payload is not None else "completed",
                started_at,
                latency,
            )
            snapshot = _resolve_post_invoke_snapshot(claim_id, opts, result)
            reply = _format_reply(claim_id, result, snapshot, interrupt_payload)
            observation.update(
                output={
                    "claim_id": claim_id,
                    "decision": snapshot["decision"] if snapshot else None,
                    "payout": snapshot["payout"] if snapshot else None,
                    "status": snapshot["status"] if snapshot else None,
                    "interrupted": interrupt_payload is not None,
                    "used_payout_tool": "calculate_payout" in tool_names,
                    "used_memory_search": "qdrant-find" in tool_names,
                    "reply": reply,
                },
                metadata={
                    **usage,
                    "latency_seconds": latency,
                    "tool_call_count": len(tool_names),
                },
            )
            return ClaimRunMetrics(
                reply=reply,
                usage=usage,
                tool_names=tool_names,
                latency_seconds=latency,
                claim=snapshot,
                retrieved_memory=retrieved_memory,
                interrupted=interrupt_payload is not None,
                interrupt_payload=interrupt_payload,
            )
    finally:
        if managed_http_client is not None:
            if cancel_token is not None:
                cancel_token.unregister_client(managed_http_client)
            managed_http_client.close()
        if effective_trace_opts.flush:
            flush_traces()


def run_claim_with_metrics(
    claim_id: str,
    thread_id: str | None = None,
    *,
    llm: BaseChatModel | None = None,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
    trace_options: ClaimTraceOptions | None = None,
) -> ClaimRunMetrics:
    """Start or recover a claim in the durable LangGraph workflow and return metrics."""
    effective_thread = thread_id or claim_id
    saver = checkpointer or new_checkpointer()
    opts = ClaimRunOptions(
        llm=llm,
        checkpointer=saver,
        trace_options=trace_options,
        run_id=trace_options.run_id if trace_options is not None else None,
    )
    graph = build_claim_graph(llm or model(), saver)
    state_cfg: RunnableConfig = {"configurable": {"thread_id": effective_thread}}
    existing = graph.get_state(state_cfg)
    if existing.next and not existing.interrupts:
        return _invoke_claim_graph(claim_id, effective_thread, None, "recover", opts)
    return _invoke_claim_graph(
        claim_id, effective_thread, {"claim_id": claim_id}, "run", opts
    )


def work_claim_for_run(
    claim_id: str,
    *,
    run_id: str | None = None,
    is_eval: bool = False,
    run_options: ClaimRunOptions | None = None,
) -> ClaimRunMetrics:
    """Single harness entry point for the dispatcher to start or resume a claim."""
    base_opts = run_options or ClaimRunOptions()
    effective_is_eval = is_eval or base_opts.is_eval
    ephemeral_eval_saver = effective_is_eval and base_opts.checkpointer is None
    if ephemeral_eval_saver:
        effective_thread = claim_id
        saver: BaseCheckpointSaver[Any] = InMemorySaver()
    else:
        snapshot = _fetch_claim_snapshot(claim_id)
        effective_thread = str((snapshot or {}).get("thread_id") or claim_id)
        saver = base_opts.checkpointer or new_checkpointer()

    base_trace = base_opts.trace_options
    tags = list(base_trace.tags) if base_trace is not None else []
    kind_tag = "evaluation" if effective_is_eval else "dispatch"
    if kind_tag not in tags:
        tags.append(kind_tag)
    trace_opts = ClaimTraceOptions(
        session_id=base_trace.session_id if base_trace is not None else None,
        user_id=base_trace.user_id if base_trace is not None else None,
        tags=tags,
        extra_metadata=dict(base_trace.extra_metadata)
        if base_trace is not None
        else {},
        is_nested=base_trace.is_nested if base_trace is not None else False,
        flush=base_trace.flush if base_trace is not None else True,
        run_id=(
            run_id
            if run_id is not None
            else (base_trace.run_id if base_trace is not None else None)
        ),
    )
    opts = ClaimRunOptions(
        llm=base_opts.llm,
        screener_llm=base_opts.screener_llm,
        checkpointer=saver,
        parent_config=base_opts.parent_config,
        trace_options=trace_opts,
        run_id=trace_opts.run_id,
        is_eval=effective_is_eval,
        config_version=base_opts.config_version,
        runtime_config=base_opts.runtime_config,
        system_prompt=base_opts.system_prompt,
    )
    if ephemeral_eval_saver:
        return _invoke_claim_graph(
            claim_id, effective_thread, {"claim_id": claim_id}, "run", opts
        )

    graph = build_claim_graph(opts.llm or model(), saver)
    state_cfg: RunnableConfig = {"configurable": {"thread_id": effective_thread}}
    existing = graph.get_state(state_cfg)
    if existing.next and not existing.interrupts:
        metrics = _invoke_claim_graph(claim_id, effective_thread, None, "recover", opts)
    else:
        metrics = _invoke_claim_graph(
            claim_id, effective_thread, {"claim_id": claim_id}, "run", opts
        )
    if opts.is_eval:
        with suppress(Exception):
            delete_thread(effective_thread, checkpointer=saver)
    return metrics


def resume_claim(
    claim_id: str,
    resume_payload: dict[str, Any],
    thread_id: str | None = None,
    *,
    run_options: ClaimRunOptions | None = None,
) -> ClaimRunMetrics:
    """Resume a paused claim thread after a handler responds in the Inbox."""
    effective_thread = thread_id or claim_id
    return _invoke_claim_graph(
        claim_id,
        effective_thread,
        Command(resume=resume_payload),
        "resume",
        run_options,
    )


def recover_claim(
    claim_id: str,
    thread_id: str | None = None,
    *,
    run_options: ClaimRunOptions | None = None,
) -> ClaimRunMetrics | None:
    """Continue a claim from its last saved checkpoint if interrupted mid-flight."""
    effective_thread = thread_id or claim_id
    opts = run_options or ClaimRunOptions()
    saver = opts.checkpointer or new_checkpointer()
    graph = build_claim_graph(opts.llm or model(), saver)
    state_cfg: RunnableConfig = {"configurable": {"thread_id": effective_thread}}
    snapshot = graph.get_state(state_cfg)
    if not snapshot.next or snapshot.interrupts:
        return None
    return _invoke_claim_graph(claim_id, effective_thread, None, "recover", opts)


def run(
    claim_id: str,
    thread_id: str | None = None,
    llm: BaseChatModel | None = None,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
    screener_llm: BaseChatModel | None = None,
) -> str:
    """Run the Claim Agent on a single claim and return a concise summary line."""
    effective_thread = thread_id or claim_id
    saver = checkpointer or new_checkpointer()
    opts = ClaimRunOptions(llm=llm, screener_llm=screener_llm, checkpointer=saver)
    metrics = _invoke_claim_graph(
        claim_id, effective_thread, {"claim_id": claim_id}, "run", opts
    )
    return metrics.reply
