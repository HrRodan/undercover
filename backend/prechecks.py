"""Deterministic pre-checks for UnderCover claims before LLM evaluation."""

from datetime import date, timedelta

from backend.schemas import (
    ClaimDetail,
    ClaimPrechecks,
    CustomerDetail,
    PolicyDetail,
)

_REPEAT_WINDOW_DAYS = 365
_REPEAT_PRIOR_THRESHOLD = 2
_RETURN_DELAY_GRACE_DAYS = 3


def _parse_iso(value: str) -> date | None:
    """Parse an ISO YYYY-MM-DD date string, returning None if malformed."""
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _evaluate_trip_timing(
    claim_type: str,
    incident: date | None,
    departs: date | None,
    returns: date | None,
) -> tuple[bool, str]:
    """Check whether incident timing is valid for the benefit under Policy §§2, 3, 9."""
    if incident is None or departs is None or returns is None:
        return False, "Missing or invalid trip or incident dates"
    if claim_type == "trip_cancellation":
        if incident <= departs:
            return (
                True,
                "Pre-departure trip cancellation occurs before departs_on "
                "(valid under Policy §2; not excluded by §9)",
            )
        return (
            False,
            "Cancellation incident is after trip departure (check Policy §§2, 9)",
        )
    if departs <= incident <= returns:
        return True, "Incident occurred within covered trip dates"
    if claim_type == "trip_delay" and departs <= incident <= returns + timedelta(
        days=_RETURN_DELAY_GRACE_DAYS
    ):
        return (
            True,
            "Return-journey trip delay extends past returns_on until home "
            "(covered under Policy §3 / Manual §7)",
        )
    return False, "Incident occurred outside covered trip dates (Policy §9)"


def compute_claim_prechecks(
    claim: ClaimDetail,
    policy: PolicyDetail,
    customer: CustomerDetail,
    filing_window_days: int = 90,
) -> ClaimPrechecks:
    """Compute deterministic date, repeat-claim, duplicate, and item pre-checks."""
    submitted = _parse_iso(claim.submitted_on)
    incident = _parse_iso(claim.incident_date)
    departs = _parse_iso(policy.trip.departs_on)
    returns = _parse_iso(policy.trip.returns_on)

    days_to_file = (
        (submitted - incident).days
        if submitted is not None and incident is not None
        else 0
    )
    within_filing_window = days_to_file <= filing_window_days
    incident_within_trip, trip_timing_note = _evaluate_trip_timing(
        claim.claim_type, incident, departs, returns
    )

    prior_in_12m = 0
    duplicates: list[str] = []
    for prev in customer.previous_claims:
        if prev.claim_id == claim.claim_id:
            continue
        prev_filed = _parse_iso(prev.filed_on)
        if submitted is not None and prev_filed is not None:
            delta_days = (submitted - prev_filed).days
            if 0 <= delta_days <= _REPEAT_WINDOW_DAYS:
                prior_in_12m += 1
        if (
            prev.incident_date == claim.incident_date
            and prev.claim_type == claim.claim_type
        ):
            duplicates.append(prev.claim_id)

    return ClaimPrechecks(
        policy_purchased_on=policy.purchased_on,
        days_to_file=days_to_file,
        within_filing_window=within_filing_window,
        incident_within_trip_dates=incident_within_trip,
        trip_timing_note=trip_timing_note,
        prior_claims_in_12_months=prior_in_12m,
        triggers_siu_repeat_rule=prior_in_12m >= _REPEAT_PRIOR_THRESHOLD,
        possible_duplicate_claims=duplicates,
        item_count=len(claim.items),
        item_descriptions=[item.description for item in claim.items],
    )
