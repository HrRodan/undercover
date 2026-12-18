"""Tests for database-backed platform settings, dynamic approval limit, and models."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.tests.auth_helpers import (
    DANA_EMAIL,
    MARCUS_EMAIL,
    agent_headers,
    auth_headers,
    install_fake_jwks,
    install_test_api_key,
)


@pytest.fixture
def settings_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Return an isolated backend TestClient with fake JWKS auth."""
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / "settings_test.db"))
    install_fake_jwks(monkeypatch)
    install_test_api_key(monkeypatch)
    return TestClient(app)


def test_settings_defaults_allowed_models_and_model_name_override(
    settings_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify lab defaults, 4 notebook allowed models, and MODEL_NAME free override."""
    dana = auth_headers(DANA_EMAIL)
    agent_hdrs = agent_headers()
    s = settings_client.get("/api/settings", headers=dana).json()
    assert s["payout_approval_limit"] == 1000.0
    assert s["objective_accuracy"] == 0.6
    assert s["objective_grade"] == 1.0
    assert s["noise_accuracy"] == 0.1
    assert s["tolerance_cost_per_claim"] == 1.0
    assert s["round_spending_limit_usd"] == 0.5
    assert s["improver_eval_concurrency"] == 25
    assert s["default_auto_rounds"] == 3

    models = settings_client.get("/api/allowed-models", headers=dana).json()
    names = [m["model"] for m in models]
    assert names == [
        "openai/gpt-6-luna",
        "meta/muse-ember",
        "anthropic/claude-haiku-5.5",
        "openai/gpt-6.1-terra",
    ]
    assert models[0]["input_price_per_million"] == 0.1
    assert models[3]["output_price_per_million"] == 5.0

    # MODEL_NAME override restricts allowed models to the single free model at $0
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    free_models = settings_client.get("/api/allowed-models", headers=dana).json()
    assert free_models == [
        {
            "model": "openrouter/free",
            "reasoning_efforts": ["default"],
            "input_price_per_million": 0.0,
            "output_price_per_million": 0.0,
        }
    ]
    runtime = settings_client.get("/api/agent/config/active", headers=agent_hdrs).json()
    assert runtime["model"] == "openrouter/free"
    assert runtime["reasoning_effort"] == "default"


def test_update_settings_permissions_and_dynamic_approval_limit(
    settings_client: TestClient,
) -> None:
    """Verify Marcus gets 403, Dana updates settings, and new limit applies next."""
    update_payload = {
        "payout_approval_limit": 500.0,
        "objective_accuracy": 0.7,
        "objective_grade": 1.5,
        "noise_accuracy": 0.08,
        "noise_grade": 0.12,
        "noise_cost_per_claim": 0.15,
        "noise_seconds_per_claim": 0.15,
        "tolerance_accuracy": 0.1,
        "tolerance_grade": 0.15,
        "tolerance_cost_per_claim": 1.0,
        "tolerance_seconds_per_claim": 0.25,
        "round_spending_limit_usd": 0.75,
        "improver_eval_concurrency": 15,
        "default_auto_rounds": 4,
    }

    assert settings_client.put("/api/settings", json=update_payload).status_code == 401
    assert (
        settings_client.put(
            "/api/settings",
            json=update_payload,
            headers=auth_headers(MARCUS_EMAIL),
        ).status_code
        == 403
    )

    ok = settings_client.put(
        "/api/settings",
        json=update_payload,
        headers=auth_headers(DANA_EMAIL),
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["payout_approval_limit"] == 500.0
    assert body["updated_by"] == "HND-01"
    assert body["updated_by_name"] == "Dana Whitfield"
    assert body["updated_at"] is not None

    # A $650 approval must now require sign-off under the new $500 limit!
    dec = settings_client.post(
        "/api/claims/CLM-1001/decision",
        headers=agent_headers(),
        json={
            "decision": "approve",
            "payout": 650.0,
            "policy_section": "Section 3: Trip Delay",
            "reason": "Covered delay expenses.",
        },
    )
    assert dec.status_code == 200
    assert dec.json()["needs_sign_off"] is True
    assert dec.json()["claim"]["status"] == "waiting_for_sign_off"
