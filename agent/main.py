"""The UnderCover Agent and Subagent Harness."""

import json
import os
import time
from dataclasses import dataclass, field
from typing import Any, Literal

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import SecretStr

from agent.config import get_agent_config
from agent.tools import (
    _ACTIVE_CLAIM_ID,
    _ACTIVE_CLAIM_ITEMS,
    _PARENT_THREAD_ID,
    _QUEUE_CAP,
    _QUEUE_TARGET_CLAIMS,
    _SUBAGENT_LLM,
    CLAIM_AGENT_TOOLS,
    CLAIM_FAST_TOOLS,
    HTTP_CONFLICT,
    MAX_ATTEMPTS_BEFORE_HANDLER,
    backend,
    calculate_payout,
    check_backend,
    check_missed_claims,
    decide_claim,
    get_backend_client,
    get_claim,
    get_customer,
    get_policy,
    get_policy_wording,
    get_waiting_claims,
    list_document_sections,
    log_step,
    model_retry_middleware,
    pay_claim,
    qdrant_find,
    read_document_section,
    resolve_target_claims,
    search_documents,
    stop_after_decision_middleware,
    sync_todo_item,
    tool_error_boundary_middleware,
    write_todos,
)
from agent.tracing import (
    TraceSpec,
    attach_langfuse_callback,
    extract_llm_usage,
    flush_traces,
    traced_span,
)

load_dotenv(override=True)

__all__ = [
    "CLAIM_AGENT_TOOLS",
    "CLAIM_FAST_TOOLS",
    "HTTP_CONFLICT",
    "MAX_ATTEMPTS_BEFORE_HANDLER",
    "QUEUE_AGENT_TOOLS",
    "ClaimRunMetrics",
    "ClaimTraceOptions",
    "backend",
    "calculate_payout",
    "check_backend",
    "check_missed_claims",
    "decide_claim",
    "fetch_instructions",
    "get_claim",
    "get_customer",
    "get_policy",
    "get_policy_wording",
    "get_waiting_claims",
    "list_document_sections",
    "model",
    "model_retry_middleware",
    "pay_claim",
    "qdrant_find",
    "read_document_section",
    "run",
    "run_claim_with_metrics",
    "run_queue",
    "search_documents",
    "stop_after_decision_middleware",
    "tool_error_boundary_middleware",
    "work_claim",
    "write_todos",
]


@dataclass(frozen=True)
class ClaimTraceOptions:
    """Tracing options for a claim subagent invocation."""

    session_id: str | None = None
    user_id: str | None = None
    tags: list[str] = field(default_factory=list)
    extra_metadata: dict[str, Any] = field(default_factory=dict)
    is_nested: bool = False
    flush: bool = False


@dataclass(frozen=True)
class ClaimRunMetrics:
    """Structured output and telemetry returned from a single claim subagent run."""

    reply: str
    usage: dict[str, Any]
    tool_names: list[str]
    latency_seconds: float
    claim: dict[str, Any] | None
    retrieved_memory: str = ""


def _collect_tool_names(messages: list[Any]) -> list[str]:
    """Extract tool names invoked across LangChain AI messages in order."""
    names: list[str] = []
    for msg in messages:
        tool_calls = getattr(msg, "tool_calls", None) or []
        for call in tool_calls:
            name = call.get("name") if isinstance(call, dict) else None
            if name:
                names.append(str(name))
    return names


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


def _precheck_claim_for_subagent(claim_id: str) -> tuple[dict[str, Any] | None, str]:
    """Validate cap and claim state before subagent run; return (claim, early_msg)."""
    locked_ids = _QUEUE_TARGET_CLAIMS.get()
    if locked_ids is not None and claim_id not in locked_ids:
        return None, f"{claim_id}: outside the current run cap; left waiting."

    with get_backend_client() as client:
        claim_res = client.get(f"/api/claims/{claim_id}")
        if claim_res.is_error:
            return None, f"{claim_id}: claim not found."
        claim: dict[str, Any] = claim_res.json()
        if claim["status"] in ("decided", "waiting_for_sign_off") and (
            claim["decision"] is not None
        ):
            payout_val = float(claim["payout"] or 0.0)
            summary = f"{claim_id}: already {claim['decision']} (${payout_val:,.2f})"
            sync_todo_item(client, claim_id, "done", summary)
            return None, summary
        if claim["status"] == "left_for_handler" or (
            int(claim.get("attempts", 0)) >= MAX_ATTEMPTS_BEFORE_HANDLER
        ):
            summary = f"{claim_id}: left for a handler after two failed attempts."
            sync_todo_item(client, claim_id, "left_for_handler", summary)
            return None, summary
        sync_todo_item(client, claim_id, "in_progress", "Working claim")
        return claim, ""


def _execute_claim_subagent(
    claim_id: str,
    config: RunnableConfig | None = None,
) -> str:
    """Run a fresh subagent on one claim with automatic failure recovery."""
    claim, early_msg = _precheck_claim_for_subagent(claim_id)
    if claim is None:
        return early_msg

    attempt_num = int(claim.get("attempts", 0)) + 1
    parent_thread = _PARENT_THREAD_ID.get()
    sub_thread_id = f"{parent_thread}-{claim_id}-attempt-{attempt_num}"
    sub_llm = _SUBAGENT_LLM.get()
    trace_options = ClaimTraceOptions(
        session_id=parent_thread,
        user_id=str(claim.get("customer_id") or "") or None,
        tags=["queue"],
        extra_metadata={"attempt": attempt_num, "parent_thread_id": parent_thread},
        is_nested=True,
    )

    try:
        run_claim_with_metrics(
            claim_id,
            sub_thread_id,
            llm=sub_llm,
            parent_config=config,
            trace_options=trace_options,
        )
    except Exception as exc:
        return _handle_subagent_failure(claim_id, str(exc))

    with get_backend_client() as client:
        updated = client.get(f"/api/claims/{claim_id}").json()
        if updated["decision"] is None or updated["status"] in (
            "waiting",
            "in_progress",
        ):
            return _handle_subagent_failure(
                claim_id, "Subagent finished without recording a decision"
            )
        payout_val = float(updated["payout"] or 0.0)
        summary = (
            f"{claim_id}: {updated['decision']} (${payout_val:,.2f}) "
            f"[{updated['status']}]"
        )
        sync_todo_item(client, claim_id, "done", summary)
        return summary


def _handle_subagent_failure(claim_id: str, error_text: str) -> str:
    """Record a failed claim attempt in the backend and return a one-line status."""
    with get_backend_client() as client:
        fail_res = client.post(
            f"/api/claims/{claim_id}/fail",
            json={"error": error_text},
        )
        fail_res.raise_for_status()
        failed_claim = fail_res.json()
        attempts = int(failed_claim.get("attempts", 1))
        if failed_claim["status"] == "left_for_handler":
            msg = (
                f"{claim_id}: failed twice (attempt {attempts}: {error_text}); "
                "left for a handler."
            )
            sync_todo_item(client, claim_id, "left_for_handler", msg)
            return msg
        msg = (
            f"{claim_id}: failed on attempt {attempts} ({error_text}); "
            "returned to waiting queue to retry."
        )
        sync_todo_item(client, claim_id, "to_do", msg)
        return msg


@tool
def work_claim(claim_id: str, config: RunnableConfig) -> str:
    """Delegate one claim to a fresh claim-handler subagent and return its result."""
    return _execute_claim_subagent(claim_id, config=config)


QUEUE_AGENT_TOOLS = [
    get_waiting_claims,
    write_todos,
    work_claim,
    check_missed_claims,
]


def fetch_instructions(
    role: Literal["claim", "queue"] = "claim",
) -> str:
    """Fetch the read-only system prompt for the queue or claim agent."""
    with get_backend_client() as client:
        response = client.get("/api/instructions")
    response.raise_for_status()
    payload = response.json()
    if role == "queue" and payload.get("queue_instructions"):
        return str(payload["queue_instructions"])
    if role == "claim" and payload.get("claim_instructions"):
        return str(payload["claim_instructions"])
    return str(payload["instructions"])


def model(
    role: Literal["claim", "queue"] = "claim",
    reasoning_effort: str | None = None,
) -> ChatOpenAI:
    """Return the configured OpenRouter ChatOpenAI model for the given role."""
    cfg = get_agent_config()
    chosen_model = cfg.queue_model_name if role == "queue" else cfg.claim_model_name
    default_effort = (
        cfg.queue_reasoning_effort if role == "queue" else cfg.claim_reasoning_effort
    )
    effort = reasoning_effort if reasoning_effort is not None else default_effort
    return ChatOpenAI(
        model=chosen_model,
        base_url=cfg.openrouter_base_url,
        api_key=SecretStr(os.environ.get("OPENROUTER_API_KEY", "missing-key")),
        reasoning_effort=effort,
        timeout=cfg.model_timeout_seconds,
        max_retries=cfg.model_max_retries,
        extra_body={"usage": {"include": True}},
    )


def _build_claim_trace_spec(
    claim_id: str,
    thread_id: str,
    options: ClaimTraceOptions,
) -> TraceSpec:
    """Construct the Langfuse TraceSpec for a claim subagent invocation."""
    cfg = get_agent_config()
    effort_label = cfg.claim_reasoning_effort or "none"
    tags = [
        "undercover",
        "claim-subagent",
        cfg.claim_model_name,
        f"reasoning:{effort_label}",
        *options.tags,
    ]
    if not options.is_nested and "standalone" not in tags:
        tags.append("standalone")
    metadata: dict[str, Any] = {
        "claim_id": claim_id,
        "thread_id": thread_id,
        "role": "claim_subagent",
        "model": cfg.claim_model_name,
        "reasoning_effort": effort_label,
        **options.extra_metadata,
    }
    return TraceSpec(
        name=f"claim-subagent: {claim_id}",
        as_type="agent",
        session_id=options.session_id or thread_id,
        user_id=options.user_id,
        tags=tags,
        metadata=metadata,
        trace_name=None if options.is_nested else f"claim-handling: {claim_id}",
        input_data={
            "claim_id": claim_id,
            "thread_id": thread_id,
            "model": cfg.claim_model_name,
            "reasoning_effort": effort_label,
        },
    )


_BENEFIT_WORDING_SECTIONS: dict[str, str] = {
    "trip_cancellation": "Cancellation and Interruption",
    "trip_interruption": "Cancellation and Interruption",
    "trip_delay": "Trip Delay",
    "baggage_delay": "Baggage Delay",
    "baggage": "Baggage",
    "passport": "Passport",
    "emergency_medical": "Emergency Medical",
}


def fetch_claim_system_prompt() -> str:
    """Build the static, prompt-cached system prompt with wording and manual."""
    with get_backend_client() as client:
        instr_res = client.get("/api/instructions")
        instr_res.raise_for_status()
        instr_payload = instr_res.json()
        base_instr = str(
            instr_payload.get("claim_instructions") or instr_payload["instructions"]
        )
        wording_res = client.get("/api/policy-wording")
        wording_res.raise_for_status()
        manual_res = client.get("/api/claims-manual")
        manual_res.raise_for_status()
    return (
        f"{base_instr}\n\n"
        f"{wording_res.json()['content']}\n\n"
        f"{manual_res.json()['content']}"
    )


def _record_preloaded_reference_sections(claim_id: str, claim_type: str) -> None:
    """Record the core policy wording and manual sections consulted for a claim."""
    wording_sections = ["Never covered"]
    benefit_sec = _BENEFIT_WORDING_SECTIONS.get(claim_type)
    if benefit_sec:
        wording_sections.insert(0, benefit_sec)
    if claim_type in ("baggage", "emergency_medical"):
        wording_sections.append("Add-ons")
    with get_backend_client() as client:
        for sec in wording_sections:
            client.post(
                f"/api/claims/{claim_id}/sections-read",
                json={"doc_name": "policy_wording", "section_id": sec},
            )
        for man_sec in ("5", "7", "8", "9"):
            client.post(
                f"/api/claims/{claim_id}/sections-read",
                json={"doc_name": "claims_manual", "section_id": man_sec},
            )


def _build_claim_user_prompt(
    claim_id: str,
    preload_context: bool,
) -> tuple[str, list[dict[str, Any]]]:
    """Fetch bundled claim context for fast mode, or return a minimal prompt."""
    if not preload_context:
        return f"Claim {claim_id}", []
    with get_backend_client() as client:
        res = client.get(f"/api/claims/{claim_id}/context")
        if res.is_error:
            return f"Claim {claim_id}", []
        bundle: dict[str, Any] = res.json()
        log_step(
            client, f"Loaded bundled context and pre-checks for {claim_id}", claim_id
        )

    claim = dict(bundle["claim"])
    claim_items: list[dict[str, Any]] = list(claim.get("items") or [])
    claim.pop("steps", None)
    claim.pop("sections_read", None)
    _record_preloaded_reference_sections(claim_id, str(claim.get("claim_type") or ""))

    compact_bundle = {
        "prechecks": bundle["prechecks"],
        "claim": claim,
        "policy": bundle["policy"],
        "customer": bundle["customer"],
    }
    return (
        f"Decide claim {claim_id} using the pre-loaded context below:\n\n"
        f"{json.dumps(compact_bundle, indent=2)}"
    ), claim_items


def run_claim_with_metrics(
    claim_id: str,
    thread_id: str,
    llm: BaseChatModel | None = None,
    parent_config: RunnableConfig | None = None,
    trace_options: ClaimTraceOptions | None = None,
) -> ClaimRunMetrics:
    """Run a fresh claim subagent with Langfuse tracing and return run metrics."""
    options = trace_options or ClaimTraceOptions(is_nested=parent_config is not None)
    use_fast_harness = llm is None
    token = _ACTIVE_CLAIM_ID.set(claim_id)
    items_token = _ACTIVE_CLAIM_ITEMS.set(None)
    started = time.perf_counter()
    trace_spec = _build_claim_trace_spec(claim_id, thread_id, options)
    try:
        with traced_span(trace_spec) as observation:
            system_prompt = (
                fetch_claim_system_prompt()
                if use_fast_harness
                else fetch_instructions("claim")
            )
            user_prompt, claim_items = _build_claim_user_prompt(
                claim_id, preload_context=use_fast_harness
            )
            _ACTIVE_CLAIM_ITEMS.set(claim_items or None)
            cfg = get_agent_config()
            middlewares: list[Any] = [
                model_retry_middleware,
                tool_error_boundary_middleware,
            ]
            if use_fast_harness:
                middlewares.insert(0, stop_after_decision_middleware)
            agent = create_agent(
                llm or model("claim"),
                tools=CLAIM_FAST_TOOLS if use_fast_harness else CLAIM_AGENT_TOOLS,
                system_prompt=system_prompt,
                checkpointer=InMemorySaver(),
                middleware=middlewares,
            )
            invoke_config: RunnableConfig = {
                "run_name": f"undercover_claim_subagent_{claim_id}",
                "tags": trace_spec.tags,
                "metadata": {
                    "claim_id": claim_id,
                    "thread_id": thread_id,
                    "parent_thread_id": _PARENT_THREAD_ID.get(),
                },
                "recursion_limit": cfg.recursion_limit,
                "configurable": {"thread_id": thread_id},
            }
            attach_langfuse_callback(invoke_config, parent_config=parent_config)
            try:
                result = agent.invoke(
                    {"messages": [{"role": "user", "content": user_prompt}]},
                    config=invoke_config,
                )
            except Exception as exc:
                observation.update(level="ERROR", status_message=str(exc))
                raise

            messages = list(result["messages"])
            reply = str(messages[-1].text)
            usage = extract_llm_usage(messages)
            tool_names = _collect_tool_names(messages)
            retrieved_memory = _collect_retrieved_memory(messages)
            latency = round(time.perf_counter() - started, 3)
            snapshot = _fetch_claim_snapshot(claim_id)
            observation.update(
                output={
                    "claim_id": claim_id,
                    "decision": snapshot["decision"] if snapshot else None,
                    "payout": snapshot["payout"] if snapshot else None,
                    "status": snapshot["status"] if snapshot else None,
                    "policy_section": snapshot["policy_section"] if snapshot else None,
                    "sections_read": snapshot["sections_read"] if snapshot else [],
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
            )
    finally:
        _ACTIVE_CLAIM_ID.reset(token)
        _ACTIVE_CLAIM_ITEMS.reset(items_token)
        if options.flush:
            flush_traces()


def run(
    claim_id: str,
    thread_id: str,
    llm: BaseChatModel | None = None,
    parent_config: RunnableConfig | None = None,
) -> str:
    """Run a fresh subagent on one claim and return its final one-line reply."""
    metrics = run_claim_with_metrics(
        claim_id,
        thread_id,
        llm=llm,
        parent_config=parent_config,
    )
    return metrics.reply


def _reconcile_missed_target_claims(
    parent_config: RunnableConfig,
) -> list[str]:
    """Ensure every target claim within the cap is tried up to 2 times."""
    notes: list[str] = []
    for _pass in range(MAX_ATTEMPTS_BEFORE_HANDLER):
        with get_backend_client() as client:
            targets = resolve_target_claims(client)
        pending = [
            str(c["claim_id"])
            for c in targets
            if c["status"] in ("waiting", "in_progress")
        ]
        if not pending:
            break
        for cid in pending:
            notes.append(_execute_claim_subagent(cid, config=parent_config))
    return notes


def run_queue(
    thread_id: str = "queue-run",
    cap: int | None = None,
    llm: BaseChatModel | None = None,
    subagent_llm: BaseChatModel | None = None,
) -> str:
    """Run the master queue agent across waiting claims up to cap."""
    cap_token = _QUEUE_CAP.set(cap)
    targets_token = _QUEUE_TARGET_CLAIMS.set(None)
    sub_llm_token = _SUBAGENT_LLM.set(subagent_llm or llm)
    thread_token = _PARENT_THREAD_ID.set(thread_id)
    try:
        effective_cap = cap if cap is not None else 25
        with get_backend_client() as client:
            targets = resolve_target_claims(client)
            target_ids = [str(c["claim_id"]) for c in targets]
            initial_todos = [
                {
                    "claim_id": cid,
                    "description": f"Decide claim {cid}",
                    "status": "to_do",
                    "result_summary": "",
                }
                for cid in target_ids
            ]
            client.put("/api/todos", json={"todos": initial_todos})
            client.put(
                "/api/queue-run",
                json={
                    "status": "running",
                    "cap": effective_cap,
                    "summary": "",
                    "target_claims": target_ids,
                },
            )

        cfg = get_agent_config()
        queue_effort = cfg.queue_reasoning_effort or "none"
        queue_spec = TraceSpec(
            name=f"queue-run (cap={effective_cap})",
            as_type="agent",
            session_id=thread_id,
            user_id="claims-queue",
            tags=[
                "undercover",
                "queue-agent",
                cfg.queue_model_name,
                f"reasoning:{queue_effort}",
            ],
            metadata={
                "thread_id": thread_id,
                "cap": effective_cap,
                "role": "queue_agent",
                "queue_model": cfg.queue_model_name,
                "claim_model": cfg.claim_model_name,
                "target_count": len(target_ids),
            },
            trace_name=f"queue-run: {thread_id}",
            input_data={
                "cap": effective_cap,
                "target_claims": target_ids,
                "queue_model": cfg.queue_model_name,
                "claim_model": cfg.claim_model_name,
            },
        )
        with traced_span(queue_spec) as observation:
            instructions = fetch_instructions("queue")
            queue_agent = create_agent(
                llm or model("queue"),
                tools=QUEUE_AGENT_TOOLS,
                system_prompt=instructions,
                checkpointer=InMemorySaver(),
                middleware=[model_retry_middleware, tool_error_boundary_middleware],
            )
            prompt = (
                f"Work the waiting claims queue (capped at {cap} claims)."
                if cap is not None
                else "Work all waiting claims in the queue."
            )
            invoke_config: RunnableConfig = {
                "run_name": "undercover_queue_agent",
                "tags": queue_spec.tags,
                "metadata": {"thread_id": thread_id, "cap": cap},
                "recursion_limit": cfg.recursion_limit,
                "configurable": {"thread_id": thread_id},
            }
            attach_langfuse_callback(invoke_config)
            result = queue_agent.invoke(
                {"messages": [{"role": "user", "content": prompt}]},
                config=invoke_config,
            )
            final_text = str(result["messages"][-1].text)
            reconciled = _reconcile_missed_target_claims(invoke_config)
            summary = (
                "\n".join(reconciled)
                if reconciled and not final_text.strip()
                else final_text
            )
            observation.update(
                output={
                    "summary": summary,
                    "target_claims": target_ids,
                    "reconciled_count": len(reconciled),
                },
                metadata=extract_llm_usage(list(result["messages"])),
            )

        with get_backend_client() as client:
            client.put(
                "/api/queue-run",
                json={
                    "status": "completed",
                    "cap": effective_cap,
                    "summary": summary,
                    "target_claims": target_ids,
                },
            )
        return summary
    finally:
        _QUEUE_CAP.reset(cap_token)
        _QUEUE_TARGET_CLAIMS.reset(targets_token)
        _SUBAGENT_LLM.reset(sub_llm_token)
        _PARENT_THREAD_ID.reset(thread_token)
        flush_traces()
