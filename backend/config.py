"""Centralized configuration for the UnderCover backend and seed data files."""

import os
import re
from dataclasses import dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = ROOT_DIR / "data"
DEFAULT_DASHBOARD_DIST_DIR = ROOT_DIR / "dashboard" / "dist"
DEFAULT_DB_PATH = ROOT_DIR / "undercover.db"
DEFAULT_DB_SCHEMA = "undercover"
DEFAULT_AGENT_SERVICE_URL = "http://127.0.0.1:8002"
DEFAULT_MAX_CONCURRENCY = 25
DEFAULT_DB_POOL_SIZE = 4
DEFAULT_MODEL = "openai/gpt-6-luna"
DEFAULT_CLAIM_REASONING_EFFORT = "low"

DEFAULT_POLICY_WORDING_FILE = "policy_wording.md"
DEFAULT_CLAIMS_MANUAL_FILE = "claims_manual.md"
DEFAULT_CLAIMS_FILE = "claims.json"
DEFAULT_POLICIES_FILE = "policies.json"
DEFAULT_CUSTOMERS_FILE = "customers.json"
DEFAULT_PLANS_FILE = "plans.json"
DEFAULT_HANDLERS_FILE = "handlers.json"
DEFAULT_COMPANY_FILE = "company.json"
DEFAULT_ALLOWED_MODELS_FILE = "allowed_models.json"
DEFAULT_IMPROVEMENT_SETTINGS_FILE = "improvement_settings.json"
DEFAULT_INITIAL_INSTRUCTIONS_FILE = "initial_instructions.md"
DEFAULT_INITIAL_RECIPE_FILE = "initial_recipe.md"
DEFAULT_JUDGE_MODEL = "liquid/d1.3-ultra"
DEFAULT_OPENROUTER_DECISIONS_URL = "https://openrouter.ai"

_SCHEMA_NAME_RE = re.compile(r"^[a-z_][a-z0-9_]*$")


def normalize_postgres_url(raw_url: str) -> str:
    """Normalize a Postgres connection string to SQLAlchemy's psycopg driver."""
    cleaned = raw_url.strip()
    if cleaned.startswith("postgresql+psycopg://"):
        return cleaned
    if cleaned.startswith("postgresql://"):
        return "postgresql+psycopg://" + cleaned.removeprefix("postgresql://")
    if cleaned.startswith("postgres://"):
        return "postgresql+psycopg://" + cleaned.removeprefix("postgres://")
    return cleaned


def validate_schema_name(name: str) -> str:
    """Validate that a Postgres schema identifier contains safe characters only."""
    cleaned = name.strip().lower()
    if not _SCHEMA_NAME_RE.match(cleaned):
        raise ValueError(f"Invalid database schema name: {name!r}")
    return cleaned


@dataclass(frozen=True)
class BackendConfig:
    """Resolved backend file paths, database settings, and runtime configuration."""

    data_dir: Path
    db_path: Path
    database_url: str | None
    database_schema: str
    db_pool_size: int
    agent_service_url: str
    max_concurrency: int
    include_extra_tiers: bool
    policy_wording_file: str
    claims_manual_file: str
    claims_file: str
    policies_file: str
    customers_file: str
    plans_file: str
    handlers_file: str
    company_file: str
    allowed_models_file: str
    improvement_settings_file: str
    initial_instructions_file: str
    initial_recipe_file: str
    supabase_url: str
    openrouter_decisions_url: str
    judge_model: str
    model_name_override: str | None
    api_key: str
    is_lambda: bool
    dashboard_dist_dir: Path
    default_model: str
    claim_model_name: str
    claim_reasoning_effort: str | None


def _resolve_database_url() -> str | None:
    """Return DATABASE_URL unless running under pytest without explicit opt-in."""
    if os.getenv("PYTEST_CURRENT_TEST") and not os.getenv(
        "UNDERCOVER_USE_DATABASE_URL"
    ):
        return None
    raw = os.getenv("DATABASE_URL", "").strip()
    return normalize_postgres_url(raw) if raw else None


def _resolve_include_extra_tiers() -> bool:
    """Load all 75 operational claims unless claims file is explicitly overridden."""
    explicit = os.getenv("UNDERCOVER_INCLUDE_EXTRA_TIERS")
    if explicit is not None:
        return explicit.strip().lower() in ("1", "true", "yes", "on")
    return os.getenv("UNDERCOVER_CLAIMS_FILE") is None


def _resolve_claim_reasoning(
    explicit_model_override: str | None,
) -> str | None:
    """Resolve the default Claim Agent reasoning effort without importing agent/."""
    raw = os.getenv("CLAIM_REASONING_EFFORT")
    if raw is not None:
        cleaned = raw.strip().lower()
        return None if cleaned in ("", "default") else cleaned
    if explicit_model_override:
        return None
    return DEFAULT_CLAIM_REASONING_EFFORT


def get_backend_config() -> BackendConfig:
    """Load backend configuration from environment variables with defaults."""
    data_dir = Path(os.getenv("UNDERCOVER_DATA_DIR", str(DEFAULT_DATA_DIR)))
    db_path = Path(os.getenv("UNDERCOVER_DB_PATH", str(DEFAULT_DB_PATH)))
    schema = validate_schema_name(os.getenv("UNDERCOVER_DB_SCHEMA", DEFAULT_DB_SCHEMA))
    model_override = os.getenv("MODEL_NAME", "").strip() or None
    claim_override = os.getenv("CLAIM_MODEL_NAME", "").strip() or None
    base_model = model_override or DEFAULT_MODEL
    return BackendConfig(
        data_dir=data_dir,
        db_path=db_path,
        database_url=_resolve_database_url(),
        database_schema=schema,
        db_pool_size=max(
            1,
            min(
                DEFAULT_DB_POOL_SIZE,
                int(os.getenv("UNDERCOVER_DB_POOL_SIZE", str(DEFAULT_DB_POOL_SIZE))),
            ),
        ),
        agent_service_url=os.getenv(
            "UNDERCOVER_AGENT", DEFAULT_AGENT_SERVICE_URL
        ).rstrip("/"),
        max_concurrency=max(
            1,
            int(os.getenv("UNDERCOVER_MAX_CONCURRENCY", str(DEFAULT_MAX_CONCURRENCY))),
        ),
        include_extra_tiers=_resolve_include_extra_tiers(),
        policy_wording_file=os.getenv(
            "UNDERCOVER_POLICY_WORDING_FILE", DEFAULT_POLICY_WORDING_FILE
        ),
        claims_manual_file=os.getenv(
            "UNDERCOVER_CLAIMS_MANUAL_FILE", DEFAULT_CLAIMS_MANUAL_FILE
        ),
        claims_file=os.getenv("UNDERCOVER_CLAIMS_FILE", DEFAULT_CLAIMS_FILE),
        policies_file=os.getenv("UNDERCOVER_POLICIES_FILE", DEFAULT_POLICIES_FILE),
        customers_file=os.getenv("UNDERCOVER_CUSTOMERS_FILE", DEFAULT_CUSTOMERS_FILE),
        plans_file=os.getenv("UNDERCOVER_PLANS_FILE", DEFAULT_PLANS_FILE),
        handlers_file=os.getenv("UNDERCOVER_HANDLERS_FILE", DEFAULT_HANDLERS_FILE),
        company_file=os.getenv("UNDERCOVER_COMPANY_FILE", DEFAULT_COMPANY_FILE),
        allowed_models_file=os.getenv(
            "UNDERCOVER_ALLOWED_MODELS_FILE", DEFAULT_ALLOWED_MODELS_FILE
        ),
        improvement_settings_file=os.getenv(
            "UNDERCOVER_IMPROVEMENT_SETTINGS_FILE", DEFAULT_IMPROVEMENT_SETTINGS_FILE
        ),
        initial_instructions_file=os.getenv(
            "UNDERCOVER_INITIAL_INSTRUCTIONS_FILE", DEFAULT_INITIAL_INSTRUCTIONS_FILE
        ),
        initial_recipe_file=os.getenv(
            "UNDERCOVER_INITIAL_RECIPE_FILE", DEFAULT_INITIAL_RECIPE_FILE
        ),
        supabase_url=os.getenv("VITE_SUPABASE_URL", "").strip().rstrip("/"),
        openrouter_decisions_url=os.getenv(
            "OPENROUTER_DECISIONS_URL", DEFAULT_OPENROUTER_DECISIONS_URL
        )
        .strip()
        .rstrip("/"),
        judge_model=os.getenv("JUDGE_MODEL", DEFAULT_JUDGE_MODEL).strip()
        or DEFAULT_JUDGE_MODEL,
        model_name_override=model_override,
        api_key=os.getenv("UNDERCOVER_API_KEY", "").strip(),
        is_lambda=bool(os.getenv("AWS_LAMBDA_FUNCTION_NAME", "").strip()),
        dashboard_dist_dir=Path(
            os.getenv("UNDERCOVER_DASHBOARD_DIST", str(DEFAULT_DASHBOARD_DIST_DIR))
        ),
        default_model=base_model,
        claim_model_name=claim_override or base_model,
        claim_reasoning_effort=_resolve_claim_reasoning(
            claim_override or model_override
        ),
    )
