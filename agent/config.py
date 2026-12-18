"""Centralized configuration for the UnderCover LangGraph Claim Agent."""

import os
from dataclasses import dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_BACKEND_URL = "http://127.0.0.1:8000"
DEFAULT_AGENT_SERVICE_URL = "http://127.0.0.1:8002"
DEFAULT_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "openai/gpt-6-luna"
DEFAULT_CLAIM_REASONING_EFFORT = "low"
DEFAULT_IMPROVER_MODEL = "openai/gpt-6.1-terra"
DEFAULT_IMPROVER_REASONING_EFFORT = "medium"
DEFAULT_MODEL_TIMEOUT_SECONDS = 120
DEFAULT_MODEL_MAX_RETRIES = 3
DEFAULT_MAX_MODEL_CALLS = 30
DEFAULT_RECURSION_LIMIT = 80
DEFAULT_MAX_CONCURRENCY = 25
DEFAULT_CHECKPOINTER_POOL_SIZE = 4
DEFAULT_DATABASE_SCHEMA = "undercover"
DEFAULT_LANGFUSE_ENVIRONMENT = "development"
DEFAULT_QDRANT_LOCAL_PATH = ROOT_DIR / "qdrant_data"
DEFAULT_QDRANT_COLLECTION = "memory"
DEFAULT_KNOWLEDGE_FILE = ROOT_DIR / "data" / "knowledge.json"


@dataclass(frozen=True)
class AgentConfig:
    """Resolved model, concurrency, checkpointer, tracing, and memory settings."""

    backend_url: str
    agent_service_url: str
    openrouter_base_url: str
    default_model: str
    claim_model_name: str
    claim_reasoning_effort: str | None
    screener_model_name: str
    screener_reasoning_effort: str | None
    improver_model_name: str
    improver_reasoning_effort: str | None
    model_timeout_seconds: int
    model_max_retries: int
    max_model_calls: int
    recursion_limit: int
    max_concurrency: int
    database_url: str | None
    database_schema: str
    checkpointer_pool_size: int
    langfuse_enabled: bool
    langfuse_environment: str
    qdrant_local_path: Path
    qdrant_collection_name: str
    knowledge_file: Path
    memory_enabled: bool
    api_key: str


def _resolve_memory_enabled() -> bool:
    """Determine whether Qdrant MCP memory search is active for this process."""
    explicit = os.getenv("UNDERCOVER_MEMORY_ENABLED")
    if explicit is not None:
        return explicit.strip().lower() in ("1", "true", "yes", "on")
    return not bool(os.getenv("PYTEST_CURRENT_TEST"))


def _resolve_langfuse_enabled() -> bool:
    """Determine whether Langfuse tracing is enabled for this process."""
    explicit = os.getenv("LANGFUSE_TRACING_ENABLED")
    if explicit is not None:
        return explicit.strip().lower() in ("1", "true", "yes", "on")
    if os.getenv("PYTEST_CURRENT_TEST"):
        return False
    return bool(os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"))


def _resolve_database_url() -> str | None:
    """Return raw DATABASE_URL for psycopg unless running offline under pytest."""
    if os.getenv("PYTEST_CURRENT_TEST") and not os.getenv(
        "UNDERCOVER_USE_DATABASE_URL"
    ):
        return None
    raw = os.getenv("DATABASE_URL", "").strip()
    return raw or None


def _resolve_reasoning(
    env_var: str, default_effort: str, explicit_model_override: str | None
) -> str | None:
    """Resolve reasoning effort; 'none' disables reasoning, ''/'default' omits it."""
    raw = os.getenv(env_var)
    if raw is not None:
        cleaned = raw.strip().lower()
        return None if cleaned in ("", "default") else cleaned
    if explicit_model_override:
        return None
    return default_effort


def get_agent_config() -> AgentConfig:
    """Load agent configuration from environment variables with defaults."""
    model_override = os.getenv("MODEL_NAME")
    base_model = model_override or DEFAULT_MODEL
    claim_override = os.getenv("CLAIM_MODEL_NAME")
    claim_model = claim_override or base_model
    improver_override = os.getenv("IMPROVER_MODEL_NAME")
    improver_model = model_override or improver_override or DEFAULT_IMPROVER_MODEL

    return AgentConfig(
        backend_url=os.getenv("BACKEND_URL", DEFAULT_BACKEND_URL).rstrip("/"),
        agent_service_url=os.getenv(
            "UNDERCOVER_AGENT", DEFAULT_AGENT_SERVICE_URL
        ).rstrip("/"),
        openrouter_base_url=os.getenv(
            "OPENROUTER_BASE_URL", DEFAULT_OPENROUTER_BASE_URL
        ),
        default_model=base_model,
        claim_model_name=claim_model,
        claim_reasoning_effort=_resolve_reasoning(
            "CLAIM_REASONING_EFFORT",
            DEFAULT_CLAIM_REASONING_EFFORT,
            claim_override or model_override,
        ),
        screener_model_name=base_model,
        screener_reasoning_effort=None if model_override else "none",
        improver_model_name=improver_model,
        improver_reasoning_effort=_resolve_reasoning(
            "IMPROVER_REASONING_EFFORT",
            DEFAULT_IMPROVER_REASONING_EFFORT,
            model_override,
        ),
        model_timeout_seconds=int(
            os.getenv("MODEL_TIMEOUT_SECONDS", str(DEFAULT_MODEL_TIMEOUT_SECONDS))
        ),
        model_max_retries=int(
            os.getenv("MODEL_MAX_RETRIES", str(DEFAULT_MODEL_MAX_RETRIES))
        ),
        max_model_calls=max(
            1,
            int(os.getenv("AGENT_MAX_MODEL_CALLS", str(DEFAULT_MAX_MODEL_CALLS))),
        ),
        recursion_limit=int(
            os.getenv("AGENT_RECURSION_LIMIT", str(DEFAULT_RECURSION_LIMIT))
        ),
        max_concurrency=max(
            1,
            int(os.getenv("UNDERCOVER_MAX_CONCURRENCY", str(DEFAULT_MAX_CONCURRENCY))),
        ),
        database_url=_resolve_database_url(),
        database_schema=os.getenv(
            "UNDERCOVER_DB_SCHEMA", DEFAULT_DATABASE_SCHEMA
        ).strip(),
        checkpointer_pool_size=max(
            1,
            min(
                DEFAULT_CHECKPOINTER_POOL_SIZE,
                int(
                    os.getenv(
                        "UNDERCOVER_CHECKPOINTER_POOL_SIZE",
                        str(DEFAULT_CHECKPOINTER_POOL_SIZE),
                    )
                ),
            ),
        ),
        langfuse_enabled=_resolve_langfuse_enabled(),
        langfuse_environment=(
            os.getenv(
                "LANGFUSE_TRACING_ENVIRONMENT",
                os.getenv("UNDERCOVER_ENV", DEFAULT_LANGFUSE_ENVIRONMENT),
            )
            .strip()
            .lower()
            or DEFAULT_LANGFUSE_ENVIRONMENT
        ),
        qdrant_local_path=Path(
            os.getenv("QDRANT_LOCAL_PATH", str(DEFAULT_QDRANT_LOCAL_PATH))
        ),
        qdrant_collection_name=os.getenv(
            "QDRANT_COLLECTION_NAME", DEFAULT_QDRANT_COLLECTION
        ),
        knowledge_file=Path(
            os.getenv("UNDERCOVER_KNOWLEDGE_FILE", str(DEFAULT_KNOWLEDGE_FILE))
        ),
        memory_enabled=_resolve_memory_enabled(),
        api_key=os.getenv("UNDERCOVER_API_KEY", "").strip(),
    )
