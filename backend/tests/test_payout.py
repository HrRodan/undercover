"""Unit and API tests for the deterministic UnderCover payout calculator."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import prechecks
from backend.main import app
from backend.schemas import (
    ClaimDetail,
    CustomerDetail,
    PolicyDetail,
    PreviousClaim,
)
from backend.tests.auth_helpers import agent_headers, install_test_api_key


@pytest.fixture
def payout_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Return a TestClient wired to an isolated SQLite database."""
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / "payout_test.db"))
    install_test_api_key(monkeypatch)
    return TestClient(app, headers=agent_headers())


def test_baggage_payout_economy_multi_item_cash_and_deductible(
    payout_client: TestClient,
) -> None:
    """Verify Economy baggage caps, quantity, cash cap, refund, and deductible."""
    # POL-2007 is an Economy policy (per-item $150, baggage max $1,000, deductible $100)
    res = payout_client.post(
        "/api/payout/calculate",
        json={
            "policy_id": "POL-2007",
            "benefit": "baggage",
            "lines": [
                {
                    "description": "Hard-shell suitcase",
                    "amount": 239.99,
                    "quantity": 1,
                    "kind": "item",
                },
                {
                    "description": "Three T-shirts",
                    "amount": 74.97,
                    "quantity": 3,
                    "kind": "item",
                },
                {
                    "description": "Cash in wallet",
                    "amount": 90.0,
                    "quantity": 1,
                    "kind": "cash",
                },
                {
                    "description": "Cash in pocket",
                    "amount": 60.0,
                    "quantity": 1,
                    "kind": "cash",
                },
            ],
            "paid_by_others": 100.0,
        },
    )
    assert res.status_code == 200
    data = res.json()
    # 150.00 (suitcase) + 74.97 (shirts) + 100.00 (cash cap) - 100 (others) - 100 (ded)
    assert data["payout"] == 124.97
    assert data["needs_sign_off"] is False
    assert any("Cash, up to $100" in s["step"] for s in data["calculation"])


def test_electronics_plus_addon_and_sign_off_flag(payout_client: TestClient) -> None:
    """Verify Electronics Plus raises electronics limit to $1,200 and flags >$1,000."""
    # POL-2009 has electronics_plus add-on
    res = payout_client.post(
        "/api/payout/calculate",
        json={
            "policy_id": "POL-2009",
            "benefit": "baggage",
            "lines": [
                {
                    "description": "Laptop",
                    "amount": 1800.0,
                    "quantity": 1,
                    "kind": "electronics",
                },
                {
                    "description": "Headphones",
                    "amount": 600.0,
                    "quantity": 1,
                    "kind": "item",
                },
            ],
            "paid_by_others": 0.0,
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["payout"] > 1000.0
    assert data["needs_sign_off"] is True
    assert data["calculation"][0]["amount"] == 1200.0


def test_trip_delay_hotel_meals_and_benefit_max_no_deductible(
    payout_client: TestClient,
) -> None:
    """Verify Trip Delay caps hotel/unreceipted meals and applies no deductible."""
    # POL-2001 is Premium: trip_delay_max = $800, deductible = $50 (not on trip_delay)
    res = payout_client.post(
        "/api/payout/calculate",
        json={
            "policy_id": "POL-2001",
            "benefit": "trip_delay",
            "lines": [
                {
                    "description": "Airport hotel",
                    "amount": 480.0,
                    "quantity": 1,
                    "kind": "hotel",
                    "nights": 1,
                },
                {
                    "description": "Meals without receipts",
                    "amount": 120.0,
                    "quantity": 1,
                    "kind": "meals_without_receipts",
                    "hours": 19.0,
                },
                {
                    "description": "Taxi",
                    "amount": 55.0,
                    "quantity": 1,
                    "kind": "expense",
                },
            ],
            "paid_by_others": 0.0,
        },
    )
    assert res.status_code == 200
    data = res.json()
    # 1 room * $350 + travelers * $35 * 1 day + $55 taxi, no deductible
    steps = [s["step"] for s in data["calculation"]]
    assert not any("deductible" in s.lower() for s in steps)
    assert data["payout"] <= 800.0


def test_trip_cancellation_capped_at_trip_cost_and_zero_floor(
    payout_client: TestClient,
) -> None:
    """Verify trip cancellation caps at trip_cost and floors negative net at $0."""
    pol = payout_client.get("/api/policies/POL-2001").json()
    trip_cost = float(pol["trip"]["trip_cost"])

    capped = payout_client.post(
        "/api/payout/calculate",
        json={
            "policy_id": "POL-2001",
            "benefit": "trip_cancellation",
            "lines": [
                {
                    "description": "Prepaid tour",
                    "amount": trip_cost + 5000.0,
                    "quantity": 1,
                    "kind": "expense",
                }
            ],
            "paid_by_others": 0.0,
        },
    )
    assert capped.status_code == 200
    expected_max = min(float(pol["plan_details"]["trip_cancellation_max"]), trip_cost)
    assert capped.json()["payout"] == round(expected_max, 2)

    zeroed = payout_client.post(
        "/api/payout/calculate",
        json={
            "policy_id": "POL-2001",
            "benefit": "baggage",
            "lines": [
                {
                    "description": "Jacket",
                    "amount": 80.0,
                    "quantity": 1,
                    "kind": "item",
                }
            ],
            "paid_by_others": 200.0,
        },
    )
    assert zeroed.status_code == 200
    assert zeroed.json()["payout"] == 0.0
    assert zeroed.json()["needs_sign_off"] is False

    missing = payout_client.post(
        "/api/payout/calculate",
        json={
            "policy_id": "POL-9999",
            "benefit": "baggage",
            "lines": [],
            "paid_by_others": 0.0,
        },
    )
    assert missing.status_code == 404


def test_claim_context_endpoint_and_deterministic_prechecks(
    payout_client: TestClient,
) -> None:
    """Verify GET /api/claims/{id}/context returns bundled records and pre-checks."""
    res = payout_client.get("/api/claims/CLM-1001/context")
    assert res.status_code == 200
    bundle = res.json()
    assert bundle["claim"]["claim_id"] == "CLM-1001"
    assert bundle["policy"]["policy_id"] == "POL-2001"
    assert bundle["customer"]["customer_id"] == "CUS-3001"
    checks = bundle["prechecks"]
    assert checks["within_filing_window"] is True
    assert checks["item_count"] == len(bundle["claim"]["items"])
    assert checks["triggers_siu_repeat_rule"] is False
    assert checks["possible_duplicate_claims"] == []

    # Verify repeat-claim (>=2 prior in 12m) and duplicate detection
    claim_model = ClaimDetail.model_validate(bundle["claim"])
    policy_model = PolicyDetail.model_validate(bundle["policy"])
    customer_model = CustomerDetail.model_validate(bundle["customer"])
    customer_model.previous_claims = [
        PreviousClaim(
            claim_id="CLM-0901",
            filed_on=claim_model.submitted_on,
            incident_date=claim_model.incident_date,
            claim_type=claim_model.claim_type,
            summary="Duplicate loss",
            outcome="approved",
            amount_paid=420.0,
        ),
        PreviousClaim(
            claim_id="CLM-0902",
            filed_on=claim_model.submitted_on,
            incident_date="2026-01-10",
            claim_type="baggage",
            summary="Earlier declined claim",
            outcome="declined",
            amount_paid=0.0,
        ),
    ]
    computed = prechecks.compute_claim_prechecks(
        claim_model, policy_model, customer_model
    )
    assert computed.prior_claims_in_12_months == 2
    assert computed.triggers_siu_repeat_rule is True
    assert computed.possible_duplicate_claims == ["CLM-0901"]

    assert payout_client.get("/api/claims/CLM-9999/context").status_code == 404
