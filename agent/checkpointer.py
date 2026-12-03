"""Thread-safe LangGraph checkpointer lifecycle for Postgres (Supabase) and tests."""

import atexit
import re
import threading
from typing import Any

import psycopg
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import sql
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool

from agent.config import get_agent_config

_SCHEMA_RE = re.compile(r"^[a-z_][a-z0-9_]*$")
_LOCK = threading.Lock()
_STATE: dict[str, Any] = {
    "key": None,
    "pool": None,
    "checkpointer": None,
}


def _safe_schema(name: str) -> str:
    """Validate that the Postgres schema name contains safe identifier characters."""
    cleaned = name.strip().lower()
    if not _SCHEMA_RE.match(cleaned):
        raise ValueError(f"Invalid checkpointer schema name: {name!r}")
    return cleaned


def _create_postgres_checkpointer(
    database_url: str,
    schema: str,
    pool_size: int,
) -> tuple[ConnectionPool[psycopg.Connection[DictRow]], PostgresSaver]:
    """Create a bounded synchronous Postgres ConnectionPool and PostgresSaver."""
    safe_schema = _safe_schema(schema)
    with psycopg.Connection[DictRow].connect(
        database_url,
        autocommit=True,
        prepare_threshold=0,
        row_factory=dict_row,
        options=f"-c search_path={safe_schema}",
    ) as bootstrap_conn:
        bootstrap_conn.execute(
            sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(
                sql.Identifier(safe_schema)
            )
        )

    pool: ConnectionPool[psycopg.Connection[DictRow]] = ConnectionPool(
        conninfo=database_url,
        connection_class=psycopg.Connection[DictRow],
        min_size=1,
        max_size=pool_size,
        timeout=30.0,
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,
            "row_factory": dict_row,
            "options": f"-c search_path={safe_schema}",
        },
        open=True,
    )
    saver = PostgresSaver(pool)
    saver.setup()
    return pool, saver


def get_checkpointer() -> BaseCheckpointSaver[Any]:
    """Return the process-wide LangGraph checkpointer (PostgresSaver or InMemory)."""
    cfg = get_agent_config()
    target_key = (
        f"pg:{cfg.database_url}:{cfg.database_schema}:{cfg.checkpointer_pool_size}"
        if cfg.database_url
        else "memory"
    )
    with _LOCK:
        if _STATE["checkpointer"] is not None and _STATE["key"] == target_key:
            saver: BaseCheckpointSaver[Any] = _STATE["checkpointer"]
            return saver

        old_pool = _STATE["pool"]
        if old_pool is not None:
            old_pool.close()
        _STATE["pool"] = None

        if cfg.database_url:
            pool, pg_saver = _create_postgres_checkpointer(
                cfg.database_url,
                cfg.database_schema,
                cfg.checkpointer_pool_size,
            )
            _STATE["pool"] = pool
            _STATE["checkpointer"] = pg_saver
        else:
            _STATE["checkpointer"] = InMemorySaver()
        _STATE["key"] = target_key
        result: BaseCheckpointSaver[Any] = _STATE["checkpointer"]
        return result


def delete_thread(
    thread_id: str,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
) -> None:
    """Delete all saved checkpoints for the given LangGraph thread ID."""
    saver = checkpointer or get_checkpointer()
    saver.delete_thread(thread_id)


def close_checkpointer() -> None:
    """Close any open Postgres connection pool and reset cached checkpointer state."""
    with _LOCK:
        pool = _STATE["pool"]
        _STATE["pool"] = None
        _STATE["checkpointer"] = None
        _STATE["key"] = None
    if pool is not None:
        pool.close()


atexit.register(close_checkpointer)
