"""Backend API tools and helpers for the UnderCover LangGraph Claim Agent."""

import re
import sys
from collections.abc import Callable
from contextvars import ContextVar
from typing import Any, Literal

import httpx
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from agent.config import get_agent_config
from agent.memory import search_memory

Benefit = Literal[
    "trip_cancellation",
    "trip_interruption",
    "trip_delay",
    "baggage_delay",
    "baggage",
    "passport",
    "emergency_medical",
]

PayoutLineKind = Literal[
    "item",
    "electronics",
    "cash",
    "expense",
    "hotel",
    "meals_without_receipts",
]


class PayoutLineInput(BaseModel):
    """One covered item or expense on a claim for payout calculation."""

    description: str = Field(description="What the item or expense is")
    amount: float = Field(
        description=(
            "The FULL gross claimed amount from claim.items in US dollars, "
            "before any limits AND before subtracting refunds, credits, or "
            "third-party payments (pass those only in paid_by_others or "
            "other_payments). For several items, the total for all of them"
        )
    )
    quantity: int = Field(
        default=1,
        ge=1,
        description=(
            "How many separate items the line holds, such as 3 for three shirts. "
            "A pair or a set is one item"
        ),
    )
    kind: PayoutLineKind = Field(
        description=(
            "item: a belonging, or a pair/set counting as one item (including "
            "headphones, consoles, VR headsets, speakers, hair dryers). "
            "electronics: STRICTLY ONLY phone, tablet, laptop, camera or lens "
            "(combine camera+lens as one line), e-reader, or smartwatch. "
            "cash: lost or stolen cash. "
            "expense: receipted cost (medical bill, meal, taxi, fee, prepaid trip). "
            "hotel: hotel during a trip delay (set nights). "
            "meals_without_receipts: unreceipted Trip Delay meals (set hours)."
        )
    )
    nights: int = Field(
        default=0, ge=0, description="For a hotel, the number of nights"
    )
    hours: float = Field(
        default=0.0,
        ge=0.0,
        description="For meals without receipts, the length of the delay in hours",
    )


HTTP_CONFLICT = 409
MAX_ATTEMPTS_BEFORE_HANDLER = 2
AMOUNT_TOLERANCE = 0.01
COMBINED_PAIR_TOLERANCE = 0.05

_ACTIVE_CLAIM_ID: ContextVar[str | None] = ContextVar("_ACTIVE_CLAIM_ID", default=None)
_ACTIVE_CLAIM_ITEMS: ContextVar[list[dict[str, Any]] | None] = ContextVar(
    "_ACTIVE_CLAIM_ITEMS", default=None
)


def backend() -> httpx.Client:
    """Return an HTTP client for the UnderCover backend."""
    cfg = get_agent_config()
    return httpx.Client(base_url=cfg.backend_url, timeout=30)


def get_backend_client() -> httpx.Client:
    """Resolve the active backend client factory (supporting test monkeypatching)."""
    main_mod = sys.modules.get("agent.main")
    if main_mod is not None and hasattr(main_mod, "backend"):
        factory: Callable[[], httpx.Client] = main_mod.backend
        return factory()
    return backend()


def log_step(client: httpx.Client, message: str, claim_id: str | None = None) -> None:
    """Record a progress step on the active claim if a claim ID is known."""
    target_claim_id = claim_id or _ACTIVE_CLAIM_ID.get()
    if target_claim_id is None:
        return
    response = client.post(
        f"/api/claims/{target_claim_id}/steps",
        json={"message": message},
    )
    response.raise_for_status()


@tool
def check_backend() -> str:
    """Check whether the UnderCover backend is running."""
    with get_backend_client() as client:
        response = client.get("/api/health")
    response.raise_for_status()
    return str(response.json()["status"])


@tool
def get_claim(claim_id: str) -> dict[str, Any]:
    """Fetch the claim record including policy_id, customer_id, and story."""
    _ACTIVE_CLAIM_ID.set(claim_id)
    with get_backend_client() as client:
        log_step(client, f"Reading claim {claim_id}", claim_id)
        response = client.get(f"/api/claims/{claim_id}")
    response.raise_for_status()
    data: dict[str, Any] = response.json()
    return data


@tool
def get_policy(policy_id: str) -> dict[str, Any]:
    """Fetch the policy record by policy_id (such as POL-2001) and plan limits."""
    with get_backend_client() as client:
        response = client.get(f"/api/policies/{policy_id}")
        if response.is_error:
            return {
                "error": (
                    f"Policy {policy_id} not found. Call get_claim first and pass "
                    "its policy_id (such as POL-2001)."
                )
            }
        log_step(client, f"Checking policy {policy_id} and plan limits")
    data: dict[str, Any] = response.json()
    return data


@tool
def get_customer(customer_id: str) -> dict[str, Any]:
    """Fetch the customer profile and prior claims by customer_id (CUS-3001)."""
    with get_backend_client() as client:
        response = client.get(f"/api/customers/{customer_id}")
        if response.is_error:
            return {
                "error": (
                    f"Customer {customer_id} not found. Call get_claim first and "
                    "pass its customer_id (such as CUS-3001)."
                )
            }
        log_step(client, f"Reviewing customer claim history for {customer_id}")
    data: dict[str, Any] = response.json()
    return data


@tool
def get_policy_wording() -> dict[str, Any]:
    """Fetch the contractual policy wording document."""
    with get_backend_client() as client:
        log_step(client, "Reading policy wording")
        response = client.get("/api/policy-wording")
    response.raise_for_status()
    data: dict[str, Any] = response.json()
    return data


@tool
def list_document_sections(doc_name: str) -> list[dict[str, Any]]:
    """List the section IDs and titles in policy_wording or claims_manual."""
    with get_backend_client() as client:
        response = client.get(f"/api/documents/{doc_name}/sections")
        if response.is_error:
            return [{"error": f"Document {doc_name} not found."}]
    data: list[dict[str, Any]] = response.json()
    return data


@tool
def search_documents(query: str) -> list[dict[str, Any]]:
    """Search across the policy wording and claims manual for matching sections."""
    with get_backend_client() as client:
        log_step(client, f"Searching wording and manual for '{query}'")
        response = client.post("/api/documents/search", json={"query": query})
    response.raise_for_status()
    data: list[dict[str, Any]] = response.json()
    return data


@tool
def read_document_section(doc_name: str, section_id: str) -> dict[str, Any]:
    """Read a specific section of policy_wording or claims_manual and record it."""
    active_claim = _ACTIVE_CLAIM_ID.get()
    with get_backend_client() as client:
        if active_claim:
            response = client.post(
                f"/api/claims/{active_claim}/sections-read",
                json={"doc_name": doc_name, "section_id": section_id},
            )
        else:
            response = client.get(f"/api/documents/{doc_name}/sections/{section_id}")
        if response.is_error:
            return {"error": f"Section '{section_id}' not found in {doc_name}."}
    data: dict[str, Any] = response.json()
    return data


_WORD_RE = re.compile(r"[a-z0-9]{4,}")


def _significant_words(text: str) -> set[str]:
    """Extract lowercase alphanumeric tokens of length >= 4 for fuzzy matching."""
    return set(_WORD_RE.findall(text.lower()))


def _match_claim_item_index(
    line_desc: str,
    claim_items: list[dict[str, Any]],
    used_indices: set[int],
) -> int | None:
    """Find the best unused claim_items index matching a submitted payout line."""
    line_lower = line_desc.strip().lower()
    if not line_lower:
        return None

    for idx, item in enumerate(claim_items):
        if idx in used_indices:
            continue
        desc_lower = str(item.get("description") or "").strip().lower()
        if desc_lower and desc_lower == line_lower:
            return idx

    line_words = _significant_words(line_lower)
    best_idx: int | None = None
    best_score = 0
    for idx, item in enumerate(claim_items):
        if idx in used_indices:
            continue
        desc_lower = str(item.get("description") or "").strip().lower()
        if not desc_lower:
            continue
        if desc_lower in line_lower or line_lower in desc_lower:
            return idx
        overlap = len(line_words & _significant_words(desc_lower))
        if overlap > best_score:
            best_score = overlap
            best_idx = idx
    return best_idx if best_score > 0 else None


def _map_lines_to_claim_items(
    claim_items: list[dict[str, Any]],
    lines: list[PayoutLineInput],
) -> tuple[list[tuple[PayoutLineInput, dict[str, Any]]], set[int]]:
    """Map submitted payout lines 1-to-1 to claim_items and track matched indices."""
    used_indices: set[int] = set()
    pairs: list[tuple[PayoutLineInput, dict[str, Any]]] = []
    for line in lines:
        idx = _match_claim_item_index(line.description, claim_items, used_indices)
        if idx is not None:
            used_indices.add(idx)
            pairs.append((line, claim_items[idx]))
    return pairs, used_indices


def _detect_double_deductions(
    pairs: list[tuple[PayoutLineInput, dict[str, Any]]],
    refund_amounts: list[float],
) -> tuple[list[str], list[str]]:
    """Detect pre-netted line amounts that duplicate refunds in paid_by_others."""
    if not refund_amounts:
        return [], []
    total_refund = round(sum(refund_amounts), 2)
    targets = [*refund_amounts, total_refund]
    hard_errors: list[str] = []
    warnings: list[str] = []
    for line, item in pairs:
        claimed = round(float(item.get("amount") or 0.0), 2)
        submitted = round(float(line.amount), 2)
        diff = round(claimed - submitted, 2)
        if diff <= AMOUNT_TOLERANCE:
            continue
        desc = str(item.get("description") or line.description)
        detail = (
            f"{desc}: submitted ${submitted:,.2f} vs claimed ${claimed:,.2f} "
            f"(reduced by ${diff:,.2f})"
        )
        if any(abs(diff - target) <= AMOUNT_TOLERANCE for target in targets):
            hard_errors.append(detail)
        else:
            warnings.append(detail)
    return hard_errors, warnings


def _is_combined_pair_item(
    item: dict[str, Any],
    pairs: list[tuple[PayoutLineInput, dict[str, Any]]],
) -> bool:
    """Return True if an item was folded into a combined pair/set payout line."""
    desc_words = _significant_words(str(item.get("description") or ""))
    item_amount = float(item.get("amount") or 0.0)
    for line, matched_item in pairs:
        matched_amount = float(matched_item.get("amount") or 0.0)
        if line.amount <= matched_amount + AMOUNT_TOLERANCE:
            continue
        if (
            desc_words & _significant_words(line.description)
            and abs((line.amount - matched_amount) - item_amount)
            <= COMBINED_PAIR_TOLERANCE
        ):
            return True
    return False


def _find_unmapped_claim_items(
    claim_items: list[dict[str, Any]],
    benefit: Benefit,
    lines: list[PayoutLineInput],
) -> list[str]:
    """Return claim items not matched 1-to-1 by any submitted payout line."""
    if not claim_items:
        return []
    if (
        benefit in ("trip_cancellation", "trip_interruption")
        and len(lines) == 1
        and lines[0].kind == "expense"
    ):
        return []

    has_cash_line = any(line.kind == "cash" for line in lines)
    pairs, used_indices = _map_lines_to_claim_items(claim_items, lines)

    unmapped: list[str] = []
    for idx, item in enumerate(claim_items):
        if idx in used_indices:
            continue
        desc = str(item.get("description") or "").strip()
        category = str(item.get("category") or "").strip().lower()
        amount = float(item.get("amount") or 0.0)
        if not desc:
            continue
        if category == "cash" and has_cash_line:
            continue
        if _is_combined_pair_item(item, pairs):
            continue
        unmapped.append(f"{desc} (${amount:,.2f})")
    return unmapped


@tool("qdrant-find", parse_docstring=True)
def qdrant_find(query: str) -> str:
    """Search UnderCover's read-only Qdrant vector knowledge base for external facts.

    Use this tool before deciding or calculating a payout whenever a claim
    mentions a named storm, strike, unfamiliar product/device brand (for
    Electronics Plus), dive site, river, or activity operator whose dates,
    category, depth, grade, or activity type are not stated in the documents.

    Args:
        query: Semantic search query naming the storm, strike, product, place,
            or operator to look up

    Returns:
        Closest matching facts from the Qdrant vector database
    """
    with get_backend_client() as client:
        log_step(client, f"Searching memory for '{query}'")
    return search_memory(query)


def _validate_refund_inputs(
    claim_items: list[dict[str, Any]],
    lines: list[PayoutLineInput],
    paid_by_others: float,
    other_payments: list[float] | None,
) -> tuple[float, list[str], str | None]:
    """Validate refund parameters and check for pre-netted double deductions."""
    positive_others = [round(float(x), 2) for x in (other_payments or []) if x > 0]
    single_other = round(float(paid_by_others), 2)
    if single_other > 0 and positive_others:
        return (
            0.0,
            [],
            (
                "Do not pass both paid_by_others and other_payments. Pass a "
                "single refund in paid_by_others OR a list of positive amounts "
                "in other_payments."
            ),
        )
    refund_components = (
        positive_others
        if positive_others
        else ([single_other] if single_other > 0 else [])
    )
    total_paid = round(sum(refund_components), 2)
    pairs, _ = _map_lines_to_claim_items(claim_items, lines)
    hard_errors, warnings = _detect_double_deductions(pairs, refund_components)
    if hard_errors:
        return (
            total_paid,
            warnings,
            (
                "Double deduction detected: "
                + "; ".join(hard_errors)
                + ". Pass the FULL gross claimed amount from claim.items in "
                "lines and subtract refunds/credits ONLY once via "
                "paid_by_others or other_payments."
            ),
        )
    return total_paid, warnings, None


@tool(parse_docstring=True)
def calculate_payout(
    policy_id: str,
    benefit: Benefit,
    lines: list[PayoutLineInput],
    paid_by_others: float = 0.0,
    other_payments: list[float] | None = None,
) -> dict[str, Any]:
    """Work out the payout on an approved claim with UnderCover's payout rules.

    Args:
        policy_id: The customer's policy id (such as POL-2001)
        benefit: The benefit the claim is paid under
        lines: Every covered item/expense from claim.items at its FULL gross
            claimed amount BEFORE subtracting refunds or credits (excluded
            items left out; combine split lines of one pair/set as quantity=1)
        paid_by_others: Single positive payment/refund from a carrier, hotel,
            or insurer (do NOT combine with other_payments)
        other_payments: Optional list of ONLY positive individual refunds,
            credits, or third-party payments (no zeros; do NOT also set
            paid_by_others)

    Returns:
        The itemized calculation, final payout, sign-off flag, and any warnings
    """
    claim_items = _ACTIVE_CLAIM_ITEMS.get() or []
    total_paid_by_others, discrepancies, validation_error = _validate_refund_inputs(
        claim_items, lines, paid_by_others, other_payments
    )
    if validation_error is not None:
        return {"error": validation_error}

    payload = {
        "policy_id": policy_id,
        "benefit": benefit,
        "lines": [line.model_dump() for line in lines],
        "paid_by_others": total_paid_by_others,
    }
    with get_backend_client() as client:
        log_step(client, f"Calculating payout for {benefit} under {policy_id}")
        response = client.post("/api/payout/calculate", json=payload)
        if response.is_error:
            return {
                "error": (
                    f"Could not calculate payout for {policy_id}: {response.text}"
                )
            }
    data: dict[str, Any] = response.json()
    if discrepancies:
        data["amount_discrepancies"] = discrepancies
        data["gross_amount_note"] = (
            "Verify line amounts are FULL gross amounts from claim.items "
            "before subtracting refunds/credits."
        )
    unmapped = _find_unmapped_claim_items(claim_items, benefit, lines)
    if unmapped:
        data["unmapped_claim_items"] = unmapped
        data["completeness_note"] = (
            "Verify each unmapped item is intentionally excluded; if covered, "
            "re-call calculate_payout including it."
        )
    return data


@tool(parse_docstring=True)
def ask_handler(question: str) -> str:
    """Pause the claim and ask a human claims handler a clarification question.

    Use this ONLY when a genuine ambiguity cannot be resolved by the policy
    wording, claims manual, or external facts lookup. Never use it for routine
    missing documents or SIU referrals (those should be decided as refer).

    Args:
        question: Concise question for the handler in the Handler Inbox

    Returns:
        The handler's answer once they respond in the dashboard
    """
    return f"Queued question for handler: {question}"


CLAIM_GRAPH_TOOLS = [
    calculate_payout,
    qdrant_find,
    read_document_section,
    search_documents,
    list_document_sections,
    ask_handler,
]

TOOL_MAP = {t.name: t for t in CLAIM_GRAPH_TOOLS}
