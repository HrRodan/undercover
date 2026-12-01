"""Deterministic pre-checks for UnderCover claims before LLM evaluation."""

from datetime import date

from backend.schemas import (
    ClaimDetail,
    ClaimPrechecks,
    CustomerDetail,
    PolicyDetail,
)

_REPEAT_WINDOW_DAYS = 365
_REPEAT_PRIOR_THRESHOLD = 2


def _parse_iso(value: str) -> date | None:
    """Parse an ISO YYYY-MM-DD date string, returning None if malformed."""
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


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
    incident_within_trip = (
        departs <= incident <= returns
        if departs is not None and incident is not None and returns is not None
        else False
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
        prior_claims_in_12_months=prior_in_12m,
        triggers_siu_repeat_rule=prior_in_12m >= _REPEAT_PRIOR_THRESHOLD,
        possible_duplicate_claims=duplicates,
        item_count=len(claim.items),
        item_descriptions=[item.description for item in claim.items],
    )
