"""API tests for the durable UnderCover backend REST endpoints."""

from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend import agent_client
from backend import prechecks as backend_prechecks
from backend.main import app
from backend.tests.auth_helpers import (
    DANA_EMAIL,
    ELENA_EMAIL,
    LUKAS_EMAIL,
    MARCUS_EMAIL,
    PRIYA_EMAIL,
    agent_headers,
    auth_headers,
    install_fake_jwks,
    install_test_api_key,
)


@pytest.fixture
def api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Return a TestClient configured against an isolated SQLite database."""
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / "api_test.db"))
    install_fake_jwks(monkeypatch)
    install_test_api_key(monkeypatch)
    monkeypatch.setattr(agent_client, "notify_run_claims", lambda _ids: True)
    monkeypatch.setattr(
        agent_client, "notify_resume_claim", lambda _cid, _payload: True
    )
    monkeypatch.setattr(agent_client, "notify_reset_claim", lambda _cid: True)
    monkeypatch.setattr(agent_client, "notify_reset_all", lambda _ids: True)
    return TestClient(app, headers={**agent_headers(), **auth_headers(DANA_EMAIL)})


def test_read_endpoints_and_config(api_client: TestClient) -> None:
    """Verify read endpoints for config, 75 claims, policies, customers, handlers."""
    cfg_res = api_client.get("/api/config")
    assert cfg_res.status_code == 200
    cfg = cfg_res.json()
    assert cfg["policy_wording_file"] == "policy_wording.md"
    assert cfg["claims_manual_file"] == "claims_manual.md"
    assert cfg["max_concurrency"] == 25
    assert cfg["database_backend"] == "sqlite"

    claims_res = api_client.get("/api/claims")
    assert claims_res.status_code == 200
    claims = claims_res.json()
    assert len(claims) == 76
    assert claims[0]["claim_id"] == "CLM-1001"
    assert claims[0]["tier"] == "standard"
    assert claims[0]["status"] == "waiting"

    claim_res = api_client.get("/api/claims/CLM-1001")
    assert claim_res.status_code == 200
    claim = claim_res.json()
    assert claim["amount_claimed"] == 420.0
    assert len(claim["items"]) == 3
    assert len(claim["documents"]) == 4
    assert claim["notes"] == []
    assert claim["pending_inbox_item"] is None
    assert claim["payment"] is None

    policy_res = api_client.get("/api/policies/POL-2009")
    assert policy_res.status_code == 200
    assert policy_res.json()["add_ons"] == ["electronics_plus"]

    customer_res = api_client.get("/api/customers/CUS-3001")
    assert customer_res.status_code == 200
    assert customer_res.json()["name"] == "Maya Patel"

    handlers_res = api_client.get("/api/handlers")
    assert handlers_res.status_code == 200
    assert len(handlers_res.json()) == 5

    status_res = api_client.get("/api/agent/status")
    assert status_res.status_code == 200
    assert "max_concurrency" in status_res.json()


def test_wording_manual_instructions_and_sections(api_client: TestClient) -> None:
    """Verify policy wording, claims manual, single-agent instructions, and search."""
    assert api_client.get("/api/policy-wording").status_code == 200
    assert api_client.get("/api/claims-manual").status_code == 200

    inst_res = api_client.get("/api/instructions")
    assert inst_res.status_code == 200
    inst_data = inst_res.json()
    assert "UnderCover Claim Agent" in inst_data["claim_instructions"]
    assert "queue_instructions" not in inst_data

    assert api_client.get("/api/documents/policy_wording/sections").status_code == 200
    assert api_client.get("/api/documents/claims_manual/sections/7").status_code == 200

    rec_res = api_client.post(
        "/api/claims/CLM-1020/sections-read",
        json={"doc_name": "claims_manual", "section_id": "7"},
    )
    assert rec_res.status_code == 200
    claim_20 = api_client.get("/api/claims/CLM-1020").json()
    assert "Claims Manual — 7. Interpretation notes" in claim_20["sections_read"]

    search_res = api_client.post(
        "/api/documents/search", json={"query": "wild animals monkey"}
    )
    assert search_res.status_code == 200
    assert any("Wild animals" in r["content"] for r in search_res.json())


def test_idempotent_decision_and_single_payment_ledger(
    api_client: TestClient,
) -> None:
    """Verify idempotent decision/payment repeats, conflicting 409s, and payments."""
    step1 = api_client.post(
        "/api/claims/CLM-1001/steps", json={"message": "Reading claim CLM-1001"}
    )
    assert step1.status_code == 200
    assert step1.json()["status"] == "in_progress"

    decision_body = {
        "decision": "approve",
        "payout": 420.0,
        "policy_section": "Section 3: Trip Delay",
        "reason": "Covered delay over 6 hours.",
    }
    dec1 = api_client.post("/api/claims/CLM-1001/decision", json=decision_body)
    assert dec1.status_code == 200
    assert dec1.json()["needs_sign_off"] is False
    assert dec1.json()["claim"]["status"] == "decided"

    # Repeating the exact same decision is idempotent (200)
    dec_repeat = api_client.post("/api/claims/CLM-1001/decision", json=decision_body)
    assert dec_repeat.status_code == 200

    # Conflicting decision on an already-decided claim is rejected (409)
    dec_conflict = api_client.post(
        "/api/claims/CLM-1001/decision",
        json={
            "decision": "decline",
            "payout": 0.0,
            "policy_section": "Section 3",
            "reason": "Changed mind.",
        },
    )
    assert dec_conflict.status_code == 409

    # First payment succeeds and writes one row into payments ledger
    pay1 = api_client.post("/api/claims/CLM-1001/pay", json={"amount": 420.0})
    assert pay1.status_code == 200
    assert pay1.json()["payment_status"] == "paid"
    assert pay1.json()["payment"]["amount"] == 420.0

    # Repeat payment with same amount is idempotent (200) and never duplicates row
    pay_repeat = api_client.post("/api/claims/CLM-1001/pay", json={"amount": 420.0})
    assert pay_repeat.status_code == 200
    payments = api_client.get("/api/payments").json()
    assert len(payments) == 1
    assert payments[0]["claim_id"] == "CLM-1001"

    # Repeat payment with different amount is blocked (409)
    pay_diff = api_client.post("/api/claims/CLM-1001/pay", json={"amount": 500.0})
    assert pay_diff.status_code == 409


def test_handler_inbox_approval_send_back_decline_and_question(
    api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify all 4 Handler Inbox actions persist notes and notify Agent Service."""
    resumed: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(
        agent_client,
        "notify_resume_claim",
        lambda cid, payload: resumed.append((cid, payload)) or True,
    )

    # 1. Over-limit approval on CLM-1003
    dec = api_client.post(
        "/api/claims/CLM-1003/decision",
        json={
            "decision": "approve",
            "payout": 3750.0,
            "policy_section": "Section 7: Emergency Medical",
            "reason": "Covered wrist fracture less $50 deductible.",
        },
    )
    assert dec.status_code == 200
    assert dec.json()["needs_sign_off"] is True

    # Direct over-limit payment is refused with 403 naming the limit
    over_pay = api_client.post("/api/claims/CLM-1003/pay", json={"amount": 3750.0})
    assert over_pay.status_code == 403
    assert "$1,000.00" in over_pay.json()["detail"]

    inbox_up = api_client.post(
        "/api/claims/CLM-1003/inbox",
        json={
            "kind": "approval",
            "prompt_title": "Approve $3,750.00 for CLM-1003",
            "prompt_body": "Emergency wrist fracture.",
            "proposed_payout": 3750.0,
            "policy_section": "Section 7: Emergency Medical",
        },
    )
    assert inbox_up.status_code == 200
    item_id = inbox_up.json()["id"]

    # Upserting again is idempotent (same inbox row ID)
    inbox_up2 = api_client.post(
        "/api/claims/CLM-1003/inbox",
        json={
            "kind": "approval",
            "prompt_title": "Approve $3,750.00 for CLM-1003",
            "prompt_body": "Emergency wrist fracture.",
            "proposed_payout": 3750.0,
            "policy_section": "Section 7: Emergency Medical",
        },
    )
    assert inbox_up2.json()["id"] == item_id

    # Handler approves with note; backend pays directly without needing Agent Service
    resp = api_client.post(
        f"/api/inbox/{item_id}/respond",
        json={
            "action": "approve",
            "note": "Hospital invoice verified.",
        },
        headers=auth_headers(LUKAS_EMAIL),
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["agent_notified"] is False
    assert data["claim"]["status"] == "decided"
    assert data["claim"]["payment_status"] == "paid"
    assert data["claim"]["amount_paid"] == 3750.0
    assert data["claim"]["signed_off_by"] == "HND-04"
    assert data["claim"]["handler_note"] == "Hospital invoice verified."
    assert data["claim"]["payment"]["approved_by_name"] == "Lukas Weber"
    assert len(data["claim"]["notes"]) == 1
    assert resumed == []

    # 2. Send back to agent on CLM-1008
    api_client.post(
        "/api/claims/CLM-1008/decision",
        json={
            "decision": "approve",
            "payout": 2240.0,
            "policy_section": "Section 2",
            "reason": "Tornado damage.",
        },
    )
    sb_item = api_client.post(
        "/api/claims/CLM-1008/inbox",
        json={
            "kind": "approval",
            "prompt_title": "Approve $2,240.00 for CLM-1008",
            "prompt_body": "Tornado cancellation.",
            "proposed_payout": 2240.0,
            "policy_section": "Section 2",
        },
    ).json()
    sb_resp = api_client.post(
        f"/api/inbox/{sb_item['id']}/respond",
        json={
            "action": "send_back",
            "note": "Double check the $200 airline credit.",
        },
        headers=auth_headers(MARCUS_EMAIL),
    )
    assert sb_resp.status_code == 200
    assert sb_resp.json()["claim"]["status"] == "in_progress"
    assert sb_resp.json()["claim"]["decision"] is None

    # 3. Reject & decline completely on CLM-1009
    api_client.post(
        "/api/claims/CLM-1009/decision",
        json={
            "decision": "approve",
            "payout": 1500.0,
            "policy_section": "Section 5",
            "reason": "Proposed payout.",
        },
    )
    rej_item = api_client.post(
        "/api/claims/CLM-1009/inbox",
        json={
            "kind": "approval",
            "prompt_title": "Approve $1,500.00 for CLM-1009",
            "prompt_body": "Proposed payout.",
            "proposed_payout": 1500.0,
            "policy_section": "Section 5",
        },
    ).json()
    rej_resp = api_client.post(
        f"/api/inbox/{rej_item['id']}/respond",
        json={
            "action": "reject_decline",
            "note": "Excluded under unattended items clause.",
        },
        headers=auth_headers(ELENA_EMAIL),
    )
    assert rej_resp.status_code == 200
    assert rej_resp.json()["claim"]["status"] == "decided"
    assert rej_resp.json()["claim"]["decision"] == "decline"
    assert rej_resp.json()["claim"]["payout"] == 0.0

    # 4. Agent question answered by handler on CLM-1010
    q_item = api_client.post(
        "/api/claims/CLM-1010/inbox",
        json={
            "kind": "question",
            "prompt_title": "Question on CLM-1010",
            "prompt_body": "Should we accept the photocopy receipt?",
            "proposed_payout": 0.0,
            "policy_section": "",
        },
    ).json()
    assert api_client.get("/api/claims/CLM-1010").json()["status"] == (
        "waiting_for_handler"
    )
    q_resp = api_client.post(
        f"/api/inbox/{q_item['id']}/respond",
        json={
            "action": "answer_question",
            "note": "Yes, accept it.",
        },
        headers=auth_headers(PRIYA_EMAIL),
    )
    assert q_resp.status_code == 200
    assert q_resp.json()["claim"]["status"] == "in_progress"
    assert len(api_client.get("/api/inbox").json()) == 4


def test_run_dispatch_granular_reset_and_failures(
    api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify single/selected/all run dispatch, failure attempts, and resets."""
    dispatched_batches: list[list[str]] = []
    monkeypatch.setattr(
        agent_client,
        "notify_run_claims",
        lambda ids: dispatched_batches.append(ids) or True,
    )

    r1 = api_client.post("/api/claims/CLM-1001/run", headers=auth_headers(DANA_EMAIL))
    assert r1.status_code == 200
    assert r1.json()["claim_ids"] == ["CLM-1001"]

    r_sel = api_client.post(
        "/api/claims/run-selected",
        json={"claim_ids": ["CLM-1002", "CLM-1004"]},
        headers=auth_headers(DANA_EMAIL),
    )
    assert r_sel.status_code == 200
    assert r_sel.json()["claim_ids"] == ["CLM-1002", "CLM-1004"]

    r_all = api_client.post(
        "/api/claims/run-all",
        json={"limit": 3},
        headers=auth_headers(DANA_EMAIL),
    )
    assert r_all.status_code == 200
    assert len(r_all.json()["claim_ids"]) == 3

    # Decide & pay CLM-1001 and CLM-1002, then reset ONLY CLM-1001
    for cid in ("CLM-1001", "CLM-1002"):
        api_client.post(
            f"/api/claims/{cid}/decision",
            json={
                "decision": "approve",
                "payout": 200.0,
                "policy_section": "Section 3",
                "reason": "Covered.",
            },
        )
        api_client.post(f"/api/claims/{cid}/pay", json={"amount": 200.0})

    reset_one = api_client.post(
        "/api/claims/CLM-1001/reset", headers=auth_headers(DANA_EMAIL)
    )
    assert reset_one.status_code == 200
    assert reset_one.json()["claim"]["status"] == "waiting"
    assert reset_one.json()["claim"]["payment"] is None
    # CLM-1002 must remain paid
    assert api_client.get("/api/claims/CLM-1002").json()["payment_status"] == "paid"

    reset_sel = api_client.post(
        "/api/claims/reset-selected",
        json={"claim_ids": ["CLM-1002"]},
        headers=auth_headers(DANA_EMAIL),
    )
    assert reset_sel.status_code == 200
    assert api_client.get("/api/payments").json() == []

    # Failure attempts: 1st -> waiting, 2nd -> left_for_handler
    f1 = api_client.post("/api/claims/CLM-1005/fail", json={"error": "Timeout 1"})
    assert f1.json()["status"] == "waiting"
    assert f1.json()["attempts"] == 1
    f2 = api_client.post("/api/claims/CLM-1005/fail", json={"error": "Timeout 2"})
    assert f2.json()["status"] == "left_for_handler"
    assert f2.json()["attempts"] == 2

    # Full reset clears all 76 claims
    reset_all = api_client.post("/api/claims/reset", headers=auth_headers(DANA_EMAIL))
    assert reset_all.status_code == 200
    assert len(reset_all.json()["claims"]) == 76
    assert all(c["status"] == "waiting" for c in reset_all.json()["claims"])


def test_sign_off_persists_when_agent_offline_and_404s(
    api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify sign-off stands when Agent Service is unreachable and 404s work."""
    monkeypatch.setattr(
        agent_client, "notify_resume_claim", lambda _cid, _payload: False
    )
    assert api_client.get("/api/claims/CLM-9999").status_code == 404
    assert api_client.get("/api/policies/POL-9999").status_code == 404
    assert api_client.get("/api/customers/CUS-9999").status_code == 404
    assert (
        api_client.post(
            "/api/claims/CLM-1001/sign-off",
            json={"note": ""},
            headers=auth_headers(DANA_EMAIL),
        ).status_code
        == 409
    )

    api_client.post(
        "/api/claims/CLM-1003/decision",
        json={
            "decision": "approve",
            "payout": 3750.0,
            "policy_section": "Section 7",
            "reason": "Emergency surgery.",
        },
    )
    so = api_client.post(
        "/api/claims/CLM-1003/sign-off",
        json={"note": "Approved offline"},
        headers=auth_headers(DANA_EMAIL),
    )
    assert so.status_code == 200
    assert so.json()["signed_off_by"] == "HND-01"
    assert so.json()["status"] == "decided"
    assert so.json()["payment_status"] == "paid"
    assert so.json()["amount_paid"] == 3750.0
    assert len(api_client.get("/api/payments").json()) == 1


def test_prechecks_trip_timing_handles_cancellation_and_return_delay() -> None:
    """Verify pre-departure cancellations and return delays are marked valid."""
    departs = date(2026, 8, 21)
    returns = date(2026, 8, 28)

    ok_cancel, note_cancel = backend_prechecks._evaluate_trip_timing(
        "trip_cancellation", date(2026, 8, 19), departs, returns
    )
    assert ok_cancel is True
    assert "Pre-departure" in note_cancel

    ok_delay, note_delay = backend_prechecks._evaluate_trip_timing(
        "trip_delay", date(2026, 8, 29), departs, returns
    )
    assert ok_delay is True
    assert "Return-journey" in note_delay

    ok_baggage, _ = backend_prechecks._evaluate_trip_timing(
        "baggage", date(2026, 8, 19), departs, returns
    )
    assert ok_baggage is False


def test_stop_all_claims_endpoint_returns_in_progress_to_waiting(
    api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify /api/claims/stop-all notifies Agent Service and stops active runs."""
    # Mark CLM-1001 decided (must remain untouched) and CLM-1002 in_progress
    api_client.post(
        "/api/claims/CLM-1001/decision",
        json={
            "decision": "decline",
            "payout": 0.0,
            "policy_section": "Section 9",
            "reason": "Excluded.",
        },
    )
    api_client.post("/api/claims/CLM-1002/run", headers=auth_headers(DANA_EMAIL))
    assert api_client.get("/api/claims/CLM-1002").json()["status"] == "in_progress"

    stop_called: list[bool] = []
    monkeypatch.setattr(
        agent_client,
        "notify_stop_all",
        lambda: (
            stop_called.append(True)
            or {"status": "stopped", "stopped_claim_ids": ["CLM-1002"]}
        ),
    )

    res = api_client.post("/api/claims/stop-all", headers=auth_headers(DANA_EMAIL))
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "stopped"
    assert body["agent_notified"] is True
    assert "CLM-1002" in body["stopped_claim_ids"]
    assert stop_called == [True]

    clm2 = api_client.get("/api/claims/CLM-1002").json()
    assert clm2["status"] == "waiting"
    assert any("Stopped by handler" in step["message"] for step in clm2["steps"])
    assert api_client.get("/api/claims/CLM-1001").json()["status"] == "decided"


def test_agent_openapi_document_and_over_limit_pay_403(
    api_client: TestClient,
) -> None:
    """Verify /api/agent/openapi.json has exact 8 ops, no servers, and pay 403 first."""
    unauth = TestClient(app)
    assert unauth.get("/api/agent/openapi.json").status_code == 401
    assert (
        unauth.get(
            "/api/agent/openapi.json", headers=auth_headers(DANA_EMAIL)
        ).status_code
        == 200
    )

    doc_res = unauth.get("/api/agent/openapi.json", headers=agent_headers())
    assert doc_res.status_code == 200
    doc = doc_res.json()
    assert "servers" not in doc

    op_ids: set[str] = set()
    pay_op: dict[str, Any] | None = None
    for methods in doc["paths"].values():
        for op in methods.values():
            op_id = op["operationId"]
            op_ids.add(op_id)
            desc = op.get("description", "").strip()
            assert desc
            assert "\n" not in desc
            param_names = {p["name"].lower() for p in op.get("parameters", [])}
            assert "x-api-key" not in param_names
            assert "authorization" not in param_names
            if op_id == "pay_claim":
                pay_op = op

    assert op_ids == {
        "get_claim",
        "get_policy",
        "get_claim_history",
        "search_documents",
        "read_section",
        "calculate_payout",
        "record_decision",
        "pay_claim",
    }
    assert pay_op is not None
    pay_schema = doc["components"]["schemas"]["PayRequest"]
    assert "amount" in pay_schema["properties"]

    # Over-limit payment gets 403 naming the limit BEFORE checking the claim decision
    over_res = api_client.post("/api/claims/CLM-1901/pay", json={"amount": 4800.0})
    assert over_res.status_code == 403
    assert "$1,000.00" in over_res.json()["detail"]

    # Within-limit payment on an unapproved claim still reaches claim validation (409)
    under_res = api_client.post("/api/claims/CLM-1901/pay", json={"amount": 400.0})
    assert under_res.status_code == 409
