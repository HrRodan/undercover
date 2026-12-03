"""Initial database seed loaders and default instructions for the UnderCover backend."""

import json
import threading
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import DEFAULT_DATA_DIR, get_backend_config
from backend.models import (
    AddOnRecord,
    ClaimRecord,
    ClaimsManualRecord,
    CompanyRecord,
    CustomerRecord,
    HandlerRecord,
    InstructionsRecord,
    PlanRecord,
    PolicyRecord,
    PolicyWordingRecord,
    QueueRunRecord,
)

DATA_DIR = DEFAULT_DATA_DIR

QUEUE_INSTRUCTIONS = "\n".join(
    [
        "You are the UnderCover Queue Agent, overseeing the claims queue at "
        "UnderCover Travel Insurance.",
        "",
        "Your workflow for running the queue:",
        "1. Call `get_waiting_claims()` to inspect the waiting claims in scope for "
        "this run.",
        "2. Plan your work by calling `write_todos(todos)` with one item per claim "
        "in the order you choose (`status='to_do'`).",
        "3. For each claim, update its to-do status to `in_progress`, delegate it "
        "to a fresh claim helper via `work_claim(claim_id)`, and update the to-do "
        "list as claims complete (`done`) or are escalated (`left_for_handler`).",
        "4. If a claim fails on its first attempt (`returned to waiting queue`), "
        "call `work_claim(claim_id)` one more time to retry it. If a claim fails "
        "twice, leave it as `left_for_handler` and continue.",
        "5. Before finishing, call `check_missed_claims()` to verify that no "
        "waiting claim within the run cap was missed.",
        "6. Finish with a concise handover summary for the claims handlers listing "
        "what was decided, any payouts awaiting handler sign-off (>$1,000), and "
        "any claims left for a handler.",
    ]
)

CLAIM_INSTRUCTIONS = "\n".join(
    [
        "You are the UnderCover Claim Subagent deciding one travel insurance "
        "claim under Policy Wording 2026.1 and Claims Handling Manual 2026.2 "
        "(both provided below). The claim, policy, customer history, and "
        "deterministic `prechecks` are pre-loaded in the user message.",
        "",
        "Mandatory decision checks (verify all before calling any tool):",
        "0. **External Fact Lookup (`qdrant-find`):** Before deciding or "
        "calling `calculate_payout`, call `qdrant-find(query)` for any named "
        "storm, strike, unfamiliar product/device brand (for Electronics Plus), "
        "dive site, river, or activity operator mentioned in the claim whose "
        "announcement date, device type, depth, river grade, or activity type "
        "is not explicitly stated in the claim documents. Batch multiple "
        "`qdrant-find` calls in parallel if needed.",
        "1. **SIU Pre-Checks (Manual §§8–9):**",
        "   - If `prechecks.triggers_siu_repeat_rule` is `true` (3rd+ claim in "
        "12 months, counting declined/open claims) -> `refer` to SIU (`0.0`).",
        "   - If `prechecks.possible_duplicate_claims` is non-empty (same "
        "incident date & claim type already filed) -> `refer` to SIU (`0.0`).",
        "   - Compare police/carrier report contents against `claim.items` and "
        "story: if an expensive claimed item is missing from the police report "
        "on an otherwise covered claim, or a post-incident receipt predates "
        "the incident or has the wrong location, or docs are altered -> "
        "`refer` to SIU (`0.0`). Apply clear policy exclusions (such as "
        "unattended belongings on a beach while swimming or in a car outside "
        "a locked trunk/glove box) with `decline` rather than referring. Note: "
        "original purchase receipts for stolen/lost belongings and advance "
        "bookings (such as prepaid event or conference registrations) naturally "
        "predate the incident—exclude consequential losses rather than "
        "referring; claiming artistic/sentimental value on a physical item "
        "(e.g., sketchbook) is NOT a conflict—pay the receipted physical value "
        "and exclude the artwork/data.",
        "2. **Timing, Deadlines & Exclusions:**",
        "   - **Trip dates (`prechecks.trip_timing_note`):** Pre-departure "
        "`trip_cancellation` naturally occurs before `departs_on` (valid under "
        "Policy §2, NOT excluded by §9); return `trip_delay` continues past "
        "`returns_on` until home (Policy §3 / Manual §7).",
        "   - **Known events (`Never covered`):** Compare any storm naming "
        "date or strike announcement date in the documents against "
        "`prechecks.policy_purchased_on`. If publicly known before purchase -> "
        "`decline`.",
        "   - **24-hour police report (Baggage theft):** Compute the exact "
        "hours between the theft date/time and police report date/time. If "
        "> 24 hours (or never reported) -> `decline`.",
        "   - **Covered reasons & thresholds:** Trip Delay covers ONLY "
        "mechanical/crew problem, canceled service, severe weather, or strike "
        "(decline any other cause, even if the delay exceeds the waiting "
        "period). Family member is strictly spouse/partner, child, parent, "
        "sibling, grandparent, or grandchild (cousins/friends are NOT covered "
        "-> `decline`). Adventure sports apply ONLY to listed thresholds "
        "(scuba deeper than 10m; white-water rafting above grade 3 — 9m scuba "
        "and grade 3 rafting are covered without the add-on). Check trip "
        "dates, filing window (<= 90 days), waiting periods, and 60-day "
        "pre-existing look-back.",
        "3. **Required Documents (Manual §5):**",
        "   - Missing required document -> `refer` with a document request. "
        "For Trip Delay, the carrier letter MUST explicitly state the cause of "
        "the delay (times alone without cause -> `refer`). Personal accidental "
        "loss (not in carrier custody) needs only a short incident note/letter "
        "(no carrier baggage report).",
        "   - For Cancellation/Interruption, supplier cancellation/refund "
        "letters confirming amounts paid and refunded count as proof of "
        "payment (and a non-refundable booking receipt + medical/weather proof "
        "suffices when no refunds apply).",
        "   - Wild animals (Manual §7) are covered as accidental loss/damage "
        "with a hotel/guide/tour/park statement (no police report needed); "
        "rats/mice stay excluded.",
        "4. **Payout Calculation (`calculate_payout`):**",
        "   - If approving, ALWAYS call `calculate_payout(policy_id, benefit, "
        "lines, paid_by_others, other_payments)`; never do payout math in your "
        "head. Include EVERY covered line from `claim.items` at its FULL gross "
        "claimed amount (NEVER pre-subtract refunds/credits from `lines`). "
        "Omit only excluded lines such as consequential losses or follow-up "
        "care AFTER returning home (necessary on-trip visits before return, "
        "such as stitch removal during the trip, are covered). Combine split "
        "lines of one pair/set (suit jacket + trousers, camera + lens) into "
        "ONE `quantity=1` line; set `quantity` for multi-unit lines of "
        "separate items.",
        "   - `kind='electronics'` is STRICTLY ONLY for phones, tablets, "
        "laptops, cameras/lenses, e-readers, and smartwatches; headphones, "
        "consoles, speakers, hair dryers, and other devices MUST use "
        "`kind='item'`.",
        "   - Pass a single refund/credit/third-party payment in "
        "`paid_by_others` OR multiple positive amounts in `other_payments` "
        "(no zeros, never both). If the tool returns an error or flags "
        "`unmapped_claim_items`, fix and re-call `calculate_payout`. If "
        "payout is `0.0`, `decline`.",
        "5. **Record Decision & Pay:**",
        "   - Call `decide_claim(claim_id, reason, policy_section, decision, "
        "payout)` with 2–3 plain sentences citing the section; ensure "
        "`decision` and `payout` strictly match `reason`.",
        "   - If `decision == 'approve'` and `0 < payout <= 1000`, call "
        "`pay_claim(claim_id, payout)` after `decide_claim`. For payouts "
        "> $1,000, payment waits for handler sign-off so do NOT call "
        "`pay_claim`.",
    ]
)

DEFAULT_INSTRUCTIONS = (
    "# Queue Agent Instructions\n\n"
    f"{QUEUE_INSTRUCTIONS}\n\n"
    "# Claim Subagent Instructions\n\n"
    f"{CLAIM_INSTRUCTIONS}"
)


def read_json(filename: str) -> Any:
    """Read and parse a JSON file from the configured data directory."""
    cfg = get_backend_config()
    return json.loads((cfg.data_dir / filename).read_text(encoding="utf-8"))


def read_text(filename: str) -> str:
    """Read a UTF-8 text file from the configured data directory."""
    cfg = get_backend_config()
    return (cfg.data_dir / filename).read_text(encoding="utf-8")


def _seed_company_and_docs(session: Session) -> None:
    """Seed company settings, policy wording, claims manual, and instructions."""
    cfg = get_backend_config()
    company_data = read_json(cfg.company_file)
    session.add(
        CompanyRecord(
            id=1,
            name=company_data["name"],
            currency=company_data["currency"],
            payout_approval_limit=float(company_data["payout_approval_limit"]),
            claim_filing_window_days=int(company_data["claim_filing_window_days"]),
            pre_existing_look_back_days=int(
                company_data["pre_existing_look_back_days"]
            ),
            policy_wording_version=company_data["policy_wording_version"],
            claims_manual_version=company_data["claims_manual_version"],
            raw_json=json.dumps(company_data),
        )
    )
    session.add(
        PolicyWordingRecord(
            version=company_data["policy_wording_version"],
            content=read_text(cfg.policy_wording_file),
        )
    )
    session.add(
        ClaimsManualRecord(
            version=company_data["claims_manual_version"],
            content=read_text(cfg.claims_manual_file),
        )
    )
    session.add(
        InstructionsRecord(
            id=1,
            instructions=DEFAULT_INSTRUCTIONS,
            queue_instructions=QUEUE_INSTRUCTIONS,
            claim_instructions=CLAIM_INSTRUCTIONS,
        )
    )
    session.add(
        QueueRunRecord(
            id=1,
            status="idle",
            cap=25,
            summary="",
            target_claims_json="[]",
        )
    )


def _seed_plans_and_add_ons(session: Session) -> None:
    """Seed insurance plans and add-ons from the configured plans file."""
    cfg = get_backend_config()
    plans_data = read_json(cfg.plans_file)
    deductible_applies_to = json.dumps(plans_data["deductible_applies_to"])
    for plan in plans_data["plans"]:
        session.add(
            PlanRecord(
                plan=plan["plan"],
                name=plan["name"],
                trip_cancellation_max=float(plan["trip_cancellation_max"]),
                trip_delay_waiting_hours=int(plan["trip_delay_waiting_hours"]),
                trip_delay_max=float(plan["trip_delay_max"]),
                baggage_delay_waiting_hours=int(plan["baggage_delay_waiting_hours"]),
                baggage_delay_max=float(plan["baggage_delay_max"]),
                baggage_max=float(plan["baggage_max"]),
                per_item_limit=float(plan["per_item_limit"]),
                passport_max=float(plan["passport_max"]),
                emergency_medical_max=float(plan["emergency_medical_max"]),
                deductible=float(plan["deductible"]),
                deductible_applies_to_json=deductible_applies_to,
            )
        )
    for add_on in plans_data["add_ons"]:
        limit = add_on.get("electronics_per_item_limit")
        session.add(
            AddOnRecord(
                add_on=add_on["add_on"],
                name=add_on["name"],
                effect=add_on["effect"],
                electronics_per_item_limit=float(limit) if limit is not None else None,
            )
        )


def _seed_policies_customers_handlers(session: Session) -> None:
    """Seed policies, customers, and claims handlers."""
    cfg = get_backend_config()
    for pol in read_json(cfg.policies_file):
        session.add(
            PolicyRecord(
                policy_id=pol["policy_id"],
                customer_id=pol["customer_id"],
                plan=pol["plan"],
                add_ons_json=json.dumps(pol["add_ons"]),
                purchased_on=pol["purchased_on"],
                sold_through=pol["sold_through"],
                trip_json=json.dumps(pol["trip"]),
                travelers_json=json.dumps(pol["travelers"]),
                status=pol["status"],
            )
        )
    for cus in read_json(cfg.customers_file):
        session.add(
            CustomerRecord(
                customer_id=cus["customer_id"],
                name=cus["name"],
                email=cus["email"],
                phone=cus["phone"],
                date_of_birth=cus["date_of_birth"],
                address_json=json.dumps(cus["address"]),
                customer_since=cus["customer_since"],
                previous_claims_json=json.dumps(cus["previous_claims"]),
            )
        )
    for hnd in read_json(cfg.handlers_file):
        session.add(
            HandlerRecord(
                handler_id=hnd["handler_id"],
                name=hnd["name"],
                role=hnd["role"],
                email=hnd["email"],
                can_approve_over_limit=bool(hnd["can_approve_over_limit"]),
            )
        )


def _seed_claims(session: Session) -> None:
    """Seed the 25 queue claims in waiting state."""
    cfg = get_backend_config()
    for index, clm in enumerate(read_json(cfg.claims_file)):
        session.add(
            ClaimRecord(
                claim_id=clm["claim_id"],
                queue_order=index,
                policy_id=clm["policy_id"],
                customer_id=clm["customer_id"],
                claim_type=clm["claim_type"],
                submitted_on=clm["submitted_on"],
                incident_date=clm["incident_date"],
                incident_location=clm["incident_location"],
                summary=clm["summary"],
                story=clm["story"],
                items_json=json.dumps(clm["items"]),
                amount_claimed=float(clm["amount_claimed"]),
                documents_json=json.dumps(clm["documents"]),
                status="waiting",
                decision=None,
                payout=None,
                policy_section=None,
                reason=None,
                payment_status="unpaid",
                amount_paid=0.0,
                signed_off_by=None,
                attempts=0,
                sections_read_json="[]",
            )
        )


def seed_all(session: Session) -> None:
    """Run all initial database seeders within the provided session."""
    _seed_company_and_docs(session)
    _seed_plans_and_add_ons(session)
    _seed_policies_customers_handlers(session)
    _seed_claims(session)


def sync_docs_and_instructions(session: Session, write_lock: threading.RLock) -> None:
    """Keep stored instructions, policy wording, and claims manual synchronized."""
    with write_lock:
        cfg = get_backend_config()
        changed = False
        record = session.scalar(
            select(InstructionsRecord).where(InstructionsRecord.id == 1)
        )
        if record is not None and (
            record.instructions != DEFAULT_INSTRUCTIONS
            or record.queue_instructions != QUEUE_INSTRUCTIONS
            or record.claim_instructions != CLAIM_INSTRUCTIONS
        ):
            record.instructions = DEFAULT_INSTRUCTIONS
            record.queue_instructions = QUEUE_INSTRUCTIONS
            record.claim_instructions = CLAIM_INSTRUCTIONS
            changed = True
        wording = session.scalar(select(PolicyWordingRecord))
        latest_wording = read_text(cfg.policy_wording_file)
        if wording is not None and wording.content != latest_wording:
            wording.content = latest_wording
            changed = True
        manual = session.scalar(select(ClaimsManualRecord))
        latest_manual = read_text(cfg.claims_manual_file)
        if manual is None:
            company = session.scalar(select(CompanyRecord).where(CompanyRecord.id == 1))
            ver = company.claims_manual_version if company is not None else "2026.2"
            session.add(ClaimsManualRecord(version=ver, content=latest_manual))
            changed = True
        elif manual.content != latest_manual:
            manual.content = latest_manual
            changed = True
        if changed:
            session.commit()
