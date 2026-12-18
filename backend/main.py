"""The UnderCover backend REST API."""

from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi.openapi.utils import get_openapi
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session

from agent.tracing import TraceSpec, flush_traces, traced_span
from backend import (
    agent_client,
    config_versions,
    db,
    improvement,
    payout,
    prechecks,
    settings_store,
)
from backend.auth import (
    AgentOrHandler,
    CurrentHandler,
    RequireAgentKey,
    SeniorHandler,
)
from backend.schemas import (
    AgentRunDetail,
    AgentRunSummary,
    AgentRuntimeConfig,
    AgentStatusResponse,
    AggregateMetricsSummary,
    AllowedModelDetail,
    AutoImprovementSessionDetail,
    BulkResetResponse,
    ClaimContextResponse,
    ClaimDecisionResponse,
    ClaimDetail,
    ClaimModelCallDetail,
    ClaimResetResponse,
    ClaimsManualResponse,
    ClaimSummary,
    ClaimWorkSegmentDetail,
    ConfigDiffResponse,
    ConfigResponse,
    ConfigRollbackDetail,
    ConfigVersionDetail,
    CreateAutoSessionInternalRequest,
    CreateRoundInternalRequest,
    CreateRunRequest,
    CustomerDetail,
    DecideProposalRequest,
    DecisionRequest,
    DocumentSearchRequest,
    DocumentSectionDetail,
    DocumentSectionSummary,
    EvalBudgetCheckRequest,
    EvalBudgetCheckResponse,
    FailClaimRequest,
    FinishRunRequest,
    HandlerDetail,
    HandlerInboxItemDetail,
    ImprovementRoundDetail,
    InboxRespondRequest,
    InboxRespondResponse,
    InstructionsResponse,
    OptimizerContextResponse,
    PaymentDetail,
    PayoutCalculationRequest,
    PayoutCalculationResponse,
    PayRequest,
    PlatformSettingsDetail,
    PolicyDetail,
    PolicyWordingResponse,
    PrepareEvaluationRequest,
    PrepareEvaluationResponse,
    RecipeDiffResponse,
    RecipeVersionDetail,
    RecordModelCallRequest,
    RecordWorkSegmentRequest,
    RegisterRunClaimsRequest,
    RejectProposalRequest,
    ResetSelectedClaimsRequest,
    RollbackConfigRequest,
    RollbackConfigResponse,
    RunAcceptedResponse,
    RunAllClaimsRequest,
    RunSelectedClaimsRequest,
    ScoreEvaluationRequest,
    SectionReadRequest,
    SignOffRequest,
    StartAutoImprovementRequest,
    StartDispatchRequest,
    StartEvaluationRequest,
    StartRunAcceptedResponse,
    StepRequest,
    StopAllResponse,
    StopRunningRunsResponse,
    StopStaleRoundsResponse,
    UpdateAutoSessionInternalRequest,
    UpdateRoundStateRequest,
    UpdateSettingsRequest,
    UpsertInboxItemRequest,
    VerdictResponse,
)

app = FastAPI(title="UnderCover")
_HTTP_ERROR_MIN = 400
_AGENT_OPENAPI_OPERATIONS = frozenset(
    {
        "get_claim",
        "get_policy",
        "get_claim_history",
        "search_documents",
        "read_section",
        "calculate_payout",
        "record_decision",
        "pay_claim",
    }
)

DbSession = Annotated[Session, Depends(db.get_session)]


@app.get("/api/health", operation_id="health")
def health() -> dict[str, str]:
    """Check that the backend is running."""
    return {"status": "ok"}


@app.get("/api/agent/openapi.json", operation_id="get_agent_openapi")
def get_agent_openapi(_actor: AgentOrHandler) -> dict[str, Any]:
    """Return the OpenAPI document containing only the Claim Agent's eight tools."""
    agent_routes = [
        route
        for route in app.routes
        if isinstance(route, APIRoute)
        and route.operation_id in _AGENT_OPENAPI_OPERATIONS
    ]
    schema = get_openapi(
        title="UnderCover Claim Agent API",
        version="1.0.0",
        routes=agent_routes,
    )
    schema.pop("servers", None)
    return schema


@app.get("/api/config", operation_id="get_config")
def get_config(_handler: CurrentHandler) -> ConfigResponse:
    """Return the active file, model, database, and concurrency configuration."""
    return db.get_config_response()


@app.get("/api/agent/status", operation_id="get_agent_status")
def get_agent_status(_handler: CurrentHandler) -> AgentStatusResponse:
    """Return live worker count and active claim IDs from the Agent Service."""
    raw = agent_client.fetch_agent_status()
    return AgentStatusResponse(
        status=str(raw.get("status", "offline")),
        active_workers=int(raw.get("active_workers", 0)),
        queued_claims=int(raw.get("queued_claims", 0)),
        max_concurrency=int(raw.get("max_concurrency", 25)),
        active_claims=[str(cid) for cid in raw.get("active_claims", [])],
        active_run_id=(str(raw["active_run_id"]) if raw.get("active_run_id") else None),
        active_run_kind=(
            str(raw["active_run_kind"]) if raw.get("active_run_kind") else None
        ),
    )


@app.get("/api/claims", operation_id="list_claims")
def list_claims(_actor: AgentOrHandler, session: DbSession) -> list[ClaimSummary]:
    """Return all claims in queue order."""
    return db.list_claims(session)


@app.get("/api/claims/{claim_id}", operation_id="get_claim")
def get_claim(claim_id: str, _actor: AgentOrHandler, session: DbSession) -> ClaimDetail:
    """Return the full claim record including steps, notes, payment, and inbox."""
    return db.get_claim_detail(session, claim_id)


@app.get("/api/claims/{claim_id}/context", operation_id="get_claim_context")
def get_claim_context(
    claim_id: str, _agent: RequireAgentKey, session: DbSession
) -> ClaimContextResponse:
    """Return bundled claim, policy, customer history, and deterministic pre-checks."""
    claim = db.get_claim_detail(session, claim_id)
    policy = db.get_policy_detail(session, claim.policy_id)
    customer = db.get_customer_detail(session, claim.customer_id)
    window = db.get_filing_window_days(session)
    checks = prechecks.compute_claim_prechecks(
        claim=claim,
        policy=policy,
        customer=customer,
        filing_window_days=window,
    )
    return ClaimContextResponse(
        claim=claim,
        policy=policy,
        customer=customer,
        prechecks=checks,
    )


@app.get("/api/policies/{policy_id}", operation_id="get_policy")
def get_policy(
    policy_id: str, _actor: AgentOrHandler, session: DbSession
) -> PolicyDetail:
    """Return a policy with its plan limits and add-on details."""
    return db.get_policy_detail(session, policy_id)


@app.get("/api/customers/{customer_id}", operation_id="get_claim_history")
def get_claim_history(
    customer_id: str, _actor: AgentOrHandler, session: DbSession
) -> CustomerDetail:
    """Return a customer profile and prior claim history."""
    return db.get_customer_detail(session, customer_id)


@app.get("/api/auth/me", operation_id="get_current_handler_profile")
def get_current_handler_profile(handler: CurrentHandler) -> HandlerDetail:
    """Return the signed-in claims handler profile verified from the JWT."""
    return handler


@app.get("/api/handlers", operation_id="list_handlers")
def list_handlers(_handler: CurrentHandler, session: DbSession) -> list[HandlerDetail]:
    """Return all claims handlers."""
    return db.list_handlers(session)


@app.get("/api/payments", operation_id="list_payments")
def list_payments(_handler: CurrentHandler, session: DbSession) -> list[PaymentDetail]:
    """Return all recorded single-payout entries from the payments ledger."""
    return db.list_payments(session)


@app.get("/api/inbox", operation_id="list_inbox_items")
def list_inbox_items(
    _actor: AgentOrHandler, session: DbSession
) -> list[HandlerInboxItemDetail]:
    """Return all pending and resolved handler inbox items."""
    return db.list_inbox_items(session)


@app.post("/api/claims/{claim_id}/inbox", operation_id="upsert_inbox_item")
def upsert_inbox_item(
    claim_id: str,
    payload: UpsertInboxItemRequest,
    _agent: RequireAgentKey,
    session: DbSession,
) -> HandlerInboxItemDetail:
    """Idempotently create or update a pending handler inbox item for a claim."""
    return db.upsert_inbox_item(session, claim_id, payload)


@app.post("/api/inbox/{item_id}/respond", operation_id="respond_to_inbox_item")
def respond_to_inbox_item(
    item_id: int,
    payload: InboxRespondRequest,
    handler: CurrentHandler,
    session: DbSession,
) -> InboxRespondResponse:
    """Record a handler inbox response and asynchronously resume the claim agent."""
    spec = TraceSpec(
        name=f"handler-inbox-{payload.action}",
        as_type="span",
        session_id=f"inbox-item-{item_id}",
        user_id=handler.handler_id,
        tags=["undercover", "handler-inbox", payload.action],
        metadata={
            "item_id": item_id,
            "handler_id": handler.handler_id,
            "action": payload.action,
        },
        trace_name=f"handler-inbox-{payload.action}",
        input_data={**payload.model_dump(), "handler_id": handler.handler_id},
    )
    with traced_span(spec) as observation:
        claim_detail, inbox_item, resume_payload = db.respond_to_inbox_item(
            session, item_id, payload, handler.handler_id
        )
        notified = (
            agent_client.notify_resume_claim(claim_detail.claim_id, resume_payload)
            if payload.action in ("send_back", "answer_question")
            else False
        )
        observation.update(
            output={
                "claim_id": claim_detail.claim_id,
                "status": claim_detail.status,
                "action": payload.action,
                "agent_notified": notified,
            }
        )
    flush_traces()
    return InboxRespondResponse(
        claim=claim_detail,
        inbox_item=inbox_item,
        agent_notified=notified,
    )


@app.get("/api/policy-wording", operation_id="get_policy_wording")
def get_policy_wording(
    _actor: AgentOrHandler, session: DbSession
) -> PolicyWordingResponse:
    """Return the active contractual policy wording."""
    return db.get_policy_wording_doc(session)


@app.get("/api/claims-manual", operation_id="get_claims_manual")
def get_claims_manual(
    _actor: AgentOrHandler, session: DbSession
) -> ClaimsManualResponse:
    """Return the active internal claims handling manual."""
    return db.get_claims_manual_doc(session)


@app.get(
    "/api/documents/{doc_name}/sections",
    operation_id="list_document_sections",
)
def list_document_sections(
    doc_name: str, _agent: RequireAgentKey, session: DbSession
) -> list[DocumentSectionSummary]:
    """List section identifiers and titles for the policy wording or claims manual."""
    return db.list_document_sections(session, doc_name)


@app.get(
    "/api/documents/{doc_name}/sections/{section_id}",
    operation_id="read_section",
)
def read_section(
    doc_name: str,
    section_id: str,
    _agent: RequireAgentKey,
    session: DbSession,
) -> DocumentSectionDetail:
    """Return a single section of the policy wording or claims manual."""
    return db.get_document_section(session, doc_name, section_id)


@app.post(
    "/api/documents/search",
    operation_id="search_documents",
)
def search_documents(
    payload: DocumentSearchRequest,
    _agent: RequireAgentKey,
    session: DbSession,
) -> list[DocumentSectionDetail]:
    """Search across the policy wording and claims manual for matching sections."""
    return db.search_document_sections(session, payload.query)


@app.post(
    "/api/claims/{claim_id}/sections-read",
    operation_id="record_claim_section_read",
)
def record_claim_section_read(
    claim_id: str,
    payload: SectionReadRequest,
    _agent: RequireAgentKey,
    session: DbSession,
) -> DocumentSectionDetail:
    """Read a document section and record it on the specified claim."""
    return db.record_claim_section_read(
        session, claim_id, payload.doc_name, payload.section_id
    )


@app.get("/api/instructions", operation_id="get_instructions")
def get_instructions(
    _actor: AgentOrHandler, session: DbSession
) -> InstructionsResponse:
    """Return the read-only system instructions for the UnderCover Claim Agent."""
    return db.get_instructions_doc(session)


@app.get("/api/agent/config/active", operation_id="get_active_agent_config")
def get_active_agent_config(
    _agent: RequireAgentKey, session: DbSession
) -> AgentRuntimeConfig:
    """Return the score-free active configuration for the Claim Agent."""
    return config_versions.get_agent_runtime_config(session)


@app.get("/api/agent/config/{version}", operation_id="get_agent_config_version")
def get_agent_config_version(
    version: int, _agent: RequireAgentKey, session: DbSession
) -> AgentRuntimeConfig:
    """Return one score-free configuration version for the Claim Agent."""
    return config_versions.get_agent_runtime_config(session, version=version)


@app.get("/api/config-versions", operation_id="list_config_versions")
def list_config_versions(
    _handler: CurrentHandler, session: DbSession
) -> list[ConfigVersionDetail]:
    """Return all Claim Agent configuration versions with held-out scores."""
    return config_versions.list_config_versions(session)


@app.get("/api/config-versions/rollbacks", operation_id="list_config_rollbacks")
def list_config_rollbacks(
    _handler: CurrentHandler, session: DbSession
) -> list[ConfigRollbackDetail]:
    """Return the audit log of manual configuration rollbacks newest first."""
    return config_versions.list_config_rollbacks(session)


@app.get(
    "/api/config-versions/diff/{from_version}/{to_version}",
    operation_id="diff_config_versions",
)
def diff_config_versions(
    from_version: int,
    to_version: int,
    _handler: CurrentHandler,
    session: DbSession,
) -> ConfigDiffResponse:
    """Compute a structured difflib comparison between two configuration versions."""
    return config_versions.diff_config_versions(session, from_version, to_version)


@app.get("/api/config-versions/{version}", operation_id="get_config_version")
def get_config_version(
    version: int, _actor: AgentOrHandler, session: DbSession
) -> ConfigVersionDetail:
    """Return a single Claim Agent configuration version with its scores."""
    return config_versions.get_config_version(session, version)


@app.post(
    "/api/config-versions/{version}/rollback",
    operation_id="rollback_config_version",
)
def rollback_config_version(
    version: int,
    payload: RollbackConfigRequest,
    handler: SeniorHandler,
    session: DbSession,
) -> RollbackConfigResponse:
    """Roll back the active Claim Agent configuration to an earlier version."""
    return config_versions.rollback_to_version(
        session, version, payload.reason, handler, db._WRITE_LOCK
    )


@app.get("/api/improvement/recipes", operation_id="list_recipe_versions")
def list_recipe_versions(
    _actor: AgentOrHandler, session: DbSession
) -> list[RecipeVersionDetail]:
    """Return all improver recipe versions ordered newest first."""
    return config_versions.list_recipe_versions(session)


@app.get(
    "/api/improvement/recipes/diff/{from_version}/{to_version}",
    operation_id="diff_recipe_versions",
)
def diff_recipe_versions(
    from_version: int,
    to_version: int,
    _handler: CurrentHandler,
    session: DbSession,
) -> RecipeDiffResponse:
    """Compute a structured difflib comparison between two recipe versions."""
    return config_versions.diff_recipe_versions(session, from_version, to_version)


@app.get("/api/settings", operation_id="get_platform_settings")
def get_platform_settings(
    _handler: CurrentHandler, session: DbSession
) -> PlatformSettingsDetail:
    """Return the current operational and self-improvement settings."""
    return settings_store.get_settings(session)


@app.put("/api/settings", operation_id="update_platform_settings")
def update_platform_settings(
    payload: UpdateSettingsRequest,
    handler: SeniorHandler,
    session: DbSession,
) -> PlatformSettingsDetail:
    """Update editable platform and improvement settings as a senior handler."""
    return settings_store.update_settings(session, payload, handler, db._WRITE_LOCK)


@app.get("/api/allowed-models", operation_id="list_allowed_models")
def list_allowed_models(_actor: AgentOrHandler) -> list[AllowedModelDetail]:
    """Return the read-only list of models allowed for the Claim Agent."""
    return settings_store.get_allowed_models()


@app.post("/api/claims/{claim_id}/steps", operation_id="record_claim_step")
def record_claim_step(
    claim_id: str,
    payload: StepRequest,
    _agent: RequireAgentKey,
    session: DbSession,
) -> ClaimDetail:
    """Record a progress step while the agent works on a claim."""
    return db.record_step(session, claim_id, payload.message)


@app.post(
    "/api/claims/{claim_id}/model-calls",
    operation_id="record_claim_model_call",
)
def record_claim_model_call(
    claim_id: str,
    payload: RecordModelCallRequest,
    _agent: RequireAgentKey,
    session: DbSession,
) -> ClaimModelCallDetail:
    """Record token usage, OpenRouter cost, and latency for one LLM call."""
    return db.record_claim_model_call(session, claim_id, payload)


@app.get(
    "/api/claims/{claim_id}/model-calls",
    operation_id="list_claim_model_calls",
)
def list_claim_model_calls(
    claim_id: str, _handler: CurrentHandler, session: DbSession
) -> list[ClaimModelCallDetail]:
    """Return all recorded LLM calls for a claim in chronological order."""
    return db.list_claim_model_calls(session, claim_id)


@app.post(
    "/api/claims/{claim_id}/work-segments",
    operation_id="record_claim_work_segment",
)
def record_claim_work_segment(
    claim_id: str,
    payload: RecordWorkSegmentRequest,
    _agent: RequireAgentKey,
    session: DbSession,
) -> ClaimWorkSegmentDetail:
    """Record an active agent work segment excluding any wait for handler sign-off."""
    return db.record_claim_work_segment(session, claim_id, payload)


@app.get("/api/metrics/summary", operation_id="get_metrics_summary")
def get_metrics_summary(
    _handler: CurrentHandler, session: DbSession
) -> AggregateMetricsSummary:
    """Return aggregated cost, token, and time metrics across operational claims."""
    return db.get_metrics_summary(session)


@app.post("/api/payout/calculate", operation_id="calculate_payout")
def calculate_payout(
    payload: PayoutCalculationRequest,
    _agent: RequireAgentKey,
    session: DbSession,
) -> PayoutCalculationResponse:
    """Calculate the itemized payout for an approved claim under UnderCover rules."""
    policy = db.get_policy_detail(session, payload.policy_id)
    approval_limit = db.get_approval_limit(session)
    return payout.calculate_claim_payout(
        policy=policy,
        benefit=payload.benefit,
        lines=payload.lines,
        paid_by_others=payload.paid_by_others,
        approval_limit=approval_limit,
    )


@app.post("/api/claims/{claim_id}/decision", operation_id="record_decision")
def record_decision(
    claim_id: str,
    payload: DecisionRequest,
    _agent: RequireAgentKey,
    session: DbSession,
) -> ClaimDecisionResponse:
    """Record a claim decision idempotently and return whether sign-off is needed."""
    claim_detail, needs_sign_off = db.record_decision(session, claim_id, payload)
    return ClaimDecisionResponse(claim=claim_detail, needs_sign_off=needs_sign_off)


@app.post("/api/claims/{claim_id}/pay", operation_id="pay_claim")
def pay_claim(
    claim_id: str,
    payload: PayRequest,
    _agent: RequireAgentKey,
    session: DbSession,
) -> ClaimDetail:
    """Pay an approved claim once when the amount is within the approval limit."""
    return db.pay_claim_amount(session, claim_id, payload.amount)


@app.post("/api/claims/{claim_id}/fail", operation_id="fail_claim")
def fail_claim(
    claim_id: str,
    payload: FailClaimRequest,
    _agent: RequireAgentKey,
    session: DbSession,
) -> ClaimDetail:
    """Record a failed attempt on a claim and reset or leave for a handler."""
    return db.fail_claim_attempt(session, claim_id, payload.error)


@app.post("/api/claims/{claim_id}/sign-off", operation_id="sign_off_claim")
def sign_off_claim(
    claim_id: str,
    payload: SignOffRequest,
    handler: CurrentHandler,
    session: DbSession,
) -> ClaimDetail:
    """Record handler sign-off on a held claim and pay it directly."""
    spec = TraceSpec(
        name=f"handler-sign-off: {claim_id}",
        as_type="span",
        session_id=f"claim-{claim_id}-{claim_id}",
        user_id=handler.handler_id,
        tags=["undercover", "handler-sign-off"],
        metadata={"claim_id": claim_id, "handler_id": handler.handler_id},
        trace_name=f"handler-sign-off: {claim_id}",
        input_data={"claim_id": claim_id, "handler_id": handler.handler_id},
    )
    with traced_span(spec) as observation:
        result, _resume_payload = db.sign_off_claim_payout(
            session, claim_id, handler.handler_id, payload.note
        )
        observation.update(
            output={
                "claim_id": result.claim_id,
                "status": result.status,
                "signed_off_by": result.signed_off_by,
                "payment_status": result.payment_status,
            }
        )
    flush_traces()
    return result


@app.post("/api/claims/{claim_id}/run", operation_id="run_claim_agent")
def run_claim_agent(
    claim_id: str, _handler: CurrentHandler, session: DbSession
) -> RunAcceptedResponse:
    """Dispatch a single claim to the UnderCover Agent Service."""
    dispatched = db.prepare_claims_for_dispatch(
        session, [claim_id], force_reset_decided=True
    )
    notified = agent_client.notify_run_claims(dispatched)
    return RunAcceptedResponse(
        status="accepted" if dispatched else "skipped",
        claim_ids=dispatched,
        agent_notified=notified,
    )


@app.post("/api/claims/run-selected", operation_id="run_selected_claims")
def run_selected_claims(
    payload: RunSelectedClaimsRequest, _handler: CurrentHandler, session: DbSession
) -> RunAcceptedResponse:
    """Dispatch a selected group of claims to run in parallel in the Agent Service."""
    dispatched = db.prepare_claims_for_dispatch(
        session, payload.claim_ids, force_reset_decided=True
    )
    notified = agent_client.notify_run_claims(dispatched)
    return RunAcceptedResponse(
        status="accepted" if dispatched else "skipped",
        claim_ids=dispatched,
        agent_notified=notified,
    )


@app.post("/api/claims/run-all", operation_id="run_all_claims")
def run_all_claims(
    payload: RunAllClaimsRequest, _handler: CurrentHandler, session: DbSession
) -> RunAcceptedResponse:
    """Dispatch up to limit waiting claims to run in parallel in the Agent Service."""
    waiting_ids = db.select_waiting_claim_ids(session, payload.limit)
    dispatched = db.prepare_claims_for_dispatch(
        session, waiting_ids, force_reset_decided=False
    )
    notified = agent_client.notify_run_claims(dispatched)
    return RunAcceptedResponse(
        status="accepted" if dispatched else "skipped",
        claim_ids=dispatched,
        agent_notified=notified,
    )


@app.post("/api/dispatches/start", operation_id="start_dispatch")
def start_dispatch(
    payload: StartDispatchRequest, _handler: CurrentHandler
) -> StartRunAcceptedResponse:
    """Start a swarm dispatch with concurrency N for up to max_claims claims."""
    status_code, body = agent_client.start_dispatch(
        payload.concurrency, payload.max_claims
    )
    if status_code >= _HTTP_ERROR_MIN:
        raise HTTPException(
            status_code=status_code,
            detail=str(body.get("detail") or "Unable to start dispatch."),
        )
    return StartRunAcceptedResponse(
        status=str(body.get("status", "accepted")),
        run_id=str(body.get("run_id", "")),
        kind="dispatch",
        concurrency=int(body.get("concurrency", payload.concurrency)),
        message=str(body.get("message", "Dispatch started.")),
    )


@app.post("/api/runs", operation_id="create_agent_run")
def create_agent_run(
    payload: CreateRunRequest, _agent: RequireAgentKey, session: DbSession
) -> AgentRunDetail:
    """Create a new persisted dispatch or evaluation run record."""
    return db.create_agent_run(session, payload)


@app.get("/api/runs", operation_id="list_agent_runs")
def list_agent_runs(
    _handler: CurrentHandler, session: DbSession
) -> list[AgentRunSummary]:
    """Return all dispatch and evaluation runs ordered newest first."""
    return db.list_agent_runs(session)


@app.get("/api/runs/{run_id}", operation_id="get_agent_run")
def get_agent_run(
    run_id: str, _handler: CurrentHandler, session: DbSession
) -> AgentRunDetail:
    """Return full details, per-claim tracking, and summary for one run."""
    return db.get_agent_run_detail(session, run_id)


@app.post("/api/runs/{run_id}/claims", operation_id="register_agent_run_claims")
def register_agent_run_claims(
    run_id: str,
    payload: RegisterRunClaimsRequest,
    _agent: RequireAgentKey,
    session: DbSession,
) -> AgentRunDetail:
    """Register target claim IDs against a running dispatch or evaluation."""
    return db.register_agent_run_claims(session, run_id, payload.claim_ids)


@app.post("/api/runs/{run_id}/finish", operation_id="finish_agent_run")
def finish_agent_run(
    run_id: str,
    payload: FinishRunRequest,
    _agent: RequireAgentKey,
    session: DbSession,
) -> AgentRunDetail:
    """Finalize a run's aggregates and terminal status."""
    return db.finish_agent_run(session, run_id, payload.status)


@app.post("/api/runs/stop-running", operation_id="stop_running_agent_runs")
def stop_running_agent_runs(
    _agent: RequireAgentKey, session: DbSession
) -> StopRunningRunsResponse:
    """Mark every currently running dispatch or evaluation as stopped."""
    return StopRunningRunsResponse(stopped_run_ids=db.stop_running_agent_runs(session))


@app.post("/api/evaluations/start", operation_id="start_evaluation")
def start_evaluation(
    payload: StartEvaluationRequest, _handler: CurrentHandler
) -> StartRunAcceptedResponse:
    """Start a labelled dataset evaluation at concurrency N via the Agent Service."""
    status_code, body = agent_client.start_evaluation(
        payload.dataset, payload.tiny_only, payload.concurrency
    )
    if status_code >= _HTTP_ERROR_MIN:
        raise HTTPException(
            status_code=status_code,
            detail=str(body.get("detail") or "Unable to start evaluation."),
        )
    return StartRunAcceptedResponse(
        status=str(body.get("status", "accepted")),
        run_id=str(body.get("run_id", "")),
        kind="evaluation",
        concurrency=int(body.get("concurrency", payload.concurrency)),
        message=str(body.get("message", "Evaluation started.")),
    )


@app.post("/api/evaluations/prepare", operation_id="prepare_evaluation")
def prepare_evaluation(
    payload: PrepareEvaluationRequest,
    _agent: RequireAgentKey,
    session: DbSession,
) -> PrepareEvaluationResponse:
    """Create an evaluation run and provision isolated claim copies."""
    return db.prepare_evaluation_run(session, payload)


@app.post("/api/evaluations/{run_id}/score", operation_id="score_evaluation")
def score_evaluation(
    run_id: str,
    payload: ScoreEvaluationRequest,
    _agent: RequireAgentKey,
    session: DbSession,
) -> AgentRunDetail:
    """Finalize an evaluation run and score all copies against handler decisions."""
    return db.score_evaluation_run(session, run_id, payload.status)


@app.get("/api/evaluations", operation_id="list_evaluations")
def list_evaluations(
    _handler: CurrentHandler, session: DbSession
) -> list[AgentRunSummary]:
    """Return all evaluation runs ordered newest first for the Scoreboard."""
    return db.list_agent_runs(session, kind="evaluation")


@app.get("/api/evaluations/{run_id}", operation_id="get_evaluation")
def get_evaluation(
    run_id: str, _handler: CurrentHandler, session: DbSession
) -> AgentRunDetail:
    """Return one evaluation run with scored per-claim comparisons."""
    return db.get_agent_run_detail(session, run_id)


@app.post("/api/claims/stop-all", operation_id="stop_all_claims")
def stop_all_claims(_handler: CurrentHandler, session: DbSession) -> StopAllResponse:
    """Stop all running claim agents and return in-progress claims to waiting."""
    agent_reply = agent_client.notify_stop_all()
    agent_stopped = (
        [str(cid) for cid in agent_reply.get("stopped_claim_ids", [])]
        if agent_reply is not None
        else []
    )
    db_stopped = db.stop_in_progress_claims(session)
    db.stop_running_agent_runs(session)
    merged = list(dict.fromkeys([*agent_stopped, *db_stopped]))
    return StopAllResponse(
        status="stopped",
        stopped_claim_ids=merged,
        agent_notified=agent_reply is not None,
    )


@app.post("/api/claims/{claim_id}/reset", operation_id="reset_single_claim")
def reset_single_claim(
    claim_id: str, _handler: CurrentHandler, session: DbSession
) -> ClaimResetResponse:
    """Reset one claim's state, steps, notes, inbox items, payment, and checkpoints."""
    detail = db.reset_single_claim(session, claim_id)
    notified = agent_client.notify_reset_claim(claim_id)
    return ClaimResetResponse(claim=detail, agent_notified=notified)


@app.post("/api/claims/reset-selected", operation_id="reset_selected_claims")
def reset_selected_claims(
    payload: ResetSelectedClaimsRequest,
    _handler: CurrentHandler,
    session: DbSession,
) -> BulkResetResponse:
    """Reset a selected group of claims including steps, notes, and payments."""
    claims, reset_ids = db.reset_selected_claims(session, payload.claim_ids)
    notified = agent_client.notify_reset_all(reset_ids)
    return BulkResetResponse(claims=claims, agent_notified=notified)


@app.post("/api/claims/reset", operation_id="reset_claims")
def reset_claims(_handler: CurrentHandler, session: DbSession) -> BulkResetResponse:
    """Reset all claims, steps, notes, inbox items, payments, and checkpoints."""
    claims = db.reset_claims(session)
    notified = agent_client.notify_reset_all([c.claim_id for c in claims])
    return BulkResetResponse(claims=claims, agent_notified=notified)


@app.get("/api/improvement/rounds", operation_id="list_improvement_rounds")
def list_improvement_rounds(
    _handler: CurrentHandler, session: DbSession
) -> list[ImprovementRoundDetail]:
    """Return all self-improvement rounds newest first with proposal diffs."""
    return improvement.list_rounds(session)


@app.get("/api/improvement/rounds/{round_id}", operation_id="get_improvement_round")
def get_improvement_round(
    round_id: str, _handler: CurrentHandler, session: DbSession
) -> ImprovementRoundDetail:
    """Return full details and proposal diffs for one improvement round."""
    return improvement.get_round_detail(session, round_id)


@app.get(
    "/api/improvement/auto-sessions/active",
    operation_id="get_active_auto_session",
)
def get_active_auto_session(
    _handler: CurrentHandler, session: DbSession
) -> AutoImprovementSessionDetail | None:
    """Return the currently running Auto Mode session, if any."""
    return improvement.get_active_auto_session(session)


@app.post("/api/improvement/rounds/start", operation_id="start_improvement_round")
def start_improvement_round(
    handler: SeniorHandler,
) -> StartRunAcceptedResponse:
    """Start one interactive self-improvement round via the Agent Service."""
    status_code, body = agent_client.start_improvement_round(
        handler.handler_id, handler.name
    )
    if status_code >= _HTTP_ERROR_MIN:
        raise HTTPException(
            status_code=status_code,
            detail=str(body.get("detail") or "Unable to start improvement round."),
        )
    return StartRunAcceptedResponse(
        status=str(body.get("status", "accepted")),
        run_id=str(body.get("round_id", body.get("run_id", ""))),
        kind="improvement",
        concurrency=int(body.get("concurrency", 1)),
        message=str(body.get("message", "Improvement round started.")),
    )


@app.post("/api/improvement/auto/start", operation_id="start_auto_improvement")
def start_auto_improvement(
    payload: StartAutoImprovementRequest, handler: SeniorHandler
) -> StartRunAcceptedResponse:
    """Start a multi-round Auto Mode improvement session via the Agent Service."""
    status_code, body = agent_client.start_auto_improvement(
        payload.target_rounds,
        payload.allow_auto_recipe,
        handler.handler_id,
        handler.name,
    )
    if status_code >= _HTTP_ERROR_MIN:
        raise HTTPException(
            status_code=status_code,
            detail=str(body.get("detail") or "Unable to start Auto Mode session."),
        )
    return StartRunAcceptedResponse(
        status=str(body.get("status", "accepted")),
        run_id=str(body.get("session_id", body.get("run_id", ""))),
        kind="auto_improvement",
        concurrency=int(body.get("concurrency", 1)),
        message=str(body.get("message", "Auto improvement session started.")),
    )


@app.post(
    "/api/improvement/rounds/{round_id}/approve",
    operation_id="approve_improvement_proposal",
)
def approve_improvement_proposal(
    round_id: str, handler: SeniorHandler
) -> StartRunAcceptedResponse:
    """Proxy proposal approval to the Agent Service (records nothing if busy)."""
    status_code, body = agent_client.approve_improvement_proposal(
        round_id, handler.handler_id, handler.name
    )
    if status_code >= _HTTP_ERROR_MIN:
        raise HTTPException(
            status_code=status_code,
            detail=str(body.get("detail") or "Unable to approve proposal."),
        )
    return StartRunAcceptedResponse(
        status=str(body.get("status", "accepted")),
        run_id=round_id,
        kind="improvement",
        concurrency=1,
        message=str(body.get("message", "Proposal approved; resuming round.")),
    )


@app.post(
    "/api/improvement/rounds/{round_id}/reject",
    operation_id="reject_improvement_proposal",
)
def reject_improvement_proposal(
    round_id: str, payload: RejectProposalRequest, handler: SeniorHandler
) -> StartRunAcceptedResponse:
    """Proxy proposal rejection to Agent Service (records nothing if busy)."""
    status_code, body = agent_client.reject_improvement_proposal(
        round_id, payload.reason, handler.handler_id, handler.name
    )
    if status_code >= _HTTP_ERROR_MIN:
        raise HTTPException(
            status_code=status_code,
            detail=str(body.get("detail") or "Unable to reject proposal."),
        )
    return StartRunAcceptedResponse(
        status=str(body.get("status", "accepted")),
        run_id=round_id,
        kind="improvement",
        concurrency=1,
        message=str(body.get("message", "Proposal rejected; resuming round.")),
    )


@app.post(
    "/api/improvement/rounds/{round_id}/stop",
    operation_id="stop_improvement_round",
)
def stop_improvement_round(
    round_id: str, handler: SeniorHandler, session: DbSession
) -> ImprovementRoundDetail:
    """Stop an active improvement round (and any parent Auto Mode session)."""
    stopped = improvement.stop_round(
        session,
        round_id,
        f"Stopped by {handler.name}.",
        db._WRITE_LOCK,
    )
    agent_client.stop_improvement_round(round_id, handler.handler_id, handler.name)
    return stopped


@app.post(
    "/api/improver/auto-sessions",
    operation_id="create_improver_auto_session",
)
def create_improver_auto_session(
    payload: CreateAutoSessionInternalRequest,
    _agent: RequireAgentKey,
    session: DbSession,
) -> AutoImprovementSessionDetail:
    """Register a new Auto Mode session (internal Agent Service route)."""
    return improvement.create_auto_session(session, payload, db._WRITE_LOCK)


@app.post(
    "/api/improver/auto-sessions/{session_id}/state",
    operation_id="update_improver_auto_session",
)
def update_improver_auto_session(
    session_id: str,
    payload: UpdateAutoSessionInternalRequest,
    _agent: RequireAgentKey,
    session: DbSession,
) -> AutoImprovementSessionDetail:
    """Update an Auto Mode session's status and round count (internal route)."""
    return improvement.update_auto_session(session, session_id, payload, db._WRITE_LOCK)


@app.post("/api/improver/rounds", operation_id="create_improver_round")
def create_improver_round(
    payload: CreateRoundInternalRequest,
    _agent: RequireAgentKey,
    session: DbSession,
) -> ImprovementRoundDetail:
    """Register a new improvement round with frozen settings snapshot (internal)."""
    return improvement.create_round(session, payload, db._WRITE_LOCK)


@app.post(
    "/api/improver/rounds/stop-stale",
    operation_id="stop_stale_improver_rounds",
)
def stop_stale_improver_rounds(
    _agent: RequireAgentKey, session: DbSession
) -> StopStaleRoundsResponse:
    """Mark stale running rounds and auto sessions stopped on service startup."""
    return improvement.stop_stale_running_rounds(session, db._WRITE_LOCK)


@app.get(
    "/api/improver/rounds/{round_id}",
    operation_id="get_improver_round_internal",
)
def get_improver_round_internal(
    round_id: str, _agent: RequireAgentKey, session: DbSession
) -> ImprovementRoundDetail:
    """Fetch one improvement round record (internal Agent Service route)."""
    return improvement.get_round_detail(session, round_id)


@app.get(
    "/api/improver/rounds/{round_id}/context",
    operation_id="get_improver_context",
)
def get_improver_context(
    round_id: str, _agent: RequireAgentKey, session: DbSession
) -> OptimizerContextResponse:
    """Return the rich Optimizer diagnostic context (zero held-out claim details)."""
    return improvement.build_optimizer_context(session, round_id)


@app.post(
    "/api/improver/rounds/{round_id}/state",
    operation_id="update_improver_round_state",
)
def update_improver_round_state(
    round_id: str,
    payload: UpdateRoundStateRequest,
    _agent: RequireAgentKey,
    session: DbSession,
) -> ImprovementRoundDetail:
    """Update round stage, cost, or pending proposal; returns 409 if stopped."""
    return improvement.update_round_state(session, round_id, payload, db._WRITE_LOCK)


@app.post(
    "/api/improver/rounds/{round_id}/proposals/{proposal_id}/decide",
    operation_id="record_proposal_decision",
)
def record_proposal_decision(
    round_id: str,
    proposal_id: int,
    payload: DecideProposalRequest,
    _agent: RequireAgentKey,
    session: DbSession,
) -> ImprovementRoundDetail:
    """Record proposal approval/rejection right before resuming the improver."""
    return improvement.decide_proposal(
        session, round_id, proposal_id, payload, db._WRITE_LOCK
    )


@app.post(
    "/api/improver/rounds/{round_id}/evaluate-check",
    operation_id="check_improver_eval_budget",
)
def check_improver_eval_budget(
    round_id: str,
    payload: EvalBudgetCheckRequest,
    _agent: RequireAgentKey,
    session: DbSession,
) -> EvalBudgetCheckResponse:
    """Verify round is active and has enough remaining budget for an evaluation."""
    return improvement.check_round_budget(session, round_id, payload)


@app.post(
    "/api/improver/rounds/{round_id}/verdict",
    operation_id="apply_improver_verdict",
)
def apply_improver_verdict(
    round_id: str, _agent: RequireAgentKey, session: DbSession
) -> VerdictResponse:
    """Apply deterministic keep-or-roll-back verdict from held-out round evals."""
    return improvement.apply_round_verdict(session, round_id, db._WRITE_LOCK)


@app.post(
    "/api/improver/rounds/{round_id}/stop",
    operation_id="stop_improver_round_internal",
)
def stop_improver_round_internal(
    round_id: str,
    payload: RejectProposalRequest,
    _agent: RequireAgentKey,
    session: DbSession,
) -> ImprovementRoundDetail:
    """Stop an improvement round internally (e.g. mid-eval spending limit cutoff)."""
    return improvement.stop_round(session, round_id, payload.reason, db._WRITE_LOCK)
