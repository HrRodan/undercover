"""Parallel 25-worker Claim Agent dispatcher, lock registry, and crash recovery."""

import ssl
import threading
from concurrent.futures import Future, ThreadPoolExecutor, wait
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver

from agent import main as agent_main
from agent.checkpointer import delete_thread, get_checkpointer
from agent.config import get_agent_config
from agent.graph import build_claim_graph
from agent.tools import MAX_ATTEMPTS_BEFORE_HANDLER, get_backend_client


def _warm_ssl() -> None:
    """Prime OpenSSL on the main thread before spawning parallel worker threads."""
    try:
        ssl.create_default_context()
    except ssl.SSLError:
        ssl.create_default_context()


_warm_ssl()


def _record_claim_failure(claim_id: str, error_text: str) -> dict[str, Any] | None:
    """Record a failed attempt in the backend and return the updated claim."""
    try:
        with get_backend_client() as client:
            res = client.post(
                f"/api/claims/{claim_id}/fail",
                json={"error": error_text},
            )
            if res.is_success:
                data: dict[str, Any] = res.json()
                return data
    except Exception:
        return None
    return None


def _resolve_thread_id(claim_id: str) -> str:
    """Fetch a claim's persisted thread_id from the backend (default: claim_id)."""
    try:
        with get_backend_client() as client:
            res = client.get(f"/api/claims/{claim_id}")
            if res.is_success:
                return str(res.json().get("thread_id") or claim_id)
    except Exception:
        return claim_id
    return claim_id


class ClaimAgentRunner:
    """Thread-safe parallel runner executing up to max_concurrency claim graphs."""

    def __init__(
        self,
        max_concurrency: int | None = None,
        llm: BaseChatModel | None = None,
        checkpointer: BaseCheckpointSaver[Any] | None = None,
    ) -> None:
        """Initialize the worker pool and per-claim concurrency lock set."""
        cfg = get_agent_config()
        self._max_concurrency = max(1, max_concurrency or cfg.max_concurrency)
        self._llm = llm
        self._checkpointer = checkpointer
        self._executor = ThreadPoolExecutor(
            max_workers=self._max_concurrency,
            thread_name_prefix="claim-worker",
        )
        self._lock = threading.Lock()
        self._active_claims: set[str] = set()
        self._futures: dict[str, Future[str]] = {}

    @property
    def max_concurrency(self) -> int:
        """Return the configured maximum concurrent worker count."""
        return self._max_concurrency

    def get_status(self) -> dict[str, Any]:
        """Return live worker count, max concurrency, and active claim IDs."""
        with self._lock:
            active = sorted(self._active_claims)
        return {
            "status": "ok",
            "active_workers": len(active),
            "max_concurrency": self._max_concurrency,
            "active_claims": active,
        }

    def _claim_saver(self) -> BaseCheckpointSaver[Any]:
        """Return the injected or process-wide checkpointer."""
        return self._checkpointer or get_checkpointer()

    def _run_claim_worker(self, claim_id: str) -> str:
        """Run one claim with up to MAX_ATTEMPTS_BEFORE_HANDLER attempts on error."""
        saver = self._claim_saver()
        thread_id = _resolve_thread_id(claim_id)
        try:
            for _ in range(MAX_ATTEMPTS_BEFORE_HANDLER):
                try:
                    metrics = agent_main.run_claim_with_metrics(
                        claim_id,
                        thread_id=thread_id,
                        llm=self._llm,
                        checkpointer=saver,
                        trace_options=agent_main.ClaimTraceOptions(
                            tags=["service"],
                            flush=True,
                        ),
                    )
                    return metrics.reply
                except Exception as exc:
                    delete_thread(thread_id, checkpointer=saver)
                    failed = _record_claim_failure(claim_id, str(exc))
                    if failed is None or failed.get("status") != "waiting":
                        return f"{claim_id}: failed ({exc})"
            return f"{claim_id}: left for handler"
        finally:
            with self._lock:
                self._active_claims.discard(claim_id)
                self._futures.pop(claim_id, None)

    def _resume_claim_worker(
        self, claim_id: str, resume_payload: dict[str, Any]
    ) -> str:
        """Resume a paused claim graph after a handler responds in the Inbox."""
        saver = self._claim_saver()
        thread_id = _resolve_thread_id(claim_id)
        try:
            metrics = agent_main.resume_claim(
                claim_id,
                resume_payload=resume_payload,
                thread_id=thread_id,
                run_options=agent_main.ClaimRunOptions(
                    llm=self._llm,
                    checkpointer=saver,
                    trace_options=agent_main.ClaimTraceOptions(
                        tags=["service", "inbox-resume"],
                        flush=True,
                    ),
                ),
            )
            return metrics.reply
        except Exception as exc:
            _record_claim_failure(claim_id, f"Resume failed: {exc}")
            return f"{claim_id}: resume failed ({exc})"
        finally:
            with self._lock:
                self._active_claims.discard(claim_id)
                self._futures.pop(claim_id, None)

    def submit_claims(self, claim_ids: list[str]) -> list[str]:
        """Schedule claim IDs for parallel execution, skipping already active ones."""
        accepted: list[str] = []
        with self._lock:
            for cid in dict.fromkeys(claim_ids):
                if cid in self._active_claims:
                    continue
                self._active_claims.add(cid)
                self._futures[cid] = self._executor.submit(self._run_claim_worker, cid)
                accepted.append(cid)
        return accepted

    def submit_resume(self, claim_id: str, resume_payload: dict[str, Any]) -> bool:
        """Schedule a claim resume in the worker pool if not already running."""
        with self._lock:
            if claim_id in self._active_claims:
                return False
            self._active_claims.add(claim_id)
            self._futures[claim_id] = self._executor.submit(
                self._resume_claim_worker, claim_id, resume_payload
            )
        return True

    def run_claims_blocking(self, claim_ids: list[str]) -> list[str]:
        """Run the specified claims in parallel and wait until all finish."""
        accepted = self.submit_claims(claim_ids)
        with self._lock:
            futures = [self._futures[cid] for cid in accepted if cid in self._futures]
        if futures:
            wait(futures)
        return [fut.result() for fut in futures]

    def wait_all(self, timeout: float | None = None) -> None:
        """Wait for all currently scheduled worker futures to complete."""
        with self._lock:
            futures = list(self._futures.values())
        if futures:
            wait(futures, timeout=timeout)

    def reset_threads(self, claim_ids: list[str]) -> int:
        """Delete checkpointer threads for the given claim IDs."""
        saver = self._claim_saver()
        count = 0
        for cid in dict.fromkeys(claim_ids):
            delete_thread(cid, checkpointer=saver)
            count += 1
        return count

    def recover_pending_claims(self) -> list[str]:
        """Resume any in-progress claims left by a restart or offline inbox response."""
        try:
            with get_backend_client() as client:
                claims_res = client.get("/api/claims")
                inbox_res = client.get("/api/inbox")
                if claims_res.is_error or inbox_res.is_error:
                    return []
                claims: list[dict[str, Any]] = claims_res.json()
                inbox_items: list[dict[str, Any]] = inbox_res.json()
        except Exception:
            return []

        latest_resolved: dict[str, dict[str, Any]] = {}
        for item in inbox_items:
            cid = str(item.get("claim_id", ""))
            if item.get("status") == "resolved" and cid not in latest_resolved:
                latest_resolved[cid] = item

        saver = self._claim_saver()
        graph = build_claim_graph(self._llm or agent_main.model(), saver)
        recovered: list[str] = []

        for claim in claims:
            if claim.get("status") != "in_progress":
                continue
            cid = str(claim["claim_id"])
            tid = str(claim.get("thread_id") or cid)
            state_cfg: RunnableConfig = {"configurable": {"thread_id": tid}}
            snapshot = graph.get_state(state_cfg)
            if snapshot.interrupts and cid in latest_resolved:
                resolved = latest_resolved[cid]
                payload = {
                    "action": resolved.get("resolution_action") or "approve",
                    "handler_id": resolved.get("handler_id") or "",
                    "handler_name": resolved.get("handler_name") or "",
                    "note": resolved.get("handler_note") or "",
                    "inbox_item_id": resolved.get("id"),
                }
                if self.submit_resume(cid, payload):
                    recovered.append(cid)
            elif self.submit_claims([cid]):
                recovered.append(cid)
        return recovered

    def shutdown(self, *, wait_for_tasks: bool = True) -> None:
        """Shut down the worker thread pool."""
        self._executor.shutdown(wait=wait_for_tasks)


_RUNNER_LOCK = threading.Lock()
_RUNNER_STATE: dict[str, ClaimAgentRunner | None] = {"runner": None}


def get_runner() -> ClaimAgentRunner:
    """Return the process-wide parallel ClaimAgentRunner singleton."""
    with _RUNNER_LOCK:
        runner = _RUNNER_STATE["runner"]
        if runner is None:
            runner = ClaimAgentRunner()
            _RUNNER_STATE["runner"] = runner
        return runner
