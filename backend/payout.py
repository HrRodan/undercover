"""Deterministic UnderCover payout calculation rules for approved claims."""

from math import ceil, inf

from backend.schemas import (
    Benefit,
    PayoutCalculationResponse,
    PayoutCalculationStep,
    PayoutLine,
    PolicyDetail,
)

CASH_LIMIT = 100.0
HOTEL_NIGHT_LIMIT = 350.0
MEALS_PER_TRAVELER_PER_DAY = 35.0
DEFAULT_ELECTRONICS_PLUS_LIMIT = 1200.0

_BENEFIT_MAX_ATTR: dict[Benefit, str] = {
    "trip_cancellation": "trip_cancellation_max",
    "trip_interruption": "trip_cancellation_max",
    "trip_delay": "trip_delay_max",
    "baggage_delay": "baggage_delay_max",
    "baggage": "baggage_max",
    "passport": "passport_max",
    "emergency_medical": "emergency_medical_max",
}


def _step(description: str, amount: float) -> PayoutCalculationStep:
    """Create one calculation step rounded to the nearest cent."""
    return PayoutCalculationStep(step=description, amount=round(amount, 2))


def _electronics_limit(policy: PolicyDetail) -> float:
    """Return the per-item electronics limit for the policy."""
    for add_on in policy.add_on_details:
        if (
            add_on.add_on == "electronics_plus"
            and add_on.electronics_per_item_limit is not None
        ):
            return add_on.electronics_per_item_limit
    if "electronics_plus" in policy.add_ons:
        return DEFAULT_ELECTRONICS_PLUS_LIMIT
    return policy.plan_details.per_item_limit


def _limit_for_line(line: PayoutLine, policy: PolicyDetail) -> float:
    """Return the maximum payable amount for one line before benefit caps."""
    travelers = max(1, len(policy.travelers))
    if line.kind == "item":
        return policy.plan_details.per_item_limit * line.quantity
    if line.kind == "electronics":
        return _electronics_limit(policy) * line.quantity
    if line.kind == "hotel":
        rooms = ceil(travelers / 2)
        return HOTEL_NIGHT_LIMIT * rooms * line.nights
    if line.kind == "meals_without_receipts":
        days = ceil(line.hours / 24)
        return MEALS_PER_TRAVELER_PER_DAY * travelers * days
    return inf


def _eligible_step(line: PayoutLine, policy: PolicyDetail) -> PayoutCalculationStep:
    """Return the capped eligible amount step for a single non-cash line."""
    limit = _limit_for_line(line, policy)
    if line.amount > limit:
        return _step(f"{line.description}, limited to ${limit:,.2f}", limit)
    return _step(line.description, line.amount)


def _benefit_maximum(policy: PolicyDetail, benefit: Benefit) -> float:
    """Return the plan's benefit maximum, capped at trip cost when applicable."""
    attr = _BENEFIT_MAX_ATTR[benefit]
    maximum = float(getattr(policy.plan_details, attr))
    if benefit in ("trip_cancellation", "trip_interruption"):
        return min(maximum, policy.trip.trip_cost)
    return maximum


def calculate_claim_payout(
    policy: PolicyDetail,
    benefit: Benefit,
    lines: list[PayoutLine],
    paid_by_others: float,
    approval_limit: float,
) -> PayoutCalculationResponse:
    """Calculate the itemized payout for an approved claim under UnderCover rules."""
    calculation = [
        _eligible_step(line, policy) for line in lines if line.kind != "cash"
    ]
    cash = sum(line.amount for line in lines if line.kind == "cash")
    if cash > 0:
        calculation.append(
            _step(f"Cash, up to ${CASH_LIMIT:,.0f} in all", min(cash, CASH_LIMIT))
        )

    total = sum(entry.amount for entry in calculation)
    if paid_by_others > 0:
        calculation.append(
            _step("Less what others have paid or refunded", -paid_by_others)
        )
        total -= paid_by_others

    if benefit in policy.plan_details.deductible_applies_to and total > 0:
        deductible = min(policy.plan_details.deductible, total)
        if deductible > 0:
            calculation.append(_step("Less the deductible", -deductible))
            total -= deductible

    maximum = _benefit_maximum(policy, benefit)
    if total > maximum:
        calculation.append(
            _step(
                f"Less the amount over the maximum of ${maximum:,.0f}",
                maximum - total,
            )
        )
        total = maximum

    if total < 0:
        calculation.append(_step("Nothing is left to pay", -total))
        total = 0.0

    payout = round(total, 2)
    return PayoutCalculationResponse(
        calculation=calculation,
        payout=payout,
        needs_sign_off=payout > approval_limit,
    )
