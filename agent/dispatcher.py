"""No-LLM LangGraph swarm dispatcher fanning out claims with bounded concurrency."""

import operator
import threading
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated, Any, TypedDict

from langchain_core.exceptions import ModelRateLimitError, ModelTimeoutError
from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy, Send

from agent import main as agent_main
from agent.cancellation import (
    ClaimCancelledError,
    RunCancellationToken,
    use_cancel_token,
)
from agent.checkpointer import delete_thread
from agent.tools import get_backend_client, log_step
from agent.tracing import flush_traces

MAX_SWARM_CONCURRENCY = 25
DEFAULT_RETRY_MAX_ATTEMPTS = 3
DEFAULT_RETRY_INITIAL_INTERVAL = 2.0


class DispatchState(TypedDict):
    """State carried by the no-LLM swarm dispatcher graph for one pass."""

    claims: list[str]
    results: Annotated[list[dict[str, Any]], operator.add]


class WorkerInput(TypedDict):
    """Input sent via LangGraph Send to one claim worker node."""

    claim_id: str


@dataclass(frozen=True)
class DispatchOptions:
    """Configuration options for executing a swarm dispatch or evaluation run."""

    concurrency: int = 3
    run_id: str | None = None
    is_eval: bool = False
    claim_ids: list[str] | None = None
    skip_claim_ids: frozenset[str] = field(default_factory=frozenset)
    llm: BaseChatModel | None = None
    screener_llm: BaseChatModel | None = None
    checkpointer: BaseCheckpointSaver[Any] | None = None
    cancel_token: RunCancellationToken | None = None
    retry_max_attempts: int = DEFAULT_RETRY_MAX_ATTEMPTS
    retry_initial_interval: float = DEFAULT_RETRY_INITIAL_INTERVAL
    on_claim_start: Callable[[str], None] | None = None
    on_claim_finish: Callable[[str], None] | None = None
    config_version: int | None = None
    runtime_config: dict[str, Any] | None = None
    extra_tags: tuple[str, ...] = ()
    should_stop: Callable[[], bool] | None = None


def _select_dispatchable_claims(skip_claim_ids: frozenset[str]) -> list[str]:
    """Fetch in-progress and waiting operational claims, oldest submitted first."""
    with get_backend_client() as client:
        res = client.get("/api/claims")
        res.raise_for_status()
        claims: list[dict[str, Any]] = res.json()

    candidates = [
        c
        for c in claims
        if not c.get("is_eval_copy")
        and c.get("status") in ("in_progress", "waiting")
        and str(c.get("claim_id", "")) not in skip_claim_ids
    ]
    candidates.sort(
        key=lambda c: (
            0 if c.get("status") == "in_progress" else 1,
            str(c.get("submitted_on") or ""),
            str(c.get("claim_id") or ""),
        )
    )
    return [str(c["claim_id"]) for c in candidates]


def _resolve_claim_thread_id(claim_id: str) -> str:
    """Resolve a claim's persisted thread_id from the backend (default: claim_id)."""
    with suppress(Exception), get_backend_client() as client:
        res = client.get(f"/api/claims/{claim_id}")
        if res.is_success:
            return str(res.json().get("thread_id") or claim_id)
    return claim_id


def _record_non_transient_failure(
    claim_id: str,
    error_text: str,
    checkpointer: BaseCheckpointSaver[Any] | None,
) -> str:
    """Clear the claim's checkpoint thread and report a non-transient failure."""
    thread_id = _resolve_claim_thread_id(claim_id)
    with suppress(Exception):
        delete_thread(thread_id, checkpointer=checkpointer)
    with suppress(Exception), get_backend_client() as client:
        res = client.post(
            f"/api/claims/{claim_id}/fail",
            json={"error": error_text},
        )
        if res.is_success:
            status = str(res.json().get("status") or "left_for_handler")
            return "retry_waiting" if status == "waiting" else "left_for_handler"
    return "left_for_handler"


def _log_transient_exhausted(claim_id: str, error_text: str) -> None:
    """Record a step noting retries ran out while leaving the claim in_progress."""
    with suppress(Exception), get_backend_client() as client:
        log_step(
            client,
            (
                f"Rate limit or timeout retries exhausted ({error_text}); "
                "left in progress for next dispatch"
            ),
            claim_id,
        )


def _record_result(
    collected: list[dict[str, Any]],
    lock: threading.Lock,
    entry: dict[str, Any],
) -> dict[str, list[dict[str, Any]]]:
    """Append a worker outcome to both the thread-safe collector and graph state."""
    with lock:
        collected.append(entry)
    return {"results": [entry]}


class _SwarmPass:
    """Encapsulates one compiled LangGraph fan-out pass for a swarm dispatch."""

    def __init__(
        self,
        options: DispatchOptions,
        explicit_claims: list[str] | None,
    ) -> None:
        self._options = options
        self._explicit_claims = explicit_claims
        self._lock = threading.Lock()
        self.collected: list[dict[str, Any]] = []
        self._handled_transient: set[str] = set()
        runtime_cfg = options.runtime_config
        if runtime_cfg is None:
            with suppress(Exception):
                runtime_cfg = agent_main.fetch_runtime_config(options.config_version)
        preloaded_prompt: str | None = None
        with suppress(Exception):
            instr_override = (
                str(runtime_cfg["instructions"])
                if runtime_cfg is not None and "instructions" in runtime_cfg
                else None
            )
            preloaded_prompt = agent_main.fetch_claim_system_prompt(instr_override)
        self._run_opts = agent_main.ClaimRunOptions(
            llm=options.llm,
            screener_llm=options.screener_llm,
            checkpointer=options.checkpointer,
            run_id=options.run_id,
            is_eval=options.is_eval,
            config_version=options.config_version,
            runtime_config=runtime_cfg,
            system_prompt=preloaded_prompt,
            trace_options=agent_main.ClaimTraceOptions(
                tags=list(options.extra_tags),
                flush=False,
            ),
        )

    def _emit(self, entry: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
        """Record a worker outcome into the collector and LangGraph state."""
        return _record_result(self.collected, self._lock, entry)

    def list_claims(self, state: DispatchState) -> dict[str, Any]:
        """Choose the claims to work in this dispatcher pass."""
        _ = state
        if self._explicit_claims is not None:
            selected = [
                cid
                for cid in dict.fromkeys(self._explicit_claims)
                if cid not in self._options.skip_claim_ids
            ]
            return {"claims": selected}
        return {"claims": _select_dispatchable_claims(self._options.skip_claim_ids)}

    def fan_out(self, state: DispatchState) -> list[Send] | str:
        """Fan out one Send per claim to work_claim, or END when empty."""
        if not state["claims"]:
            return END
        return [Send("work_claim", {"claim_id": cid}) for cid in state["claims"]]

    def _run_one_claim(self, claim_id: str, started: str) -> dict[str, Any]:
        """Invoke the single harness seam and format the worker outcome."""
        with use_cancel_token(self._options.cancel_token):
            metrics = agent_main.work_claim_for_run(
                claim_id,
                run_id=self._options.run_id,
                is_eval=self._options.is_eval,
                run_options=self._run_opts,
            )
        claim = metrics.claim or {}
        outcome = "interrupted" if metrics.interrupted else "completed"
        return self._emit(
            {
                "claim_id": claim_id,
                "outcome": outcome,
                "status": claim.get("status"),
                "decision": claim.get("decision"),
                "payout": claim.get("payout"),
                "reply": metrics.reply,
                "started": started,
                "finished": datetime.now(UTC).isoformat(),
            }
        )

    def work_claim(self, state: WorkerInput) -> dict[str, Any]:
        """Work a single claim via the harness seam with retry/error boundaries."""
        claim_id = str(state["claim_id"])
        started = datetime.now(UTC).isoformat()
        token = self._options.cancel_token
        if (token is not None and token.is_cancelled()) or (
            self._options.should_stop is not None and self._options.should_stop()
        ):
            return self._emit(
                {
                    "claim_id": claim_id,
                    "outcome": "cancelled",
                    "started": started,
                    "finished": datetime.now(UTC).isoformat(),
                }
            )
        if self._options.on_claim_start is not None:
            self._options.on_claim_start(claim_id)
        try:
            return self._run_one_claim(claim_id, started)
        except (ModelRateLimitError, ModelTimeoutError):
            raise
        except ClaimCancelledError:
            return self._emit(
                {
                    "claim_id": claim_id,
                    "outcome": "cancelled",
                    "started": started,
                    "finished": datetime.now(UTC).isoformat(),
                }
            )
        except Exception as exc:
            outcome = _record_non_transient_failure(
                claim_id, str(exc), self._options.checkpointer
            )
            return self._emit(
                {
                    "claim_id": claim_id,
                    "outcome": outcome,
                    "error": str(exc),
                    "started": started,
                    "finished": datetime.now(UTC).isoformat(),
                }
            )
        finally:
            if self._options.on_claim_finish is not None:
                self._options.on_claim_finish(claim_id)

    def handle_worker_error(
        self, state: WorkerInput, config: RunnableConfig
    ) -> dict[str, Any]:
        """Leave claim in_progress without stopping dispatch when retries run out."""
        claim_id = str(state["claim_id"])
        err = config.get("configurable", {}).get("__pregel_node_error")
        err_text = str(err) if err is not None else "rate limit or timeout"
        with self._lock:
            self._handled_transient.add(claim_id)
        _log_transient_exhausted(claim_id, err_text)
        now = datetime.now(UTC).isoformat()
        return self._emit(
            {
                "claim_id": claim_id,
                "outcome": "in_progress",
                "error": err_text,
                "started": now,
                "finished": now,
            }
        )

    def run(self) -> list[dict[str, Any]]:
        """Compile and invoke the no-LLM StateGraph with max_concurrency=N."""
        retry_policy = RetryPolicy(
            retry_on=(ModelRateLimitError, ModelTimeoutError),
            max_attempts=max(1, self._options.retry_max_attempts),
            initial_interval=max(0.0, self._options.retry_initial_interval),
            backoff_factor=2.0,
        )
        builder = StateGraph(DispatchState)
        builder.add_node("list_claims", self.list_claims)
        builder.add_node(
            "work_claim",
            self.work_claim,
            retry_policy=retry_policy,
            error_handler=self.handle_worker_error,
        )
        builder.add_edge(START, "list_claims")
        builder.add_conditional_edges("list_claims", self.fan_out, ["work_claim", END])
        builder.add_edge("work_claim", END)
        graph = builder.compile()

        max_conc = max(1, min(MAX_SWARM_CONCURRENCY, int(self._options.concurrency)))
        try:
            graph.invoke(
                {"claims": [], "results": []},
                {"max_concurrency": max_conc},
            )
        except (ModelRateLimitError, ModelTimeoutError):
            with self._lock:
                if not self._handled_transient:
                    raise
        return self.collected


def _run_dispatcher_pass(
    options: DispatchOptions,
    explicit_claims: list[str] | None,
) -> list[dict[str, Any]]:
    """Build and invoke one pass of the LangGraph StateGraph swarm dispatcher."""
    return _SwarmPass(options, explicit_claims).run()


def dispatch_claims(options: DispatchOptions | None = None) -> list[dict[str, Any]]:
    """Run the no-LLM swarm dispatcher, retrying first-time failed claims once."""
    opts = options or DispatchOptions()
    try:
        first_pass = _run_dispatcher_pass(opts, opts.claim_ids)
        retry_ids = [
            str(item["claim_id"])
            for item in first_pass
            if item.get("outcome") == "retry_waiting"
        ]
        if not retry_ids:
            return first_pass
        if opts.cancel_token is not None and opts.cancel_token.is_cancelled():
            return first_pass

        second_pass = _run_dispatcher_pass(opts, retry_ids)
        final_by_id = {str(item["claim_id"]): item for item in first_pass}
        for item in second_pass:
            final_by_id[str(item["claim_id"])] = item
        return list(final_by_id.values())
    finally:
        flush_traces()
