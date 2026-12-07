"""Lightweight offline stub Agent Service for Playwright E2E tests (port 8003)."""

from typing import Any

from fastapi import FastAPI, HTTPException, Request

app = FastAPI(title="UnderCover Stub Agent Service")
RECORDED_CALLS: list[dict[str, Any]] = []
ACTIVE_STATE: dict[str, str | None] = {"run_id": None, "kind": None}


@app.get("/health")
def health() -> dict[str, Any]:
    """Report stub service online with 25 parallel slots."""
    return {
        "status": "ok",
        "active_workers": 0,
        "queued_claims": 0,
        "max_concurrency": 25,
        "active_claims": [],
        "active_run_id": ACTIVE_STATE["run_id"],
        "active_run_kind": ACTIVE_STATE["kind"],
    }


@app.get("/_calls")
def get_calls() -> dict[str, Any]:
    """Return all recorded calls for Playwright E2E assertions."""
    return {"calls": RECORDED_CALLS}


@app.post("/_clear")
def clear_calls() -> dict[str, bool]:
    """Reset recorded calls and active-run state between test runs."""
    RECORDED_CALLS.clear()
    ACTIVE_STATE["run_id"] = None
    ACTIVE_STATE["kind"] = None
    return {"cleared": True}


@app.post("/_set-active")
async def set_active(request: Request) -> dict[str, str | None]:
    """Simulate an active run for 409 conflict E2E checks."""
    body = await request.json()
    ACTIVE_STATE["run_id"] = body.get("run_id")
    ACTIVE_STATE["kind"] = body.get("kind")
    return dict(ACTIVE_STATE)


@app.post("/dispatch")
async def start_dispatch(request: Request) -> dict[str, Any]:
    """Record a /dispatch call with concurrency N."""
    body = await request.json()
    RECORDED_CALLS.append({"method": "POST", "url": "/dispatch", "body": body})
    if ACTIVE_STATE["run_id"] is not None:
        raise HTTPException(
            status_code=409,
            detail=f"Run {ACTIVE_STATE['run_id']} is already running.",
        )
    return {
        "status": "accepted",
        "run_id": "DSP-E2E-001",
        "kind": "dispatch",
        "concurrency": int(body.get("concurrency", 3)),
        "message": "Dispatch accepted.",
    }


@app.post("/evaluate")
async def start_evaluation(request: Request) -> dict[str, Any]:
    """Record an /evaluate call with dataset, tiny_only, and concurrency N."""
    body = await request.json()
    RECORDED_CALLS.append({"method": "POST", "url": "/evaluate", "body": body})
    if ACTIVE_STATE["run_id"] is not None:
        raise HTTPException(
            status_code=409,
            detail=f"Run {ACTIVE_STATE['run_id']} is already running.",
        )
    return {
        "status": "accepted",
        "run_id": "EVL-E2E-001",
        "kind": "evaluation",
        "concurrency": int(body.get("concurrency", 5)),
        "message": "Evaluation accepted.",
    }


@app.post("/runs")
async def start_runs(request: Request) -> dict[str, Any]:
    """Record a /runs dispatch call."""
    body = await request.json()
    RECORDED_CALLS.append({"method": "POST", "url": "/runs", "body": body})
    return {"status": "accepted", "claim_ids": body.get("claim_ids", [])}


@app.post("/claims/{claim_id}/resume")
async def resume_claim(claim_id: str, request: Request) -> dict[str, Any]:
    """Record a /claims/{claim_id}/resume call."""
    body = await request.json()
    RECORDED_CALLS.append(
        {"method": "POST", "url": f"/claims/{claim_id}/resume", "body": body}
    )
    return {"status": "accepted", "claim_id": claim_id}


@app.post("/claims/{claim_id}/reset")
def reset_claim(claim_id: str) -> dict[str, Any]:
    """Record a single claim reset call."""
    RECORDED_CALLS.append(
        {"method": "POST", "url": f"/claims/{claim_id}/reset", "body": None}
    )
    return {"status": "ok", "deleted": 1}


@app.post("/reset")
async def reset_all(request: Request) -> dict[str, Any]:
    """Record a bulk reset call."""
    body = await request.json()
    RECORDED_CALLS.append({"method": "POST", "url": "/reset", "body": body})
    return {"status": "ok", "deleted": len(body.get("claim_ids", []))}


@app.post("/stop")
def stop_all() -> dict[str, Any]:
    """Record a stop-all termination call."""
    RECORDED_CALLS.append({"method": "POST", "url": "/stop", "body": None})
    return {"status": "stopped", "stopped_claim_ids": [], "cancelled_queued": 0}
