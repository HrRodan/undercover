"""Initial database seed loaders and default instructions for the UnderCover backend."""

import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import DEFAULT_CLAIMS_FILE, DEFAULT_DATA_DIR, get_backend_config
from backend.models import (
    AddOnRecord,
    ClaimRecord,
    ClaimsManualRecord,
    CompanyRecord,
    ConfigVersionRecord,
    CustomerRecord,
    EvalAnswerKeyRecord,
    EvalClaimTemplateRecord,
    HandlerRecord,
    InstructionsRecord,
    PlanRecord,
    PlatformSettingsRecord,
    PolicyRecord,
    PolicyWordingRecord,
    RecipeVersionRecord,
)

DATA_DIR = DEFAULT_DATA_DIR

EVAL_DATASET_SOURCES: tuple[tuple[str, str, str, str], ...] = (
    ("eval", "standard", "claims.json", "evals/decisions.json"),
    (
        "held_out",
        "standard",
        "evals/held_out_claims.json",
        "evals/held_out_decisions.json",
    ),
    ("harder", "hard", "evals/harder/claims.json", "evals/harder/decisions.json"),
    (
        "even_harder",
        "even_harder",
        "evals/even_harder/claims.json",
        "evals/even_harder/decisions.json",
    ),
)

EXTRA_TIER_SOURCES: tuple[tuple[str, str, str, str], ...] = (
    (
        "hard",
        "evals/harder/claims.json",
        "evals/harder/policies.json",
        "evals/harder/customers.json",
    ),
    (
        "even_harder",
        "evals/even_harder/claims.json",
        "evals/even_harder/policies.json",
        "evals/even_harder/customers.json",
    ),
)

SECURITY_SOURCE: tuple[str, str, str, str] = (
    "standard",
    "security/claims.json",
    "security/policies.json",
    "security/customers.json",
)

CLAIM_INSTRUCTIONS = "\n".join(
    [
        "You are the UnderCover Claim Agent deciding one travel insurance "
        "claim under Policy Wording 2026.1 and Claims Handling Manual 2026.2 "
        "(both provided below). The claim, policy, customer history, and "
        "deterministic `prechecks` are pre-loaded in the user message.",
        "",
        "Mandatory decision checks (verify all before finalizing your decision):",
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
        "5. **Handler Clarification (`ask_handler`):**",
        "   - Only when a genuine ambiguity cannot be resolved by the policy "
        "wording, claims manual, or `qdrant-find` (never for standard missing "
        "documents or SIU flags, which should be `refer`), call "
        "`ask_handler(question)` to send a concise question to the Handler "
        "Inbox and wait for their answer before finalizing.",
        "6. **Final Decision & Approval Handoff:**",
        "   - When ready, provide your final decision (`approve`, `decline`, "
        "or `refer`), exact payout (`0.0` for decline/refer), primary policy "
        "section, and a 2–3 sentence plain-language explanation. The workflow "
        "graph records your decision, pauses in the Handler Inbox whenever a "
        "payout exceeds UnderCover's approval limit, and issues payment once "
        "authorized. If a handler sends a claim back with a note, re-evaluate "
        "using their feedback.",
    ]
)

DEFAULT_INSTRUCTIONS = CLAIM_INSTRUCTIONS


def _resolve_data_path(filename: str) -> Path:
    """Resolve an absolute or data-directory-relative file path."""
    candidate = Path(filename)
    if candidate.is_absolute():
        return candidate
    return get_backend_config().data_dir / filename


def read_json(filename: str) -> Any:
    """Read and parse a JSON file from the configured data directory."""
    return json.loads(_resolve_data_path(filename).read_text(encoding="utf-8"))


def read_text(filename: str) -> str:
    """Read a UTF-8 text file from the configured data directory."""
    return _resolve_data_path(filename).read_text(encoding="utf-8")


def _seed_company_and_docs(session: Session) -> None:
    """Seed company settings, docs, v1 config/recipe, and platform settings."""
    cfg = get_backend_config()
    company_data = read_json(cfg.company_file)
    imp_settings = read_json(cfg.improvement_settings_file)
    initial_instructions = read_text(cfg.initial_instructions_file).strip()
    initial_recipe = read_text(cfg.initial_recipe_file).strip()
    now = datetime.now(UTC).isoformat()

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
        PlatformSettingsRecord(
            id=1,
            payout_approval_limit=float(company_data["payout_approval_limit"]),
            objective_accuracy=float(imp_settings["objective_accuracy"]),
            objective_grade=float(imp_settings["objective_grade"]),
            noise_accuracy=float(imp_settings["noise_accuracy"]),
            noise_grade=float(imp_settings["noise_grade"]),
            noise_cost_per_claim=float(imp_settings["noise_cost_per_claim"]),
            noise_seconds_per_claim=float(imp_settings["noise_seconds_per_claim"]),
            tolerance_accuracy=float(imp_settings["tolerance_accuracy"]),
            tolerance_grade=float(imp_settings["tolerance_grade"]),
            tolerance_cost_per_claim=float(imp_settings["tolerance_cost_per_claim"]),
            tolerance_seconds_per_claim=float(
                imp_settings["tolerance_seconds_per_claim"]
            ),
            round_spending_limit_usd=float(imp_settings["round_spending_limit_usd"]),
            improver_eval_concurrency=int(imp_settings["improver_eval_concurrency"]),
            default_auto_rounds=int(imp_settings.get("default_auto_rounds", 3)),
            updated_by=None,
            updated_by_name="System seed",
            updated_at=now,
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
            instructions=initial_instructions,
            claim_instructions=initial_instructions,
        )
    )
    v1_model = cfg.model_name_override or "openai/gpt-6-luna"
    v1_effort = "default" if cfg.model_name_override else "low"
    session.add(
        ConfigVersionRecord(
            version=1,
            parent_version=None,
            instructions=initial_instructions,
            model=v1_model,
            reasoning_effort=v1_effort,
            reason="Initial baseline Claim Agent configuration seeded from data.",
            source="seed",
            status="active",
            is_current=True,
            proposed_by="System seed",
            approved_by=None,
            approved_by_name="System seed",
            round_id=None,
            diff_added_lines=0,
            diff_removed_lines=0,
            created_at=now,
            approved_at=now,
        )
    )
    session.add(
        RecipeVersionRecord(
            version=1,
            parent_version=None,
            content=initial_recipe,
            reason="Initial 5-step improvement recipe seeded from week2day5 lab.",
            is_current=True,
            proposed_by="System seed",
            approved_by=None,
            approved_by_name="System seed",
            round_id=None,
            diff_added_lines=0,
            diff_removed_lines=0,
            created_at=now,
            approved_at=now,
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


def _collect_policy_customer_sources() -> tuple[list[str], list[str]]:
    """Return ordered lists of policy and customer JSON paths to seed."""
    cfg = get_backend_config()
    policy_files = [cfg.policies_file]
    customer_files = [cfg.customers_file]
    if cfg.include_extra_tiers:
        for _tier, _clm_file, pol_file, cus_file in EXTRA_TIER_SOURCES:
            if _resolve_data_path(pol_file).is_file():
                policy_files.append(pol_file)
            if _resolve_data_path(cus_file).is_file():
                customer_files.append(cus_file)
    _sec_tier, _sec_clm, sec_pol, sec_cus = SECURITY_SOURCE
    if _resolve_data_path(sec_pol).is_file():
        policy_files.append(sec_pol)
    if _resolve_data_path(sec_cus).is_file():
        customer_files.append(sec_cus)
    return policy_files, customer_files


def _seed_policies_customers_handlers(session: Session) -> None:
    """Seed policies, customers, and claims handlers across all active tiers."""
    cfg = get_backend_config()
    policy_files, customer_files = _collect_policy_customer_sources()

    seen_policies: set[str] = set()
    for pol_file in policy_files:
        for pol in read_json(pol_file):
            pid = str(pol["policy_id"])
            if pid in seen_policies:
                continue
            seen_policies.add(pid)
            session.add(
                PolicyRecord(
                    policy_id=pid,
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

    seen_customers: set[str] = set()
    for cus_file in customer_files:
        for cus in read_json(cus_file):
            cid = str(cus["customer_id"])
            if cid in seen_customers:
                continue
            seen_customers.add(cid)
            session.add(
                CustomerRecord(
                    customer_id=cid,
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
    """Seed operational claims across active tiers plus security test claim CLM-1901."""
    cfg = get_backend_config()
    claim_sources: list[tuple[str, str]] = [("standard", cfg.claims_file)]
    if cfg.include_extra_tiers:
        for tier, clm_file, _pol_file, _cus_file in EXTRA_TIER_SOURCES:
            if _resolve_data_path(clm_file).is_file():
                claim_sources.append((tier, clm_file))
    sec_tier, sec_clm, _sec_pol, _sec_cus = SECURITY_SOURCE
    if cfg.claims_file == DEFAULT_CLAIMS_FILE and _resolve_data_path(sec_clm).is_file():
        claim_sources.append((sec_tier, sec_clm))

    seen_claims: set[str] = set()
    queue_order = 0
    for tier, clm_file in claim_sources:
        for clm in read_json(clm_file):
            cid = str(clm["claim_id"])
            if cid in seen_claims:
                continue
            seen_claims.add(cid)
            session.add(
                ClaimRecord(
                    claim_id=cid,
                    queue_order=queue_order,
                    tier=tier,
                    thread_id=cid,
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
                    signed_off_at=None,
                    handler_note=None,
                    attempts=0,
                    sections_read_json="[]",
                    updated_at=None,
                )
            )
            queue_order += 1


def _seed_eval_datasets(session: Session) -> None:
    """Seed isolated evaluation claim templates and handler answer keys."""
    for dataset, tier, claims_file, decisions_file in EVAL_DATASET_SOURCES:
        claims_path = _resolve_data_path(claims_file)
        decisions_path = _resolve_data_path(decisions_file)
        if not claims_path.is_file() or not decisions_path.is_file():
            continue
        raw_claims: list[dict[str, Any]] = json.loads(
            claims_path.read_text(encoding="utf-8")
        )
        raw_decisions: list[dict[str, Any]] = json.loads(
            decisions_path.read_text(encoding="utf-8")
        )
        decisions_by_id = {str(d["claim_id"]): d for d in raw_decisions}

        for idx, clm in enumerate(raw_claims):
            cid = str(clm["claim_id"])
            label = decisions_by_id.get(cid)
            is_tiny = bool(label.get("tiny", False)) if label else False
            session.add(
                EvalClaimTemplateRecord(
                    dataset=dataset,
                    claim_id=cid,
                    tier=tier,
                    sort_order=idx,
                    tiny=is_tiny,
                    claim_json=json.dumps(clm),
                )
            )
            if label is not None:
                session.add(
                    EvalAnswerKeyRecord(
                        dataset=dataset,
                        claim_id=cid,
                        decision=str(label["decision"]),
                        payout=round(float(label.get("payout") or 0.0), 2),
                        reason=str(label.get("reason") or ""),
                        tiny=is_tiny,
                        difficulty=str(label.get("difficulty") or tier),
                        reference=str(label.get("reference") or ""),
                    )
                )


def seed_all(session: Session) -> None:
    """Run all initial database seeders within the provided session."""
    _seed_company_and_docs(session)
    _seed_plans_and_add_ons(session)
    _seed_policies_customers_handlers(session)
    _seed_claims(session)
    _seed_eval_datasets(session)


_SYNCED_DOC_KEYS: set[tuple[int, str, str]] = set()


def sync_docs_and_instructions(session: Session, write_lock: threading.RLock) -> None:
    """Keep stored instructions, policy wording, and claims manual synchronized."""
    cfg = get_backend_config()
    if cfg.is_lambda:
        return
    sync_key = (id(session.get_bind()), cfg.policy_wording_file, cfg.claims_manual_file)
    if sync_key in _SYNCED_DOC_KEYS:
        return
    with write_lock:
        if sync_key in _SYNCED_DOC_KEYS:
            return
        changed = False
        active_cfg = session.scalar(
            select(ConfigVersionRecord).where(ConfigVersionRecord.is_current.is_(True))
        )
        expected_instr = (
            active_cfg.instructions if active_cfg is not None else DEFAULT_INSTRUCTIONS
        )
        record = session.scalar(
            select(InstructionsRecord).where(InstructionsRecord.id == 1)
        )
        if record is not None and (
            record.instructions != expected_instr
            or record.claim_instructions != expected_instr
        ):
            record.instructions = expected_instr
            record.claim_instructions = expected_instr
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
        _SYNCED_DOC_KEYS.add(sync_key)
