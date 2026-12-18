"""Unit and API tests for Supabase Auth JWKS verification and handler roles."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import agent_client, auth
from backend.main import app
from backend.tests.auth_helpers import (
    DANA_EMAIL,
    LUKAS_EMAIL,
    MARCUS_EMAIL,
    PRIYA_EMAIL,
    agent_headers,
    auth_headers,
    install_fake_jwks,
    install_test_api_key,
    make_test_token,
)


@pytest.fixture
def auth_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Return an isolated backend TestClient wired to the offline RSA JWKS stub."""
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / "auth_test.db"))
    install_fake_jwks(monkeypatch)
    install_test_api_key(monkeypatch)
    monkeypatch.setattr(agent_client, "notify_run_claims", lambda _ids: True)
    monkeypatch.setattr(
        agent_client, "notify_resume_claim", lambda _cid, _payload: True
    )
    monkeypatch.setattr(agent_client, "notify_reset_claim", lambda _cid: True)
    monkeypatch.setattr(agent_client, "notify_reset_all", lambda _ids: True)
    monkeypatch.setattr(
        agent_client,
        "start_dispatch",
        lambda n, limit: (
            200,
            {
                "status": "accepted",
                "run_id": "DSP-AUTH-1",
                "concurrency": n,
                "message": f"Started {limit}",
            },
        ),
    )
    monkeypatch.setattr(
        agent_client,
        "start_evaluation",
        lambda ds, tiny, n: (
            200,
            {
                "status": "accepted",
                "run_id": "EVL-AUTH-1",
                "concurrency": n,
                "message": f"Started {ds} {tiny}",
            },
        ),
    )
    return TestClient(app)


def test_handlers_permissions_seeded_correctly(auth_client: TestClient) -> None:
    """Verify Marcus Oyelaran and Priya Raman cannot approve over-limit payouts."""
    handlers = {
        h["handler_id"]: h
        for h in auth_client.get(
            "/api/handlers", headers=auth_headers(DANA_EMAIL)
        ).json()
    }
    assert handlers["HND-01"]["can_approve_over_limit"] is True
    assert handlers["HND-02"]["can_approve_over_limit"] is False
    assert handlers["HND-03"]["can_approve_over_limit"] is False
    assert handlers["HND-04"]["can_approve_over_limit"] is True


def test_auth_me_and_invalid_tokens(
    auth_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify /api/auth/me resolves valid JWTs and rejects missing/expired/bad ones."""
    assert auth_client.get("/api/auth/me").status_code == 401
    assert (
        auth_client.get(
            "/api/auth/me", headers={"Authorization": "Bearer not-a-jwt"}
        ).status_code
        == 401
    )

    expired = make_test_token(DANA_EMAIL, ttl_seconds=-10)
    assert (
        auth_client.get(
            "/api/auth/me", headers={"Authorization": f"Bearer {expired}"}
        ).status_code
        == 401
    )

    wrong_aud = make_test_token(DANA_EMAIL, audience="anon")
    assert (
        auth_client.get(
            "/api/auth/me", headers={"Authorization": f"Bearer {wrong_aud}"}
        ).status_code
        == 401
    )

    unknown_email = make_test_token("nobody@undercover.example")
    assert (
        auth_client.get(
            "/api/auth/me", headers={"Authorization": f"Bearer {unknown_email}"}
        ).status_code
        == 401
    )

    missing_email = make_test_token("")
    assert (
        auth_client.get(
            "/api/auth/me", headers={"Authorization": f"Bearer {missing_email}"}
        ).status_code
        == 401
    )

    me_dana = auth_client.get("/api/auth/me", headers=auth_headers(DANA_EMAIL))
    assert me_dana.status_code == 200
    assert me_dana.json()["handler_id"] == "HND-01"
    assert me_dana.json()["can_approve_over_limit"] is True

    me_marcus = auth_client.get("/api/auth/me", headers=auth_headers(MARCUS_EMAIL))
    assert me_marcus.status_code == 200
    assert me_marcus.json()["handler_id"] == "HND-02"
    assert me_marcus.json()["can_approve_over_limit"] is False

    # Missing VITE_SUPABASE_URL refuses token verification cleanly with 401
    monkeypatch.setenv("VITE_SUPABASE_URL", "")
    assert (
        auth_client.get("/api/auth/me", headers=auth_headers(DANA_EMAIL)).status_code
        == 401
    )
    auth.reset_jwks_cache()


def test_protected_handler_actions_require_valid_sign_in(
    auth_client: TestClient,
) -> None:
    """Verify every handler action returns 401 without a valid Bearer token."""
    endpoints = [
        ("POST", "/api/dispatches/start", {"concurrency": 3, "max_claims": 5}),
        (
            "POST",
            "/api/evaluations/start",
            {"dataset": "eval", "tiny_only": True, "concurrency": 5},
        ),
        ("POST", "/api/claims/CLM-1001/run", None),
        ("POST", "/api/claims/run-selected", {"claim_ids": ["CLM-1001"]}),
        ("POST", "/api/claims/run-all", {"limit": 3}),
        ("POST", "/api/claims/stop-all", None),
        ("POST", "/api/claims/CLM-1001/reset", None),
        ("POST", "/api/claims/reset-selected", {"claim_ids": ["CLM-1001"]}),
        ("POST", "/api/claims/reset", None),
        ("POST", "/api/claims/CLM-1003/sign-off", {"note": "check"}),
        ("POST", "/api/inbox/1/respond", {"action": "approve", "note": ""}),
    ]
    for method, url, payload in endpoints:
        res = auth_client.request(method, url, json=payload)
        assert res.status_code == 401, f"Expected 401 for {method} {url}"


def test_over_limit_sign_off_refused_for_marcus_and_priya_allowed_for_dana(
    auth_client: TestClient,
) -> None:
    """Verify Marcus & Priya get 403 on over-limit sign-off while Dana/Lukas succeed."""
    auth_client.post(
        "/api/claims/CLM-1003/decision",
        headers=agent_headers(),
        json={
            "decision": "approve",
            "payout": 3750.0,
            "policy_section": "Section 7: Emergency Medical",
            "reason": "Covered surgery.",
        },
    )
    inbox_item = auth_client.post(
        "/api/claims/CLM-1003/inbox",
        headers=agent_headers(),
        json={
            "kind": "approval",
            "prompt_title": "Approve $3,750.00",
            "prompt_body": "Covered surgery.",
            "proposed_payout": 3750.0,
            "policy_section": "Section 7: Emergency Medical",
        },
    ).json()

    # Marcus cannot sign off or approve via Inbox
    marcus_so = auth_client.post(
        "/api/claims/CLM-1003/sign-off",
        json={"note": "Trying to sign off"},
        headers=auth_headers(MARCUS_EMAIL),
    )
    assert marcus_so.status_code == 403

    marcus_inbox = auth_client.post(
        f"/api/inbox/{inbox_item['id']}/respond",
        json={"action": "approve", "note": "Trying inbox approve"},
        headers=auth_headers(MARCUS_EMAIL),
    )
    assert marcus_inbox.status_code == 403

    # Priya also gets 403
    priya_so = auth_client.post(
        "/api/claims/CLM-1003/sign-off",
        json={"note": "Trying to sign off"},
        headers=auth_headers(PRIYA_EMAIL),
    )
    assert priya_so.status_code == 403

    # Dana succeeds and her handler_id is recorded from the verified JWT
    dana_so = auth_client.post(
        "/api/claims/CLM-1003/sign-off",
        json={"note": "Approved by Dana"},
        headers=auth_headers(DANA_EMAIL),
    )
    assert dana_so.status_code == 200
    assert dana_so.json()["signed_off_by"] == "HND-01"

    # Lukas can also start dispatches and evaluations
    assert (
        auth_client.post(
            "/api/dispatches/start",
            json={"concurrency": 3, "max_claims": 5},
            headers=auth_headers(LUKAS_EMAIL),
        ).status_code
        == 200
    )
    assert (
        auth_client.post(
            "/api/evaluations/start",
            json={"dataset": "eval", "tiny_only": True, "concurrency": 5},
            headers=auth_headers(LUKAS_EMAIL),
        ).status_code
        == 200
    )


def test_agent_api_key_access_control_matrix(auth_client: TestClient) -> None:
    """Verify agent-only, shared-read, and handler-action auth enforcement."""
    # Health stays open with no credentials
    assert auth_client.get("/api/health").status_code == 200

    # Agent-only route: no key -> 401, wrong key -> 401, handler JWT -> 401, key -> 200
    step_payload = {"message": "Checking claim"}
    assert (
        auth_client.post("/api/claims/CLM-1001/steps", json=step_payload).status_code
        == 401
    )
    assert (
        auth_client.post(
            "/api/claims/CLM-1001/steps",
            json=step_payload,
            headers={"X-API-Key": "wrong-key-value"},
        ).status_code
        == 401
    )
    assert (
        auth_client.post(
            "/api/claims/CLM-1001/steps",
            json=step_payload,
            headers=auth_headers(DANA_EMAIL),
        ).status_code
        == 401
    )
    assert (
        auth_client.post(
            "/api/claims/CLM-1001/steps",
            json=step_payload,
            headers=agent_headers(),
        ).status_code
        == 200
    )

    # Shared read: neither -> 401, wrong key -> 401, key -> 200, handler JWT -> 200
    assert auth_client.get("/api/claims/CLM-1001").status_code == 401
    assert (
        auth_client.get(
            "/api/claims/CLM-1001", headers={"X-API-Key": "wrong-key"}
        ).status_code
        == 401
    )
    assert (
        auth_client.get("/api/claims/CLM-1001", headers=agent_headers()).status_code
        == 200
    )
    assert (
        auth_client.get(
            "/api/claims/CLM-1001", headers=auth_headers(DANA_EMAIL)
        ).status_code
        == 200
    )

    # Handler-only reads and actions refuse an API key without a handler JWT
    handler_only = [
        ("GET", "/api/settings", None),
        ("GET", "/api/payments", None),
        ("GET", "/api/handlers", None),
        ("POST", "/api/claims/CLM-1003/sign-off", {"note": "key only"}),
        ("POST", "/api/dispatches/start", {"concurrency": 3, "max_claims": 5}),
        (
            "POST",
            "/api/evaluations/start",
            {"dataset": "eval", "tiny_only": True, "concurrency": 5},
        ),
        ("POST", "/api/improvement/rounds/start", None),
        ("POST", "/api/config-versions/1/rollback", {"reason": "key only"}),
    ]
    for method, url, payload in handler_only:
        res = auth_client.request(method, url, json=payload, headers=agent_headers())
        assert res.status_code == 401, f"Expected 401 for key-only {method} {url}"


def test_backend_without_api_key_allows_handlers_and_blocks_agent(
    auth_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When UNDERCOVER_API_KEY is unset, handlers still work and agent routes 401."""
    monkeypatch.delenv("UNDERCOVER_API_KEY", raising=False)

    assert auth_client.get("/api/health").status_code == 200
    assert (
        auth_client.get("/api/claims", headers=auth_headers(DANA_EMAIL)).status_code
        == 200
    )
    assert (
        auth_client.get("/api/handlers", headers=auth_headers(DANA_EMAIL)).status_code
        == 200
    )
    assert auth_client.get("/api/claims", headers=agent_headers()).status_code == 401
    assert (
        auth_client.post(
            "/api/claims/CLM-1001/steps",
            json={"message": "Should fail"},
            headers=agent_headers(),
        ).status_code
        == 401
    )
    assert (
        auth_client.post(
            "/api/claims/CLM-1001/steps",
            json={"message": "Should fail"},
            headers={"X-API-Key": ""},
        ).status_code
        == 401
    )
