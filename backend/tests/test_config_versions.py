"""Tests for versioned Claim Agent configs, difflib diffs, rollbacks, and recipes."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import config_versions, db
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
def cfg_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Return an isolated backend TestClient with fake JWKS auth."""
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / "cfg_versions.db"))
    install_fake_jwks(monkeypatch)
    install_test_api_key(monkeypatch)
    return TestClient(app)


def test_seed_v1_config_and_score_free_agent_endpoint(cfg_client: TestClient) -> None:
    """Verify v1 config/recipe seed and agent runtime endpoint exposes zero scores."""
    dana = auth_headers(DANA_EMAIL)
    agent_hdrs = agent_headers()
    versions = cfg_client.get("/api/config-versions", headers=dana).json()
    assert len(versions) == 1
    v1 = versions[0]
    assert v1["version"] == 1
    assert v1["is_current"] is True
    assert v1["model"] == "openai/gpt-6-luna"
    assert v1["reasoning_effort"] == "low"
    assert v1["held_out_scores"] is None

    runtime = cfg_client.get("/api/agent/config/active", headers=agent_hdrs).json()
    assert set(runtime.keys()) == {
        "version",
        "instructions",
        "model",
        "reasoning_effort",
    }
    assert runtime["version"] == 1
    assert runtime["model"] == "openai/gpt-6-luna"
    assert runtime["reasoning_effort"] == "low"

    runtime_v1 = cfg_client.get("/api/agent/config/1", headers=agent_hdrs).json()
    assert runtime_v1 == runtime
    assert cfg_client.get("/api/agent/config/99", headers=agent_hdrs).status_code == 404

    recipes = cfg_client.get("/api/improvement/recipes", headers=dana).json()
    assert len(recipes) == 1
    assert recipes[0]["version"] == 1
    assert "read_results" in recipes[0]["content"]


def test_version_diff_manual_rollback_and_permissions(cfg_client: TestClient) -> None:
    """Verify difflib structured diffs, manual rollback audit, and Marcus 403."""
    session_gen = db.get_session()
    session = next(session_gen)
    try:
        v1 = config_versions.get_active_config_record(session)
        v2 = config_versions.create_candidate_config_version(
            session,
            config_versions.NewConfigVersionSpec(
                parent_version=v1.version,
                instructions=(
                    v1.instructions + "\n7. **New Rule:** Always double-check dates."
                ),
                model="anthropic/claude-haiku-5.5",
                reasoning_effort="medium",
                reason="Improve date verification accuracy.",
                proposed_by="improver",
                approved_by="HND-01",
                approved_by_name="Dana Whitfield",
                round_id="RND-TEST-1",
            ),
            write_lock=db._WRITE_LOCK,
        )
        config_versions.activate_or_rollback_candidate(
            session, candidate_version=v2.version, keep=True, write_lock=db._WRITE_LOCK
        )
        r2 = config_versions.create_recipe_version(
            session,
            config_versions.NewRecipeVersionSpec(
                content="1. Read results.\n2. Propose general rules.",
                reason="Avoid overfitting.",
                proposed_by="improver",
                approved_by="HND-01",
                approved_by_name="Dana Whitfield",
                round_id="RND-TEST-1",
            ),
            write_lock=db._WRITE_LOCK,
        )
        assert r2.version == 2
    finally:
        session_gen.close()

    # Diff v1 -> v2 captures model change, reasoning change, and added line
    dana = auth_headers(DANA_EMAIL)
    diff_res = cfg_client.get("/api/config-versions/diff/1/2", headers=dana)
    assert diff_res.status_code == 200
    diff_body = diff_res.json()
    assert diff_body["model_changed"] is True
    assert diff_body["reasoning_effort_changed"] is True
    assert diff_body["from_model"] == "openai/gpt-6-luna"
    assert diff_body["to_model"] == "anthropic/claude-haiku-5.5"
    assert diff_body["diff"]["added_lines"] >= 1
    assert any(
        line["line_type"] == "add" and "New Rule" in line["text"]
        for line in diff_body["diff"]["lines"]
    )

    # Recipe diff v1 -> v2 works cleanly
    rec_diff = cfg_client.get("/api/improvement/recipes/diff/1/2", headers=dana)
    assert rec_diff.status_code == 200
    assert rec_diff.json()["diff"]["added_lines"] >= 1

    # Unauthenticated & Marcus rollback are refused
    assert (
        cfg_client.post(
            "/api/config-versions/1/rollback", json={"reason": "No auth"}
        ).status_code
        == 401
    )
    assert (
        cfg_client.post(
            "/api/config-versions/1/rollback",
            json={"reason": "Marcus attempt"},
            headers=auth_headers(MARCUS_EMAIL),
        ).status_code
        == 403
    )

    # Dana rolls back from v2 to v1 -> audit recorded and active pointer restored
    rb = cfg_client.post(
        "/api/config-versions/1/rollback",
        json={"reason": "Latency regression on v2"},
        headers=auth_headers(DANA_EMAIL),
    )
    assert rb.status_code == 200
    assert rb.json()["active_version"]["version"] == 1
    assert rb.json()["active_version"]["is_current"] is True
    assert rb.json()["rollback"]["from_version"] == 2
    assert rb.json()["rollback"]["to_version"] == 1
    assert rb.json()["rollback"]["handler_id"] == "HND-01"

    # Rolling back to already-active version returns 409
    assert (
        cfg_client.post(
            "/api/config-versions/1/rollback",
            json={"reason": "Duplicate"},
            headers=auth_headers(DANA_EMAIL),
        ).status_code
        == 409
    )

    # Rollback audit list returns the event
    rollbacks = cfg_client.get("/api/config-versions/rollbacks", headers=dana).json()
    assert len(rollbacks) == 1
    assert rollbacks[0]["reason"] == "Latency regression on v2"
    assert (
        cfg_client.get("/api/agent/config/active", headers=agent_headers()).json()[
            "version"
        ]
        == 1
    )
