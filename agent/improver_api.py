"""Isolated HTTP client for the Improver Agent (separate from agent/tools.py)."""

from typing import Any

import httpx

from agent.config import get_agent_config
from agent.tools import apply_api_key_header

_IMPROVER_HTTP_TIMEOUT = 60.0


def get_improver_client() -> httpx.Client:
    """Create a fresh httpx.Client targeting the configured UnderCover backend."""
    return apply_api_key_header(
        httpx.Client(
            base_url=get_agent_config().backend_url,
            timeout=_IMPROVER_HTTP_TIMEOUT,
        )
    )


def create_round(payload: dict[str, Any]) -> dict[str, Any]:
    """Register a new improvement round in the backend."""
    with get_improver_client() as client:
        res = client.post("/api/improver/rounds", json=payload)
        res.raise_for_status()
        data: dict[str, Any] = res.json()
        return data


def get_round(round_id: str) -> dict[str, Any]:
    """Fetch one improvement round record from the backend."""
    with get_improver_client() as client:
        res = client.get(f"/api/improver/rounds/{round_id}")
        res.raise_for_status()
        data: dict[str, Any] = res.json()
        return data


def update_round_state(round_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Update round stage, status, cost, or pending proposal (raises on 409)."""
    with get_improver_client() as client:
        res = client.post(f"/api/improver/rounds/{round_id}/state", json=payload)
        res.raise_for_status()
        data: dict[str, Any] = res.json()
        return data


def decide_proposal(
    round_id: str, proposal_id: int, payload: dict[str, Any]
) -> dict[str, Any]:
    """Record approval or rejection on a pending proposal right before resuming."""
    with get_improver_client() as client:
        res = client.post(
            f"/api/improver/rounds/{round_id}/proposals/{proposal_id}/decide",
            json=payload,
        )
        res.raise_for_status()
        data: dict[str, Any] = res.json()
        return data


def get_optimizer_context(round_id: str) -> dict[str, Any]:
    """Fetch the full Optimizer diagnostic report (zero held-out claim details)."""
    with get_improver_client() as client:
        res = client.get(f"/api/improver/rounds/{round_id}/context")
        res.raise_for_status()
        data: dict[str, Any] = res.json()
        return data


def check_eval_budget(
    round_id: str, model_name: str, claim_count: int
) -> dict[str, Any]:
    """Check whether round is active and within its remaining spending limit."""
    with get_improver_client() as client:
        res = client.post(
            f"/api/improver/rounds/{round_id}/evaluate-check",
            json={"model_name": model_name, "claim_count": claim_count},
        )
        res.raise_for_status()
        data: dict[str, Any] = res.json()
        return data


def apply_verdict(round_id: str) -> dict[str, Any]:
    """Compute keep-or-roll-back verdict from held-out round evaluations."""
    with get_improver_client() as client:
        res = client.post(f"/api/improver/rounds/{round_id}/verdict")
        res.raise_for_status()
        data: dict[str, Any] = res.json()
        return data


def stop_round_internal(round_id: str, reason: str) -> dict[str, Any]:
    """Stop a round internally (e.g. mid-eval budget cutoff) and roll back."""
    with get_improver_client() as client:
        res = client.post(
            f"/api/improver/rounds/{round_id}/stop", json={"reason": reason}
        )
        res.raise_for_status()
        data: dict[str, Any] = res.json()
        return data


def create_auto_session(payload: dict[str, Any]) -> dict[str, Any]:
    """Register a new multi-round Auto Mode session in the backend."""
    with get_improver_client() as client:
        res = client.post("/api/improver/auto-sessions", json=payload)
        res.raise_for_status()
        data: dict[str, Any] = res.json()
        return data


def update_auto_session(session_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Update an Auto Mode session's status, completed count, and stop reason."""
    with get_improver_client() as client:
        res = client.post(
            f"/api/improver/auto-sessions/{session_id}/state", json=payload
        )
        res.raise_for_status()
        data: dict[str, Any] = res.json()
        return data


def stop_stale_rounds() -> dict[str, Any]:
    """Mark stale running rounds and auto sessions stopped on service startup."""
    with get_improver_client() as client:
        res = client.post("/api/improver/rounds/stop-stale")
        res.raise_for_status()
        data: dict[str, Any] = res.json()
        return data


def get_allowed_models() -> list[dict[str, Any]]:
    """Fetch the read-only list of models allowed for the Claim Agent."""
    with get_improver_client() as client:
        res = client.get("/api/allowed-models")
        res.raise_for_status()
        data: list[dict[str, Any]] = res.json()
        return data


def get_current_recipe() -> dict[str, Any]:
    """Return the active Improver recipe version record."""
    with get_improver_client() as client:
        res = client.get("/api/improvement/recipes")
        res.raise_for_status()
        rows: list[dict[str, Any]] = res.json()
    for row in rows:
        if row.get("is_current"):
            return row
    return rows[0] if rows else {"version": 1, "content": ""}


def get_config_version(version: int) -> dict[str, Any]:
    """Fetch one configuration version including its aggregated round scores."""
    with get_improver_client() as client:
        res = client.get(f"/api/config-versions/{version}")
        res.raise_for_status()
        data: dict[str, Any] = res.json()
        return data


def get_runtime_config(version: int) -> dict[str, Any]:
    """Fetch the score-free runtime config for a specific version."""
    with get_improver_client() as client:
        res = client.get(f"/api/agent/config/{version}")
        res.raise_for_status()
        data: dict[str, Any] = res.json()
        return data


def prepare_round_evaluation(payload: dict[str, Any]) -> dict[str, Any]:
    """Provision isolated claim copies for one round-initiated evaluation."""
    with get_improver_client() as client:
        res = client.post("/api/evaluations/prepare", json=payload)
        res.raise_for_status()
        data: dict[str, Any] = res.json()
        return data


def score_round_evaluation(run_id: str, status: str) -> dict[str, Any]:
    """Finalize and score (including explanation judge) one round evaluation."""
    with get_improver_client() as client:
        res = client.post(f"/api/evaluations/{run_id}/score", json={"status": status})
        res.raise_for_status()
        data: dict[str, Any] = res.json()
        return data
