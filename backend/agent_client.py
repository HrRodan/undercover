"""HTTP client for notifying the standalone UnderCover Agent Service."""

import ssl
import threading
from typing import Any

import httpx

from backend.config import get_backend_config

_AGENT_TIMEOUT_SECONDS = 5.0
_CLIENT_LOCK = threading.Lock()
_CLIENTS: dict[str, httpx.Client] = {}


def _warm_ssl() -> None:
    """Prime OpenSSL on the main thread so worker threads do not hit init races."""
    try:
        ssl.create_default_context()
    except ssl.SSLError:
        ssl.create_default_context()


_warm_ssl()


def _get_client() -> httpx.Client:
    """Return a cached thread-safe httpx.Client for the configured Agent Service."""
    base_url = get_backend_config().agent_service_url
    with _CLIENT_LOCK:
        client = _CLIENTS.get(base_url)
        if client is None or client.is_closed:
            client = httpx.Client(
                base_url=base_url,
                timeout=_AGENT_TIMEOUT_SECONDS,
            )
            _CLIENTS[base_url] = client
        return client


def notify_run_claims(claim_ids: list[str]) -> bool:
    """Ask the Agent Service to start or resume the given claims in parallel."""
    if not claim_ids:
        return True
    try:
        res = _get_client().post("/runs", json={"claim_ids": claim_ids})
        return res.is_success
    except httpx.HTTPError:
        return False


def notify_resume_claim(claim_id: str, resume_payload: dict[str, Any]) -> bool:
    """Ask the Agent Service to resume an interrupted claim graph."""
    try:
        res = _get_client().post(f"/claims/{claim_id}/resume", json=resume_payload)
        return res.is_success
    except httpx.HTTPError:
        return False


def notify_reset_claim(claim_id: str) -> bool:
    """Ask the Agent Service to delete checkpointer state for one claim."""
    try:
        res = _get_client().post(f"/claims/{claim_id}/reset")
        return res.is_success
    except httpx.HTTPError:
        return False


def notify_reset_all(claim_ids: list[str]) -> bool:
    """Ask the Agent Service to delete checkpointer state for multiple claims."""
    try:
        res = _get_client().post("/reset", json={"claim_ids": claim_ids})
        return res.is_success
    except httpx.HTTPError:
        return False


def notify_stop_all() -> dict[str, Any] | None:
    """Ask the Agent Service to terminate all running and queued claim agents."""
    try:
        res = _get_client().post("/stop")
        if res.is_success:
            data: dict[str, Any] = res.json()
            return data
    except httpx.HTTPError:
        return None
    return None


def start_dispatch(concurrency: int, max_claims: int) -> tuple[int, dict[str, Any]]:
    """Ask the Agent Service to start a swarm dispatch for up to max_claims."""
    try:
        res = _get_client().post(
            "/dispatch",
            json={"concurrency": concurrency, "max_claims": max_claims},
        )
        return res.status_code, dict(res.json())
    except httpx.HTTPError:
        return (
            503,
            {"detail": ("Agent service is not running. Start it with `npm run dev`.")},
        )


def start_evaluation(
    dataset: str, tiny_only: bool, concurrency: int
) -> tuple[int, dict[str, Any]]:
    """Ask the Agent Service to start an evaluation run on dataset with N workers."""
    try:
        res = _get_client().post(
            "/evaluate",
            json={
                "dataset": dataset,
                "tiny_only": tiny_only,
                "concurrency": concurrency,
            },
        )
        return res.status_code, dict(res.json())
    except httpx.HTTPError:
        return (
            503,
            {"detail": ("Agent service is not running. Start it with `npm run dev`.")},
        )


def fetch_agent_status() -> dict[str, Any]:
    """Fetch live worker status from the Agent Service, or report offline."""
    cfg = get_backend_config()
    try:
        res = _get_client().get("/health")
        if res.is_success:
            data: dict[str, Any] = res.json()
            return data
    except httpx.HTTPError:
        pass
    return {
        "status": "offline",
        "active_workers": 0,
        "queued_claims": 0,
        "max_concurrency": cfg.max_concurrency,
        "active_claims": [],
        "active_run_id": None,
        "active_run_kind": None,
    }


def _post_agent_json(path: str, payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """POST JSON to the Agent Service and return (status_code, body)."""
    try:
        res = _get_client().post(path, json=payload)
        return res.status_code, dict(res.json())
    except httpx.HTTPError:
        return (
            503,
            {"detail": "Agent service is not running. Start it with `npm run dev`."},
        )


def start_improvement_round(
    handler_id: str, handler_name: str
) -> tuple[int, dict[str, Any]]:
    """Ask the Agent Service to start one interactive HITL improvement round."""
    return _post_agent_json(
        "/improvement/rounds/start",
        {"handler_id": handler_id, "handler_name": handler_name},
    )


def start_auto_improvement(
    target_rounds: int,
    allow_auto_recipe: bool,
    handler_id: str,
    handler_name: str,
) -> tuple[int, dict[str, Any]]:
    """Ask the Agent Service to start a multi-round Auto Mode session."""
    return _post_agent_json(
        "/improvement/auto/start",
        {
            "target_rounds": target_rounds,
            "allow_auto_recipe": allow_auto_recipe,
            "handler_id": handler_id,
            "handler_name": handler_name,
        },
    )


def approve_improvement_proposal(
    round_id: str, handler_id: str, handler_name: str
) -> tuple[int, dict[str, Any]]:
    """Ask the Agent Service to approve a pending proposal and resume the round."""
    return _post_agent_json(
        f"/improvement/rounds/{round_id}/approve",
        {"handler_id": handler_id, "handler_name": handler_name},
    )


def reject_improvement_proposal(
    round_id: str, reason: str, handler_id: str, handler_name: str
) -> tuple[int, dict[str, Any]]:
    """Ask the Agent Service to reject a pending proposal with handler feedback."""
    return _post_agent_json(
        f"/improvement/rounds/{round_id}/reject",
        {
            "reason": reason,
            "handler_id": handler_id,
            "handler_name": handler_name,
        },
    )


def stop_improvement_round(
    round_id: str, handler_id: str, handler_name: str
) -> tuple[int, dict[str, Any]]:
    """Ask the Agent Service to cancel an active improvement round or Auto session."""
    return _post_agent_json(
        f"/improvement/rounds/{round_id}/stop",
        {"handler_id": handler_id, "handler_name": handler_name},
    )
