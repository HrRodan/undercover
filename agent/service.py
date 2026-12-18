"""Standalone FastAPI service hosting the parallel UnderCover Claim Agent."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from agent.checkpointer import close_checkpointer, get_checkpointer
from agent.config import get_agent_config
from agent.runner import ActiveRunConflictError, get_runner


class StartRunsRequest(BaseModel):
    """Request body listing claim IDs to run in parallel."""

    claim_ids: list[str]


class StartDispatchRequest(BaseModel):
    """Request body starting a swarm dispatch at concurrency N for up to max_claims."""

    concurrency: int = Field(ge=1, le=25)
    max_claims: int = Field(ge=1, le=100)


class StartEvaluationRequest(BaseModel):
    """Request body starting an evaluation run on a dataset at concurrency N."""

    dataset: str
    tiny_only: bool
    concurrency: int = Field(ge=1, le=25)


class ResumeClaimRequest(BaseModel):
    """Request body carrying a handler's Inbox response to resume a paused claim."""

    action: str
    handler_id: str
    handler_name: str
    note: str
    inbox_item_id: int


class ResetThreadsRequest(BaseModel):
    """Request body listing claim IDs whose checkpoints should be deleted."""

    claim_ids: list[str]


class ImprovementActorRequest(BaseModel):
    """Handler identity passed by the backend for improvement mutations."""

    handler_id: str
    handler_name: str


class StartAutoImprovementServiceRequest(BaseModel):
    """Request body starting a multi-round Auto Mode session."""

    target_rounds: int = Field(ge=1, le=10)
    allow_auto_recipe: bool
    handler_id: str
    handler_name: str


class RejectImprovementServiceRequest(BaseModel):
    """Request body rejecting a pending proposal with handler feedback."""

    reason: str
    handler_id: str
    handler_name: str


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Validate API key, initialize checkpointer, mark stale runs stopped, recover."""
    if not get_agent_config().api_key:
        raise RuntimeError(
            "UNDERCOVER_API_KEY is missing. Set it in .env before starting "
            "the UnderCover Agent Service."
        )
    get_checkpointer()
    runner = get_runner()
    runner.mark_stale_runs_stopped()
    runner.mark_stale_improvement_rounds_stopped()
    runner.recover_pending_claims(inbox_only=True)
    yield
    close_checkpointer()


app = FastAPI(title="UnderCover Agent Service", lifespan=lifespan)


@app.get("/health", operation_id="agent_health")
def agent_health() -> dict[str, Any]:
    """Return Agent Service liveness, active workers, and max concurrency."""
    return get_runner().get_status()


@app.post("/dispatch", operation_id="start_dispatch_run")
def start_dispatch_run(payload: StartDispatchRequest) -> dict[str, Any]:
    """Start a background swarm dispatch, refusing with 409 if one is active."""
    try:
        return get_runner().start_dispatch(payload.concurrency, payload.max_claims)
    except ActiveRunConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/evaluate", operation_id="start_evaluation_run")
def start_evaluation_run(payload: StartEvaluationRequest) -> dict[str, Any]:
    """Start a background evaluation run at concurrency N, refusing if one is active."""
    try:
        return get_runner().start_evaluation(
            payload.dataset, payload.tiny_only, payload.concurrency
        )
    except ActiveRunConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/runs", operation_id="start_claim_runs")
def start_claim_runs(payload: StartRunsRequest) -> dict[str, Any]:
    """Dispatch the requested claim IDs across up to 25 parallel worker threads."""
    accepted = get_runner().submit_claims(payload.claim_ids)
    return {"status": "accepted", "claim_ids": accepted}


@app.post("/claims/{claim_id}/resume", operation_id="resume_claim_run")
def resume_claim_run(claim_id: str, payload: ResumeClaimRequest) -> dict[str, Any]:
    """Resume a paused LangGraph claim thread using the handler's Inbox response."""
    accepted = get_runner().submit_resume(claim_id, payload.model_dump())
    return {
        "status": "accepted" if accepted else "already_running",
        "claim_id": claim_id,
    }


@app.post("/claims/{claim_id}/reset", operation_id="reset_claim_thread")
def reset_claim_thread(claim_id: str) -> dict[str, Any]:
    """Delete saved LangGraph checkpoints for a single claim thread."""
    deleted = get_runner().reset_threads([claim_id])
    return {"status": "ok", "deleted": deleted}


@app.post("/reset", operation_id="reset_all_threads")
def reset_all_threads(payload: ResetThreadsRequest) -> dict[str, Any]:
    """Delete saved LangGraph checkpoints for the provided claim IDs."""
    deleted = get_runner().reset_threads(payload.claim_ids)
    return {"status": "ok", "deleted": deleted}


@app.post("/stop", operation_id="stop_all_runs")
def stop_all_runs() -> dict[str, Any]:
    """Stop all running and queued claim agents and terminate in-flight responses."""
    return get_runner().stop_all()


@app.post("/recover", operation_id="recover_claims")
def recover_claims() -> dict[str, Any]:
    """Recover any claims interrupted by a restart or answered while offline."""
    recovered = get_runner().recover_pending_claims()
    return {"status": "ok", "recovered": recovered}


@app.post(
    "/improvement/rounds/start",
    operation_id="service_start_improvement_round",
)
def service_start_improvement_round(
    payload: ImprovementActorRequest,
) -> dict[str, Any]:
    """Start one interactive HITL improvement round, or return 409 if busy."""
    try:
        return get_runner().start_improvement_round(
            payload.handler_id, payload.handler_name
        )
    except ActiveRunConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post(
    "/improvement/auto/start",
    operation_id="service_start_auto_improvement",
)
def service_start_auto_improvement(
    payload: StartAutoImprovementServiceRequest,
) -> dict[str, Any]:
    """Start a multi-round Auto Mode session, or return 409 if busy."""
    try:
        return get_runner().start_auto_improvement(
            payload.target_rounds,
            payload.allow_auto_recipe,
            payload.handler_id,
            payload.handler_name,
        )
    except ActiveRunConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post(
    "/improvement/rounds/{round_id}/approve",
    operation_id="service_approve_improvement_proposal",
)
def service_approve_improvement_proposal(
    round_id: str, payload: ImprovementActorRequest
) -> dict[str, Any]:
    """Approve a pending proposal and resume the improver, or return 409 if busy."""
    try:
        return get_runner().approve_improvement_proposal(
            round_id, payload.handler_id, payload.handler_name
        )
    except ActiveRunConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post(
    "/improvement/rounds/{round_id}/reject",
    operation_id="service_reject_improvement_proposal",
)
def service_reject_improvement_proposal(
    round_id: str, payload: RejectImprovementServiceRequest
) -> dict[str, Any]:
    """Reject a pending proposal with feedback and resume, or return 409 if busy."""
    try:
        return get_runner().reject_improvement_proposal(
            round_id, payload.reason, payload.handler_id, payload.handler_name
        )
    except ActiveRunConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post(
    "/improvement/rounds/{round_id}/stop",
    operation_id="service_stop_improvement_round",
)
def service_stop_improvement_round(
    round_id: str, _payload: ImprovementActorRequest
) -> dict[str, Any]:
    """Cancel an active improvement round or Auto Mode session."""
    return get_runner().stop_improvement_round(round_id)
