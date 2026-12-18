"""Parallel 25-worker Claim Agent dispatcher, lock registry, and crash recovery."""

import ssl
import threading
import uuid
from concurrent.futures import Future, ThreadPoolExecutor, wait
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.types import Command

from agent import dispatcher, improver, improver_api
from agent import main as agent_main
from agent.cancellation import (
    ClaimCancelledError,
    RunCancellationToken,
    use_cancel_token,
)
from agent.checkpointer import delete_thread, new_checkpointer
from agent.config import get_agent_config
from agent.graph import build_claim_graph
from agent.tools import MAX_ATTEMPTS_BEFORE_HANDLER, get_backend_client


class ActiveRunConflictError(Exception):
    """Raised when starting a dispatch or evaluation while another run is active."""


@dataclass(frozen=True)
class _AutoSessionSpec:
    """Parameters for running a background multi-round Auto Mode session."""

    session_id: str
    target_rounds: int
    allow_auto_recipe: bool
    handler_id: str
    handler_name: str
    token: RunCancellationToken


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
        improver_llm: BaseChatModel | None = None,
        screener_llm: BaseChatModel | None = None,
    ) -> None:
        """Initialize the worker pool and per-claim concurrency lock set."""
        cfg = get_agent_config()
        self._max_concurrency = max(1, max_concurrency or cfg.max_concurrency)
        self._llm = llm
        self._screener_llm = screener_llm
        self._improver_llm = improver_llm
        self._checkpointer = checkpointer
        self._executor = ThreadPoolExecutor(
            max_workers=self._max_concurrency,
            thread_name_prefix="claim-worker",
        )
        self._lock = threading.Lock()
        self._active_claims: set[str] = set()
        self._running_claims: set[str] = set()
        self._resuming_claims: set[str] = set()
        self._futures: dict[str, Future[str]] = {}
        self._cancel_tokens: dict[str, RunCancellationToken] = {}
        self._active_run_id: str | None = None
        self._active_run_kind: str | None = None
        self._active_run_cancel: RunCancellationToken | None = None
        self._active_run_thread: threading.Thread | None = None

    @property
    def max_concurrency(self) -> int:
        """Return the configured maximum concurrent worker count."""
        return self._max_concurrency

    def get_status(self) -> dict[str, Any]:
        """Return live running worker count, queued count, and active claim IDs."""
        with self._lock:
            running = sorted(self._running_claims)
            active = sorted(self._active_claims)
            active_run_id = self._active_run_id
            active_run_kind = self._active_run_kind
        return {
            "status": "ok",
            "active_workers": len(running),
            "queued_claims": max(0, len(active) - len(running)),
            "max_concurrency": self._max_concurrency,
            "active_claims": active,
            "active_run_id": active_run_id,
            "active_run_kind": active_run_kind,
        }

    def _claim_saver(self) -> BaseCheckpointSaver[Any]:
        """Return the injected checkpointer or a fresh per-run PostgresSaver."""
        return self._checkpointer or new_checkpointer()

    def _mark_swarm_claim_start(self, claim_id: str) -> None:
        """Track a claim as actively running inside the LangGraph swarm dispatcher."""
        with self._lock:
            self._active_claims.add(claim_id)
            self._running_claims.add(claim_id)

    def _mark_swarm_claim_finish(self, claim_id: str) -> None:
        """Remove a finished swarm claim from active worker tracking."""
        with self._lock:
            self._running_claims.discard(claim_id)
            if claim_id not in self._cancel_tokens:
                self._active_claims.discard(claim_id)

    def _release_claim_slot(self, claim_id: str, token: RunCancellationToken) -> None:
        """Release active claim tracking only if this token still owns the slot."""
        with self._lock:
            if self._cancel_tokens.get(claim_id) is token:
                self._active_claims.discard(claim_id)
                self._running_claims.discard(claim_id)
                self._resuming_claims.discard(claim_id)
                self._futures.pop(claim_id, None)
                self._cancel_tokens.pop(claim_id, None)

    def _run_claim_worker(self, claim_id: str, token: RunCancellationToken) -> str:
        """Run one claim with up to MAX_ATTEMPTS_BEFORE_HANDLER attempts on error."""
        if token.is_cancelled():
            self._release_claim_slot(claim_id, token)
            return f"{claim_id}: stopped"
        with self._lock:
            if self._cancel_tokens.get(claim_id) is token:
                self._running_claims.add(claim_id)
        saver = self._claim_saver()
        thread_id = _resolve_thread_id(claim_id)
        outcome = f"{claim_id}: left for handler"
        try:
            with use_cancel_token(token):
                for _ in range(MAX_ATTEMPTS_BEFORE_HANDLER):
                    if token.is_cancelled():
                        delete_thread(thread_id, checkpointer=saver)
                        return f"{claim_id}: stopped"
                    try:
                        metrics = agent_main.work_claim_for_run(
                            claim_id,
                            run_options=agent_main.ClaimRunOptions(
                                llm=self._llm,
                                screener_llm=self._screener_llm,
                                checkpointer=saver,
                                trace_options=agent_main.ClaimTraceOptions(
                                    tags=["service"],
                                    flush=True,
                                ),
                            ),
                        )
                        return metrics.reply
                    except Exception as exc:
                        delete_thread(thread_id, checkpointer=saver)
                        if isinstance(exc, ClaimCancelledError) or token.is_cancelled():
                            return f"{claim_id}: stopped"
                        failed = _record_claim_failure(claim_id, str(exc))
                        if failed is None or failed.get("status") != "waiting":
                            outcome = f"{claim_id}: failed ({exc})"
                            break
            return outcome
        finally:
            self._release_claim_slot(claim_id, token)

    def _resume_claim_worker(
        self,
        claim_id: str,
        resume_payload: dict[str, Any],
        token: RunCancellationToken,
    ) -> str:
        """Resume a paused claim graph after a handler responds in the Inbox."""
        if token.is_cancelled():
            self._release_claim_slot(claim_id, token)
            return f"{claim_id}: stopped"
        with self._lock:
            if self._cancel_tokens.get(claim_id) is token:
                self._running_claims.add(claim_id)
        saver = self._claim_saver()
        thread_id = _resolve_thread_id(claim_id)
        try:
            with use_cancel_token(token):
                metrics = agent_main.resume_claim(
                    claim_id,
                    resume_payload=resume_payload,
                    thread_id=thread_id,
                    run_options=agent_main.ClaimRunOptions(
                        llm=self._llm,
                        screener_llm=self._screener_llm,
                        checkpointer=saver,
                        trace_options=agent_main.ClaimTraceOptions(
                            tags=["service", "inbox-resume"],
                            flush=True,
                        ),
                    ),
                )
                return metrics.reply
        except ClaimCancelledError:
            delete_thread(thread_id, checkpointer=saver)
            return f"{claim_id}: stopped"
        except Exception as exc:
            if token.is_cancelled():
                delete_thread(thread_id, checkpointer=saver)
                return f"{claim_id}: stopped"
            _record_claim_failure(claim_id, f"Resume failed: {exc}")
            return f"{claim_id}: resume failed ({exc})"
        finally:
            self._release_claim_slot(claim_id, token)

    def submit_claims(self, claim_ids: list[str]) -> list[str]:
        """Schedule claim IDs for parallel execution, skipping already active ones."""
        accepted: list[str] = []
        with self._lock:
            for cid in dict.fromkeys(claim_ids):
                if cid in self._active_claims:
                    continue
                token = RunCancellationToken()
                self._active_claims.add(cid)
                self._cancel_tokens[cid] = token
                self._futures[cid] = self._executor.submit(
                    self._run_claim_worker, cid, token
                )
                accepted.append(cid)
        return accepted

    def submit_resume(self, claim_id: str, resume_payload: dict[str, Any]) -> bool:
        """Schedule a claim resume in the worker pool if not already running."""
        with self._lock:
            if claim_id in self._active_claims:
                return False
            token = RunCancellationToken()
            self._active_claims.add(claim_id)
            self._resuming_claims.add(claim_id)
            self._cancel_tokens[claim_id] = token
            self._futures[claim_id] = self._executor.submit(
                self._resume_claim_worker, claim_id, resume_payload, token
            )
        return True

    def _finish_backend_run(self, run_id: str, status: str) -> None:
        """Notify the backend to finalize a run's aggregates and terminal status."""
        with suppress(Exception), get_backend_client() as client:
            client.post(f"/api/runs/{run_id}/finish", json={"status": status})

    def _execute_dispatch_run(
        self,
        run_id: str,
        concurrency: int,
        max_claims: int,
        token: RunCancellationToken,
    ) -> None:
        """Background thread creating and running one swarm dispatch via LangGraph."""
        final_status = "completed"
        try:
            runtime_cfg = agent_main.fetch_runtime_config()
            with self._lock:
                skip_ids = frozenset(self._resuming_claims)
            target_claims = dispatcher._select_dispatchable_claims(skip_ids)[
                :max_claims
            ]
            with get_backend_client() as client:
                res = client.post(
                    "/api/runs",
                    json={
                        "run_id": run_id,
                        "kind": "dispatch",
                        "dataset": None,
                        "tiny_only": False,
                        "concurrency": concurrency,
                        "config_version": int(runtime_cfg.get("version") or 1),
                        "model_name": str(runtime_cfg.get("model") or ""),
                        "reasoning_effort": str(
                            runtime_cfg.get("reasoning_effort") or "default"
                        ),
                        "claim_ids": target_claims,
                    },
                )
                res.raise_for_status()
            if target_claims and not token.is_cancelled():
                with self._lock:
                    self._active_claims.update(target_claims)
                dispatcher.dispatch_claims(
                    dispatcher.DispatchOptions(
                        concurrency=concurrency,
                        run_id=run_id,
                        is_eval=False,
                        claim_ids=target_claims,
                        skip_claim_ids=skip_ids,
                        llm=self._llm,
                        screener_llm=self._screener_llm,
                        checkpointer=self._checkpointer,
                        cancel_token=token,
                        on_claim_start=self._mark_swarm_claim_start,
                        on_claim_finish=self._mark_swarm_claim_finish,
                        config_version=int(runtime_cfg.get("version") or 1),
                        runtime_config=runtime_cfg,
                    )
                )
            if token.is_cancelled():
                final_status = "stopped"
        except Exception:
            final_status = "stopped" if token.is_cancelled() else "failed"
        finally:
            self._finish_backend_run(run_id, final_status)
            with self._lock:
                if self._active_run_id == run_id:
                    self._active_run_id = None
                    self._active_run_kind = None
                    self._active_run_cancel = None
                    self._active_run_thread = None
                self._active_claims = set(self._cancel_tokens.keys())

    def start_dispatch(self, concurrency: int, max_claims: int = 100) -> dict[str, Any]:
        """Start one background swarm dispatch at concurrency N, or raise 409."""
        clamped = max(1, min(dispatcher.MAX_SWARM_CONCURRENCY, int(concurrency)))
        clamped_claims = max(1, int(max_claims))
        run_id = (
            f"DSP-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
        )
        token = RunCancellationToken()
        with self._lock:
            if self._active_run_id is not None:
                raise ActiveRunConflictError(
                    f"A {self._active_run_kind} run ({self._active_run_id}) "
                    "is already running."
                )
            self._active_run_id = run_id
            self._active_run_kind = "dispatch"
            self._active_run_cancel = token
            worker = threading.Thread(
                target=self._execute_dispatch_run,
                args=(run_id, clamped, clamped_claims, token),
                name=f"dispatch-{run_id}",
                daemon=True,
            )
            self._active_run_thread = worker
        worker.start()
        return {
            "status": "accepted",
            "run_id": run_id,
            "kind": "dispatch",
            "concurrency": clamped,
            "message": (
                f"Started dispatch {run_id} for up to {clamped_claims} claims "
                f"with {clamped} parallel agents."
            ),
        }

    def _score_backend_evaluation(self, run_id: str, status: str) -> None:
        """Ask the backend to score and finalize an evaluation run."""
        with suppress(Exception), get_backend_client() as client:
            client.post(f"/api/evaluations/{run_id}/score", json={"status": status})

    def _execute_evaluation_run(
        self,
        run_id: str,
        dataset: str,
        tiny_only: bool,
        concurrency: int,
        token: RunCancellationToken,
    ) -> None:
        """Background thread provisioning copies, dispatching them, and scoring."""
        final_status = "completed"
        copy_ids: list[str] = []
        try:
            runtime_cfg = agent_main.fetch_runtime_config()
            with get_backend_client() as client:
                prep_res = client.post(
                    "/api/evaluations/prepare",
                    json={
                        "run_id": run_id,
                        "dataset": dataset,
                        "tiny_only": tiny_only,
                        "concurrency": concurrency,
                        "config_version": int(runtime_cfg.get("version") or 1),
                        "improvement_round_id": None,
                        "is_round_eval": False,
                        "model_name": str(runtime_cfg.get("model") or ""),
                        "reasoning_effort": str(
                            runtime_cfg.get("reasoning_effort") or "default"
                        ),
                    },
                )
                prep_res.raise_for_status()
                copy_ids = [str(cid) for cid in prep_res.json().get("claim_ids", [])]
            if copy_ids and not token.is_cancelled():
                with self._lock:
                    self._active_claims.update(copy_ids)
                dispatcher.dispatch_claims(
                    dispatcher.DispatchOptions(
                        concurrency=concurrency,
                        run_id=run_id,
                        is_eval=True,
                        claim_ids=copy_ids,
                        llm=self._llm,
                        screener_llm=self._screener_llm,
                        checkpointer=self._checkpointer,
                        cancel_token=token,
                        on_claim_start=self._mark_swarm_claim_start,
                        on_claim_finish=self._mark_swarm_claim_finish,
                        config_version=int(runtime_cfg.get("version") or 1),
                        runtime_config=runtime_cfg,
                    )
                )
            if token.is_cancelled():
                final_status = "stopped"
        except Exception:
            final_status = "stopped" if token.is_cancelled() else "failed"
        finally:
            if copy_ids and self._checkpointer is not None:
                for cid in copy_ids:
                    with suppress(Exception):
                        delete_thread(cid, checkpointer=self._checkpointer)
            self._score_backend_evaluation(run_id, final_status)
            with self._lock:
                if self._active_run_id == run_id:
                    self._active_run_id = None
                    self._active_run_kind = None
                    self._active_run_cancel = None
                    self._active_run_thread = None
                self._active_claims = set(self._cancel_tokens.keys())

    def start_evaluation(
        self, dataset: str, tiny_only: bool, concurrency: int
    ) -> dict[str, Any]:
        """Start one background evaluation at concurrency N, or raise 409."""
        clamped = max(1, min(dispatcher.MAX_SWARM_CONCURRENCY, int(concurrency)))
        run_id = (
            f"EVL-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
        )
        token = RunCancellationToken()
        with self._lock:
            if self._active_run_id is not None:
                raise ActiveRunConflictError(
                    f"A {self._active_run_kind} run ({self._active_run_id}) "
                    "is already running."
                )
            self._active_run_id = run_id
            self._active_run_kind = "evaluation"
            self._active_run_cancel = token
            worker = threading.Thread(
                target=self._execute_evaluation_run,
                args=(run_id, dataset, tiny_only, clamped, token),
                name=f"eval-{run_id}",
                daemon=True,
            )
            self._active_run_thread = worker
        worker.start()
        subset = "tiny (5)" if tiny_only else "full (25)"
        return {
            "status": "accepted",
            "run_id": run_id,
            "kind": "evaluation",
            "concurrency": clamped,
            "message": (
                f"Started evaluation {run_id} on {dataset} {subset} with N={clamped}."
            ),
        }

    def wait_active_run(self, timeout: float | None = None) -> None:
        """Wait for any currently running dispatch or evaluation thread to finish."""
        with self._lock:
            thread = self._active_run_thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)

    def mark_stale_runs_stopped(self) -> list[str]:
        """Mark any backend runs still in 'running' status as 'stopped'."""
        with suppress(Exception), get_backend_client() as client:
            res = client.post("/api/runs/stop-running")
            if res.is_success:
                ids: list[str] = list(res.json().get("stopped_run_ids") or [])
                return ids
        return []

    def mark_stale_improvement_rounds_stopped(self) -> dict[str, Any]:
        """Stop stale 'running' rounds/sessions on startup; keep waiting_approval."""
        with suppress(Exception):
            return improver_api.stop_stale_rounds()
        return {"stopped_round_ids": [], "stopped_session_ids": []}

    def _improver_deps(self) -> improver.ImproverRunDeps:
        """Build ImproverRunDeps wired to this runner's models and hooks."""
        return improver.ImproverRunDeps(
            improver_llm=self._improver_llm,
            claim_llm=self._llm,
            improver_checkpointer=self._checkpointer,
            claim_checkpointer=self._checkpointer,
            on_claim_start=self._mark_swarm_claim_start,
            on_claim_finish=self._mark_swarm_claim_finish,
        )

    def _clear_active_run(self, run_id: str) -> None:
        """Release the unified single-run lock if run_id still holds it."""
        with self._lock:
            if self._active_run_id == run_id:
                self._active_run_id = None
                self._active_run_kind = None
                self._active_run_cancel = None
                self._active_run_thread = None
            self._active_claims = set(self._cancel_tokens.keys())

    def _execute_interactive_round(
        self,
        round_id: str,
        invoke_input: Any,
        run_baseline: bool,
        token: RunCancellationToken,
    ) -> None:
        """Run one interactive improver stretch and release lock when paused/done."""
        try:
            improver.execute_interactive_stretch(
                round_id,
                invoke_input,
                run_baseline=run_baseline,
                deps=self._improver_deps(),
                cancel_token=token,
            )
        finally:
            self._clear_active_run(round_id)

    def start_improvement_round(
        self, handler_id: str, handler_name: str
    ) -> dict[str, Any]:
        """Start one interactive HITL improvement round, refusing with 409 if busy."""
        round_id = (
            f"RND-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
        )
        thread_id = f"improver-{round_id}"
        token = RunCancellationToken()
        with self._lock:
            if self._active_run_id is not None:
                raise ActiveRunConflictError(
                    f"A {self._active_run_kind} run ({self._active_run_id}) "
                    "is already running."
                )
            try:
                improver_api.create_round(
                    {
                        "round_id": round_id,
                        "thread_id": thread_id,
                        "mode": "manual",
                        "auto_session_id": None,
                        "started_by": handler_id,
                        "started_by_name": handler_name,
                    }
                )
            except Exception as exc:
                raise ActiveRunConflictError(str(exc)) from exc

            self._active_run_id = round_id
            self._active_run_kind = "improvement"
            self._active_run_cancel = token
            start_input = {
                "messages": [{"role": "user", "content": improver._ROUND_START_MESSAGE}]
            }
            worker = threading.Thread(
                target=self._execute_interactive_round,
                args=(round_id, start_input, True, token),
                name=f"improve-{round_id}",
                daemon=True,
            )
            self._active_run_thread = worker
        worker.start()
        return {
            "status": "accepted",
            "round_id": round_id,
            "kind": "improvement",
            "concurrency": 1,
            "message": f"Started improvement round {round_id}.",
        }

    def _decide_and_resume_proposal(
        self,
        round_id: str,
        decision: str,
        handler_id: str,
        handler_name: str,
        note: str,
    ) -> dict[str, Any]:
        """Acquire run lock, record proposal decision, and resume improver."""
        token = RunCancellationToken()
        with self._lock:
            if self._active_run_id is not None:
                raise ActiveRunConflictError(
                    f"A {self._active_run_kind} run ({self._active_run_id}) "
                    "is already running."
                )
            rnd = improver_api.get_round(round_id)
            pending = rnd.get("pending_proposal")
            if rnd.get("status") != "waiting_approval" or not pending:
                raise ActiveRunConflictError(
                    f"Round {round_id} has no pending proposal awaiting approval."
                )
            prop_id = int(pending["id"])
            improver_api.decide_proposal(
                round_id,
                prop_id,
                {
                    "decision": decision,
                    "handler_id": handler_id,
                    "handler_name": handler_name,
                    "note": note,
                },
            )
            resume_decision: dict[str, Any] = {"type": decision}
            if decision == "reject":
                resume_decision["message"] = note or "Rejected by handler."
            resume_cmd = Command(resume={"decisions": [resume_decision]})

            self._active_run_id = round_id
            self._active_run_kind = "improvement"
            self._active_run_cancel = token
            worker = threading.Thread(
                target=self._execute_interactive_round,
                args=(round_id, resume_cmd, False, token),
                name=f"improve-resume-{round_id}",
                daemon=True,
            )
            self._active_run_thread = worker
        worker.start()
        verb = "Approved" if decision == "approve" else "Rejected"
        return {
            "status": "accepted",
            "round_id": round_id,
            "kind": "improvement",
            "message": f"{verb} proposal on {round_id}; resuming improver.",
        }

    def approve_improvement_proposal(
        self, round_id: str, handler_id: str, handler_name: str
    ) -> dict[str, Any]:
        """Approve a pending improver proposal and resume the round."""
        return self._decide_and_resume_proposal(
            round_id, "approve", handler_id, handler_name, ""
        )

    def reject_improvement_proposal(
        self, round_id: str, reason: str, handler_id: str, handler_name: str
    ) -> dict[str, Any]:
        """Reject a pending improver proposal with handler feedback and resume."""
        return self._decide_and_resume_proposal(
            round_id, "reject", handler_id, handler_name, reason
        )

    def _execute_auto_session(self, spec: _AutoSessionSpec) -> None:
        """Run up to target_rounds sequential Auto Mode rounds."""
        completed = 0
        final_status = "completed"
        stop_reason: str | None = None
        try:
            for idx in range(1, spec.target_rounds + 1):
                if spec.token.is_cancelled():
                    final_status = "stopped"
                    stop_reason = "Stopped by handler."
                    break
                round_id = (
                    f"RND-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}"
                    f"-{uuid.uuid4().hex[:6]}"
                )
                improver_api.create_round(
                    {
                        "round_id": round_id,
                        "thread_id": f"improver-{round_id}",
                        "mode": "auto",
                        "auto_session_id": spec.session_id,
                        "started_by": spec.handler_id,
                        "started_by_name": spec.handler_name,
                    }
                )
                final_round = improver.run_auto_round(
                    improver.AutoRoundSpec(
                        round_id=round_id,
                        allow_auto_recipe=spec.allow_auto_recipe,
                        handler_id=spec.handler_id,
                        handler_name=spec.handler_name,
                        deps=self._improver_deps(),
                        cancel_token=spec.token,
                    )
                )
                rnd_status = str(final_round.get("status") or "")
                if rnd_status == "stopped" or spec.token.is_cancelled():
                    final_status = "stopped"
                    stop_reason = str(
                        final_round.get("stage_detail") or "Stopped during auto round."
                    )
                    break
                if rnd_status == "failed":
                    final_status = "failed"
                    stop_reason = str(
                        final_round.get("error_message") or "Auto round failed."
                    )
                    break
                completed = idx
                with suppress(Exception):
                    improver_api.update_auto_session(
                        spec.session_id,
                        {
                            "status": "running",
                            "completed_rounds": completed,
                            "stop_reason": None,
                        },
                    )
                if final_round.get("candidate_version") is None:
                    stop_reason = "Improver proposed no further changes."
                    break
        except Exception as exc:  # noqa: BLE001
            final_status = "stopped" if spec.token.is_cancelled() else "failed"
            stop_reason = str(exc)
        finally:
            with suppress(Exception):
                improver_api.update_auto_session(
                    spec.session_id,
                    {
                        "status": final_status,
                        "completed_rounds": completed,
                        "stop_reason": stop_reason,
                    },
                )
            self._clear_active_run(spec.session_id)

    def start_auto_improvement(
        self,
        target_rounds: int,
        allow_auto_recipe: bool,
        handler_id: str,
        handler_name: str,
    ) -> dict[str, Any]:
        """Start a multi-round Auto Mode session, refusing with 409 if busy."""
        clamped = max(1, min(10, int(target_rounds)))
        session_id = (
            f"AUTO-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
        )
        token = RunCancellationToken()
        with self._lock:
            if self._active_run_id is not None:
                raise ActiveRunConflictError(
                    f"A {self._active_run_kind} run ({self._active_run_id}) "
                    "is already running."
                )
            try:
                improver_api.create_auto_session(
                    {
                        "session_id": session_id,
                        "target_rounds": clamped,
                        "allow_auto_recipe": allow_auto_recipe,
                        "started_by": handler_id,
                        "started_by_name": handler_name,
                    }
                )
            except Exception as exc:
                raise ActiveRunConflictError(str(exc)) from exc

            self._active_run_id = session_id
            self._active_run_kind = "auto_improvement"
            self._active_run_cancel = token
            spec = _AutoSessionSpec(
                session_id=session_id,
                target_rounds=clamped,
                allow_auto_recipe=allow_auto_recipe,
                handler_id=handler_id,
                handler_name=handler_name,
                token=token,
            )
            worker = threading.Thread(
                target=self._execute_auto_session,
                args=(spec,),
                name=f"auto-improve-{session_id}",
                daemon=True,
            )
            self._active_run_thread = worker
        worker.start()
        return {
            "status": "accepted",
            "session_id": session_id,
            "kind": "auto_improvement",
            "concurrency": 1,
            "message": f"Started Auto Mode session {session_id} for {clamped} rounds.",
        }

    def stop_improvement_round(self, round_id: str) -> dict[str, Any]:
        """Cancel an in-flight improvement round or Auto Mode session."""
        with self._lock:
            cancel = self._active_run_cancel
            active_kind = self._active_run_kind
            active_id = self._active_run_id
        if cancel is not None and (
            active_id == round_id or active_kind in ("improvement", "auto_improvement")
        ):
            cancel.cancel()
        return {"status": "stopped", "round_id": round_id}

    def stop_all(self) -> dict[str, Any]:
        """Terminate all queued and running claim agents and active swarm runs."""
        with self._lock:
            stopped_ids = sorted(self._active_claims)
            futures = dict(self._futures)
            tokens = list(self._cancel_tokens.values())
            active_run_cancel = self._active_run_cancel
            self._active_claims.clear()
            self._running_claims.clear()
            self._resuming_claims.clear()
            self._futures.clear()
            self._cancel_tokens.clear()

        if active_run_cancel is not None:
            active_run_cancel.cancel()
        cancelled_queued = 0
        for fut in futures.values():
            if fut.cancel():
                cancelled_queued += 1
        for token in tokens:
            token.cancel()

        saver = self._claim_saver()
        for cid in stopped_ids:
            delete_thread(cid, checkpointer=saver)
        self.mark_stale_runs_stopped()

        return {
            "status": "stopped",
            "stopped_claim_ids": stopped_ids,
            "cancelled_queued": cancelled_queued,
        }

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

    def recover_pending_claims(self, *, inbox_only: bool = False) -> list[str]:
        """Resume interrupted inbox responses (and optionally mid-flight claims)."""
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
            elif not inbox_only and self.submit_claims([cid]):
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
