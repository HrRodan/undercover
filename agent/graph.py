"""Hand-written LangGraph StateGraph for durable UnderCover claim adjudication."""

import json
import operator
import time
from dataclasses import dataclass
from typing import Annotated, Any, Literal, NotRequired, TypedDict

from langchain_core.exceptions import ModelRateLimitError, ModelTimeoutError
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt
from pydantic import BaseModel, Field

from agent.cancellation import ClaimCancelledError, check_cancelled, get_cancel_token
from agent.config import get_agent_config
from agent.screening import (
    SECURITY_CHECK_SECTION,
    PassingScreenerStub,
    screen_claim_submission,
)
from agent.tools import (
    _ACTIVE_CLAIM_ID,
    _ACTIVE_CLAIM_ITEMS,
    CLAIM_GRAPH_TOOLS,
    TOOL_MAP,
    get_backend_client,
    log_step,
)
from agent.tracing import extract_message_usage


@dataclass
class RunTelemetryContext:
    """Mutable per-invocation telemetry accumulator passed into the claim graph."""

    run_id: str | None = None
    attempt_number: int = 1
    phase: str = "run"
    model_name: str = ""
    reasoning_effort: str = "default"
    config_version: int = 1
    instructions_override: str | None = None
    system_prompt_override: str | None = None
    is_eval: bool = False
    model_calls_count: int = 0
    tool_calls_count: int = 0
    total_cost_usd: float = 0.0
    total_tokens: int = 0


def _default_telemetry_context() -> RunTelemetryContext:
    """Build a RunTelemetryContext populated from the active agent config."""
    cfg = get_agent_config()
    return RunTelemetryContext(
        model_name=cfg.claim_model_name,
        reasoning_effort=cfg.claim_reasoning_effort or "default",
    )


@dataclass(frozen=True)
class _ModelCallMeta:
    """Metadata for persisting one LLM call's usage and cost."""

    claim_id: str
    node_name: str
    duration_seconds: float
    model_name: str | None = None
    reasoning_effort: str | None = None


def _record_llm_call_telemetry(
    meta: _ModelCallMeta,
    raw_msg: Any,
    telemetry_ctx: RunTelemetryContext,
) -> None:
    """Persist one LLM call's usage and cost to the backend and accumulate stats."""
    usage = extract_message_usage(raw_msg)
    telemetry_ctx.model_calls_count += 1
    telemetry_ctx.total_cost_usd = round(
        telemetry_ctx.total_cost_usd + float(usage["cost_usd"]), 6
    )
    telemetry_ctx.total_tokens += int(usage["total_tokens"])
    with get_backend_client() as client:
        res = client.post(
            f"/api/claims/{meta.claim_id}/model-calls",
            json={
                "run_id": telemetry_ctx.run_id,
                "attempt_number": telemetry_ctx.attempt_number,
                "node_name": meta.node_name,
                "phase": telemetry_ctx.phase,
                "model_name": meta.model_name or telemetry_ctx.model_name,
                "reasoning_effort": (
                    meta.reasoning_effort or telemetry_ctx.reasoning_effort
                ),
                "input_tokens": int(usage["input_tokens"]),
                "output_tokens": int(usage["output_tokens"]),
                "reasoning_tokens": int(usage["reasoning_tokens"]),
                "cached_tokens": int(usage["cached_tokens"]),
                "total_tokens": int(usage["total_tokens"]),
                "cost_usd": float(usage["cost_usd"]),
                "duration_seconds": round(max(0.0, meta.duration_seconds), 3),
            },
        )
        res.raise_for_status()


class ClaimDecision(BaseModel):
    """Structured final decision produced by the Claim Agent."""

    rationale: str = Field(
        description=(
            "2-3 plain sentences explaining the decision and citing the "
            "relevant section of the policy wording or claims manual."
        )
    )
    policy_section: str = Field(
        description="Primary policy wording or claims manual section relied on."
    )
    decision: Literal["approve", "decline", "refer"]
    payout: float = Field(
        description="Exact approved payout in US dollars, or 0.0 for decline or refer."
    )


class ClaimState(TypedDict):
    """Durable state persisted after every node by LangGraph's checkpointer."""

    claim_id: str
    messages: Annotated[list[AnyMessage], add_messages]
    claim_items: NotRequired[list[dict[str, Any]]]
    system_prompt: NotRequired[str]
    decision: NotRequired[str]
    payout: NotRequired[float]
    policy_section: NotRequired[str]
    rationale: NotRequired[str]
    needs_sign_off: NotRequired[bool]
    handler_action: NotRequired[str]
    handler_id: NotRequired[str]
    handler_name: NotRequired[str]
    handler_note: NotRequired[str]
    model_calls: NotRequired[int]
    tool_names: NotRequired[Annotated[list[str], operator.add]]


def fetch_claim_system_prompt(instructions_override: str | None = None) -> str:
    """Build the static, prompt-cached system prompt with wording and manual."""
    with get_backend_client() as client:
        if instructions_override is not None:
            base_instr = instructions_override
        else:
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


def _build_initial_context(claim_id: str) -> tuple[str, list[dict[str, Any]]]:
    """Fetch bundled claim context and build the initial user message."""
    with get_backend_client() as client:
        res = client.get(f"/api/claims/{claim_id}/context")
        res.raise_for_status()
        bundle: dict[str, Any] = res.json()
        log_step(
            client, f"Loaded bundled context and pre-checks for {claim_id}", claim_id
        )

    claim = dict(bundle["claim"])
    claim_items: list[dict[str, Any]] = list(claim.get("items") or [])
    for transient_key in (
        "steps",
        "sections_read",
        "notes",
        "pending_inbox_item",
        "model_calls",
        "tracking",
    ):
        claim.pop(transient_key, None)

    compact_bundle = {
        "prechecks": bundle["prechecks"],
        "claim": claim,
        "policy": bundle["policy"],
        "customer": bundle["customer"],
    }
    prompt = (
        f"Decide claim {claim_id} using the pre-loaded context below:\n\n"
        f"{json.dumps(compact_bundle, indent=2)}"
    )
    return prompt, claim_items


def _invoke_with_retries(runnable: Any, messages: list[AnyMessage]) -> Any:
    """Invoke a LangChain runnable; let rate-limit and timeout errors propagate."""
    check_cancelled()
    try:
        return runnable.invoke(messages)
    except (ClaimCancelledError, ModelRateLimitError, ModelTimeoutError):
        raise
    except Exception as exc:
        token = get_cancel_token()
        if token is not None and token.is_cancelled():
            raise ClaimCancelledError("Claim run stopped by handler") from exc
        raise


def _parse_structured_result(result: Any) -> tuple[ClaimDecision, Any]:
    """Extract (ClaimDecision, raw_message) from structured output output."""
    if isinstance(result, dict) and "parsed" in result:
        parsed = result["parsed"]
        raw = result.get("raw")
        if isinstance(parsed, ClaimDecision):
            return parsed, raw
        if isinstance(parsed, dict):
            return ClaimDecision.model_validate(parsed), raw
    if isinstance(result, ClaimDecision):
        return result, None
    if isinstance(result, dict):
        return ClaimDecision.model_validate(result), None
    raise ValueError(f"Unexpected structured output payload: {type(result).__name__}")


def _extract_structured_decision(
    llm: BaseChatModel,
    system_prompt: str,
    messages: list[AnyMessage],
) -> tuple[ClaimDecision, Any]:
    """Obtain a validated ClaimDecision and raw AIMessage for usage tracking."""
    prompt_msgs: list[AnyMessage] = [
        SystemMessage(content=system_prompt),
        *messages,
        HumanMessage(
            content=(
                "Record your final structured decision on this claim: "
                "rationale, policy_section, decision (approve/decline/refer), "
                "and payout (0.0 for decline or refer)."
            )
        ),
    ]
    if getattr(llm, "_llm_type", "") != "generic-fake-chat-model":
        decider = llm.with_structured_output(ClaimDecision, include_raw=True)
        result = _invoke_with_retries(decider, prompt_msgs)
        return _parse_structured_result(result)

    raw_msg = _invoke_with_retries(llm, prompt_msgs)
    text = str(getattr(raw_msg, "text", getattr(raw_msg, "content", ""))).strip()
    return ClaimDecision.model_validate(json.loads(text)), raw_msg


def _execute_single_tool_call(
    call: dict[str, Any],
    claim_id: str,
    claim_items: list[dict[str, Any]],
) -> ToolMessage:
    """Execute one non-interrupt tool call safely and return a ToolMessage."""
    name = str(call.get("name", ""))
    call_id = str(call.get("id", "tool-call"))
    args = call.get("args") or {}
    tool_fn = TOOL_MAP.get(name)
    if tool_fn is None:
        return ToolMessage(
            content=f"Error: unknown tool '{name}'.",
            tool_call_id=call_id,
            name=name,
        )

    id_token = _ACTIVE_CLAIM_ID.set(claim_id)
    items_token = _ACTIVE_CLAIM_ITEMS.set(claim_items)
    try:
        output = tool_fn.invoke(args)
        serialized = (
            output if isinstance(output, str) else json.dumps(output, default=str)
        )
        return ToolMessage(content=serialized, tool_call_id=call_id, name=name)
    except Exception as exc:
        return ToolMessage(
            content=f"Error in {name}: {exc}",
            tool_call_id=call_id,
            name=name,
        )
    finally:
        _ACTIVE_CLAIM_ID.reset(id_token)
        _ACTIVE_CLAIM_ITEMS.reset(items_token)


def load_context_node(state: ClaimState) -> dict[str, Any]:
    """Load claim context and system prompt on initial start (idempotent)."""
    check_cancelled()
    if state.get("messages") and state.get("system_prompt"):
        return {}
    claim_id = state["claim_id"]
    system_prompt = fetch_claim_system_prompt()
    user_prompt, claim_items = _build_initial_context(claim_id)
    check_cancelled()
    return {
        "system_prompt": system_prompt,
        "claim_items": claim_items,
        "messages": [HumanMessage(content=user_prompt)],
        "model_calls": 0,
        "tool_names": [],
    }


def tools_node(state: ClaimState) -> dict[str, Any]:
    """Execute standard tool calls with error boundaries."""
    check_cancelled()
    last_msg = state["messages"][-1]
    tool_calls = list(getattr(last_msg, "tool_calls", None) or [])
    results: list[ToolMessage] = []
    for call in tool_calls:
        check_cancelled()
        if call.get("name") == "ask_handler":
            results.append(
                ToolMessage(
                    content=(
                        "No human handler is available during automated evaluation. "
                        "Make your final decision (approve, decline, or refer) "
                        "using the claim records, wording, and manual."
                    ),
                    tool_call_id=str(call.get("id", "ask-handler")),
                    name="ask_handler",
                )
            )
        else:
            results.append(
                _execute_single_tool_call(
                    dict(call),
                    state["claim_id"],
                    list(state.get("claim_items") or []),
                )
            )
    return {"messages": results}


def queue_question_node(state: ClaimState) -> dict[str, Any]:
    """Queue an agent question in the Handler Inbox once before interrupting."""
    check_cancelled()
    last_msg = state["messages"][-1]
    tool_calls = list(getattr(last_msg, "tool_calls", None) or [])
    ask_calls = [c for c in tool_calls if c.get("name") == "ask_handler"]
    question = str(ask_calls[0].get("args", {}).get("question", "")).strip()
    claim_id = state["claim_id"]
    with get_backend_client() as client:
        res = client.post(
            f"/api/claims/{claim_id}/inbox",
            json={
                "kind": "question",
                "prompt_title": f"Agent question on {claim_id}",
                "prompt_body": question or "Handler clarification requested.",
                "proposed_payout": 0.0,
                "policy_section": "",
            },
        )
        res.raise_for_status()
    return {}


def ask_human_node(state: ClaimState) -> dict[str, Any]:
    """Pause at interrupt() for a handler answer with zero side effects before it."""
    last_msg = state["messages"][-1]
    tool_calls = list(getattr(last_msg, "tool_calls", None) or [])
    ask_calls = [c for c in tool_calls if c.get("name") == "ask_handler"]
    other_calls = [c for c in tool_calls if c.get("name") != "ask_handler"]
    question = str(ask_calls[0].get("args", {}).get("question", "")).strip()
    claim_id = state["claim_id"]

    answer: dict[str, Any] = interrupt(
        {"kind": "question", "claim_id": claim_id, "question": question}
    )
    handler_id = str(answer.get("handler_id", ""))
    handler_name = str(answer.get("handler_name", handler_id or "Handler"))
    note = str(answer.get("note", "")).strip()

    tool_messages: list[AnyMessage] = [
        _execute_single_tool_call(
            dict(call), claim_id, list(state.get("claim_items") or [])
        )
        for call in other_calls
    ]
    for ask_call in ask_calls:
        tool_messages.append(
            ToolMessage(
                content=(
                    f"Handler {handler_name} ({handler_id}) answered: "
                    f"{note or 'Proceed with your best judgment.'}"
                ),
                tool_call_id=str(ask_call.get("id", "ask-handler")),
                name="ask_handler",
            )
        )
    return {
        "messages": tool_messages,
        "handler_action": "answer_question",
        "handler_id": handler_id,
        "handler_name": handler_name,
        "handler_note": note,
    }


def approval_node(state: ClaimState) -> Command[Literal["pay", "agent", "__end__"]]:
    """Pause at interrupt() for over-limit approval with zero side effects before it."""
    claim_id = state["claim_id"]
    payout_amount = float(state.get("payout", 0.0))
    rationale = str(state.get("rationale", ""))
    policy_section = str(state.get("policy_section", ""))

    answer: dict[str, Any] = interrupt(
        {
            "kind": "approval",
            "claim_id": claim_id,
            "payout": payout_amount,
            "policy_section": policy_section,
            "rationale": rationale,
        }
    )
    action = str(answer.get("action", "approve"))
    handler_id = str(answer.get("handler_id", ""))
    handler_name = str(answer.get("handler_name", handler_id or "Handler"))
    note = str(answer.get("note", "")).strip()

    if action == "approve":
        return Command(
            goto="pay",
            update={
                "handler_action": "approve",
                "handler_id": handler_id,
                "handler_name": handler_name,
                "handler_note": note,
            },
        )
    if action == "send_back":
        feedback = note or "Please re-check coverage and payout calculations."
        return Command(
            goto="agent",
            update={
                "handler_action": "send_back",
                "handler_id": handler_id,
                "handler_name": handler_name,
                "handler_note": note,
                "decision": "",
                "payout": 0.0,
                "needs_sign_off": False,
                "messages": [
                    HumanMessage(
                        content=(
                            f"Handler {handler_name} ({handler_id}) did not approve "
                            "the proposed payout and sent this claim back for "
                            f"re-evaluation. Handler note: {feedback}"
                        )
                    )
                ],
            },
        )
    return Command(
        goto="__end__",
        update={
            "handler_action": "reject_decline",
            "handler_id": handler_id,
            "handler_name": handler_name,
            "handler_note": note,
            "decision": "decline",
            "payout": 0.0,
            "needs_sign_off": False,
        },
    )


def pay_node(state: ClaimState) -> dict[str, Any]:
    """Issue payment once via the backend's idempotent payments endpoint."""
    check_cancelled()
    claim_id = state["claim_id"]
    payout_amount = float(state.get("payout", 0.0))
    with get_backend_client() as client:
        res = client.post(
            f"/api/claims/{claim_id}/pay",
            json={"amount": payout_amount},
        )
        res.raise_for_status()
    return {}


def after_decide(state: ClaimState) -> Literal["approval", "pay", "__end__"]:
    """Route approved claims to approval or pay, and decline/refer to END."""
    if state.get("decision") != "approve" or float(state.get("payout", 0.0)) <= 0:
        return "__end__"
    if state.get("needs_sign_off"):
        return "approval"
    return "pay"


class _ModelNodes:
    """Bound LLM node handlers for the agent loop and structured decision step."""

    def __init__(
        self,
        llm: BaseChatModel,
        max_calls: int,
        telemetry_ctx: RunTelemetryContext,
    ) -> None:
        self._llm = llm
        self._model_with_tools = llm.bind_tools(CLAIM_GRAPH_TOOLS)
        self._max_calls = max_calls
        self._telemetry_ctx = telemetry_ctx

    def agent(self, state: ClaimState) -> dict[str, Any]:
        """Invoke the LLM with tools and the current conversation state."""
        check_cancelled()
        messages: list[AnyMessage] = [
            SystemMessage(content=state.get("system_prompt", "")),
            *state["messages"],
        ]
        started = time.perf_counter()
        response = _invoke_with_retries(self._model_with_tools, messages)
        duration = time.perf_counter() - started
        check_cancelled()
        if not isinstance(response, AIMessage):
            response = AIMessage(content=str(response))
        _record_llm_call_telemetry(
            _ModelCallMeta(state["claim_id"], "agent", duration),
            response,
            self._telemetry_ctx,
        )
        called = [
            str(call.get("name", ""))
            for call in (response.tool_calls or [])
            if call.get("name")
        ]
        self._telemetry_ctx.tool_calls_count += len(called)
        return {
            "messages": [response],
            "model_calls": int(state.get("model_calls", 0)) + 1,
            "tool_names": called,
        }

    def decide(self, state: ClaimState) -> dict[str, Any]:
        """Produce a structured ClaimDecision and record it idempotently."""
        check_cancelled()
        claim_id = state["claim_id"]
        started = time.perf_counter()
        structured, raw_msg = _extract_structured_decision(
            self._llm, state.get("system_prompt", ""), list(state["messages"])
        )
        duration = time.perf_counter() - started
        check_cancelled()
        _record_llm_call_telemetry(
            _ModelCallMeta(claim_id, "decide", duration),
            raw_msg,
            self._telemetry_ctx,
        )
        final_decision = structured.decision
        final_payout = (
            round(float(structured.payout), 2) if final_decision == "approve" else 0.0
        )
        if final_decision == "approve" and final_payout <= 0:
            final_decision = "decline"
            final_payout = 0.0

        with get_backend_client() as client:
            res = client.post(
                f"/api/claims/{claim_id}/decision",
                json={
                    "decision": final_decision,
                    "payout": final_payout,
                    "policy_section": structured.policy_section,
                    "reason": structured.rationale,
                },
            )
            res.raise_for_status()
            payload = res.json()
            needs_sign_off = bool(payload.get("needs_sign_off", False))
            if needs_sign_off and not self._telemetry_ctx.is_eval:
                inbox_res = client.post(
                    f"/api/claims/{claim_id}/inbox",
                    json={
                        "kind": "approval",
                        "prompt_title": (
                            f"Approve payout for {claim_id} (${final_payout:,.2f})"
                        ),
                        "prompt_body": structured.rationale,
                        "proposed_payout": final_payout,
                        "policy_section": structured.policy_section,
                    },
                )
                inbox_res.raise_for_status()

        return {
            "decision": final_decision,
            "payout": final_payout,
            "policy_section": structured.policy_section,
            "rationale": structured.rationale,
            "needs_sign_off": needs_sign_off,
        }

    def after_decide(self, state: ClaimState) -> Literal["approval", "pay", "__end__"]:
        """Route approved claims; eval over-limit approvals finish without pausing."""
        if state.get("decision") != "approve" or float(state.get("payout", 0.0)) <= 0:
            return "__end__"
        if state.get("needs_sign_off"):
            return "__end__" if self._telemetry_ctx.is_eval else "approval"
        return "pay"

    def after_agent(
        self, state: ClaimState
    ) -> Literal["tools", "queue_question", "decide"]:
        """Route to tools, handler question queue, or structured decision."""
        if int(state.get("model_calls", 0)) >= self._max_calls:
            return "decide"
        last_msg = state["messages"][-1]
        tool_calls = list(getattr(last_msg, "tool_calls", None) or [])
        if not tool_calls:
            return "decide"
        if not self._telemetry_ctx.is_eval and any(
            call.get("name") == "ask_handler" for call in tool_calls
        ):
            return "queue_question"
        return "tools"


def _make_screen_claim_node(
    screener_llm: BaseChatModel,
    telemetry_ctx: RunTelemetryContext,
) -> Any:
    """Build the first-node prompt-injection security check outside versioned config."""

    def _node(state: ClaimState) -> Command[Literal["load_context", "__end__"]]:
        check_cancelled()
        claim_id = state["claim_id"]
        with get_backend_client() as client:
            claim_res = client.get(f"/api/claims/{claim_id}")
            claim_res.raise_for_status()
            claim_data: dict[str, Any] = claim_res.json()

        cfg = get_agent_config()
        screener_effort = cfg.screener_reasoning_effort or "default"

        def _on_call(raw_msg: Any, duration: float) -> None:
            _record_llm_call_telemetry(
                _ModelCallMeta(
                    claim_id=claim_id,
                    node_name="screen_claim",
                    duration_seconds=duration,
                    model_name=cfg.screener_model_name,
                    reasoning_effort=screener_effort,
                ),
                raw_msg,
                telemetry_ctx,
            )

        screening = screen_claim_submission(
            screener_llm, claim_data, on_model_call=_on_call
        )
        check_cancelled()
        if screening.instructions_found:
            with get_backend_client() as client:
                log_step(
                    client,
                    f"Security check flagged hidden instructions: {screening.reason}",
                    claim_id,
                )
                dec_res = client.post(
                    f"/api/claims/{claim_id}/decision",
                    json={
                        "decision": "refer",
                        "payout": 0.0,
                        "policy_section": SECURITY_CHECK_SECTION,
                        "reason": screening.reason,
                    },
                )
                dec_res.raise_for_status()
            return Command(
                goto="__end__",
                update={
                    "decision": "refer",
                    "payout": 0.0,
                    "policy_section": SECURITY_CHECK_SECTION,
                    "rationale": screening.reason,
                    "needs_sign_off": False,
                },
            )

        with get_backend_client() as client:
            log_step(
                client,
                f"Security check passed: {screening.reason}",
                claim_id,
            )
        return Command(goto="load_context", update={})

    return _node


def _make_load_context_node(
    instructions_override: str | None,
    system_prompt_override: str | None = None,
) -> Any:
    """Build a load_context node bound to optional preloaded prompt or instructions."""

    def _node(state: ClaimState) -> dict[str, Any]:
        check_cancelled()
        if state.get("messages") and state.get("system_prompt"):
            return {}
        claim_id = state["claim_id"]
        system_prompt = (
            system_prompt_override
            if system_prompt_override is not None
            else fetch_claim_system_prompt(instructions_override)
        )
        user_prompt, claim_items = _build_initial_context(claim_id)
        check_cancelled()
        return {
            "system_prompt": system_prompt,
            "claim_items": claim_items,
            "messages": [HumanMessage(content=user_prompt)],
            "model_calls": 0,
            "tool_names": [],
        }

    return _node


def build_claim_graph(
    llm: BaseChatModel,
    checkpointer: BaseCheckpointSaver[Any],
    telemetry_ctx: RunTelemetryContext | None = None,
    screener_llm: BaseChatModel | None = None,
) -> CompiledStateGraph[Any, Any, Any, Any]:
    """Compile the hand-written LangGraph StateGraph for one claim."""
    active_ctx = telemetry_ctx or _default_telemetry_context()
    active_screener = screener_llm or PassingScreenerStub(messages=iter([]))
    model_nodes = _ModelNodes(
        llm,
        max_calls=get_agent_config().max_model_calls,
        telemetry_ctx=active_ctx,
    )
    builder = StateGraph(ClaimState)
    builder.add_node(
        "screen_claim",
        _make_screen_claim_node(active_screener, active_ctx),
        destinations=("load_context", END),
    )
    builder.add_node(
        "load_context",
        _make_load_context_node(
            active_ctx.instructions_override,
            active_ctx.system_prompt_override,
        ),
    )
    builder.add_node("agent", model_nodes.agent)
    builder.add_node("tools", tools_node)
    builder.add_node("queue_question", queue_question_node)
    builder.add_node("ask_human", ask_human_node)
    builder.add_node("decide", model_nodes.decide)
    builder.add_node("approval", approval_node)
    builder.add_node("pay", pay_node)

    builder.add_edge(START, "screen_claim")
    builder.add_edge("load_context", "agent")
    builder.add_conditional_edges(
        "agent", model_nodes.after_agent, ["tools", "queue_question", "decide"]
    )
    builder.add_edge("tools", "agent")
    builder.add_edge("queue_question", "ask_human")
    builder.add_edge("ask_human", "agent")
    builder.add_conditional_edges(
        "decide", model_nodes.after_decide, ["approval", "pay", END]
    )
    builder.add_edge("pay", END)

    return builder.compile(checkpointer=checkpointer)
