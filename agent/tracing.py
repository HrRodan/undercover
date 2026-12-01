"""Centralized Langfuse tracing, session propagation, and usage helpers."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Literal

from langchain_core.callbacks import BaseCallbackManager
from langchain_core.runnables import RunnableConfig
from langfuse import Langfuse, get_client, propagate_attributes
from langfuse.langchain import CallbackHandler

from agent.config import get_agent_config

ObservationKind = Literal[
    "span",
    "agent",
    "tool",
    "chain",
    "retriever",
    "evaluator",
    "guardrail",
]
_MAX_ATTR_LEN = 200


class NoOpObservation:
    """Lightweight no-op observation returned when Langfuse tracing is disabled."""

    def update(self, **_kwargs: Any) -> None:
        """Accept observation updates without side effects."""


@dataclass(frozen=True)
class TraceSpec:
    """Structured Langfuse observation and trace-level propagation attributes."""

    name: str
    as_type: ObservationKind = "span"
    session_id: str | None = None
    user_id: str | None = None
    tags: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    trace_name: str | None = None
    input_data: Any = None
    version: str | None = None


def is_tracing_enabled() -> bool:
    """Return True when Langfuse tracing is active for the current process."""
    return get_agent_config().langfuse_enabled


def get_langfuse_client() -> Langfuse | None:
    """Return the active Langfuse client, or None when tracing is disabled."""
    if not is_tracing_enabled():
        return None
    return get_client()


def build_langfuse_callback() -> CallbackHandler | None:
    """Build a LangChain CallbackHandler when Langfuse tracing is enabled."""
    if not is_tracing_enabled():
        return None
    return CallbackHandler()


def _clean_attr(value: str | None) -> str | None:
    """Truncate and sanitize a string attribute to Langfuse's 200-char limit."""
    if not value:
        return None
    ascii_val = value.encode("ascii", errors="ignore").decode("ascii").strip()
    return ascii_val[:_MAX_ATTR_LEN] if ascii_val else None


def _propagate_metadata(metadata: dict[str, Any]) -> dict[str, str] | None:
    """Coerce compact metadata values into Langfuse-safe strings."""
    cleaned: dict[str, str] = {}
    for key, val in metadata.items():
        if val is None:
            continue
        text = _clean_attr(str(val))
        if text is not None:
            cleaned[key] = text
    return cleaned or None


def attach_langfuse_callback(
    invoke_config: RunnableConfig,
    parent_config: RunnableConfig | None = None,
) -> RunnableConfig:
    """Attach a deduplicated Langfuse CallbackHandler to a LangChain config."""
    callbacks: list[Any] = []
    parent_cbs = parent_config.get("callbacks") if parent_config else None
    if isinstance(parent_cbs, BaseCallbackManager):
        callbacks.extend(parent_cbs.handlers)
    elif isinstance(parent_cbs, list):
        callbacks.extend(parent_cbs)
    elif parent_cbs is not None:
        callbacks.append(parent_cbs)

    has_langfuse_cb = any(isinstance(cb, CallbackHandler) for cb in callbacks)
    if not has_langfuse_cb:
        cb = build_langfuse_callback()
        if cb is not None:
            callbacks.append(cb)

    if callbacks:
        invoke_config["callbacks"] = callbacks
    return invoke_config


@contextmanager
def traced_span(spec: TraceSpec) -> Iterator[Any]:
    """Open a Langfuse observation and propagate session, user, and tag attributes."""
    client = get_langfuse_client()
    if client is None:
        yield NoOpObservation()
        return

    cfg = get_agent_config()
    clean_tags = [t for raw in spec.tags if (t := _clean_attr(raw)) is not None] or None
    with (
        client.start_as_current_observation(
            name=spec.name,
            as_type=spec.as_type,
            input=spec.input_data,
            metadata=spec.metadata or None,
            version=_clean_attr(spec.version),
        ) as observation,
        propagate_attributes(
            session_id=_clean_attr(spec.session_id),
            user_id=_clean_attr(spec.user_id),
            tags=clean_tags,
            metadata=_propagate_metadata(spec.metadata),
            trace_name=_clean_attr(spec.trace_name),
            environment=cfg.langfuse_environment,
            version=_clean_attr(spec.version),
        ),
    ):
        yield observation


def extract_llm_usage(messages: list[Any]) -> dict[str, Any]:
    """Extract LLM token usage, call count, and OpenRouter cost from messages."""
    llm_cost = 0.0
    input_tokens = 0
    output_tokens = 0
    total_tokens = 0
    model_calls = 0

    for msg in messages:
        if getattr(msg, "type", None) != "ai":
            continue
        model_calls += 1
        resp_meta = getattr(msg, "response_metadata", None) or {}
        token_usage = resp_meta.get("token_usage") or {}
        if isinstance(token_usage, dict):
            llm_cost += float(token_usage.get("cost") or 0.0)

        usage_meta = getattr(msg, "usage_metadata", None) or {}
        if isinstance(usage_meta, dict) and usage_meta:
            input_tokens += int(usage_meta.get("input_tokens") or 0)
            output_tokens += int(usage_meta.get("output_tokens") or 0)
            total_tokens += int(usage_meta.get("total_tokens") or 0)
        elif isinstance(token_usage, dict):
            input_tokens += int(token_usage.get("prompt_tokens") or 0)
            output_tokens += int(token_usage.get("completion_tokens") or 0)
            total_tokens += int(token_usage.get("total_tokens") or 0)

    return {
        "llm_cost": round(llm_cost, 6),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "model_calls": model_calls,
    }


def flush_traces() -> None:
    """Flush buffered Langfuse observations when tracing is enabled."""
    client = get_langfuse_client()
    if client is not None:
        client.flush()
