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
    "memory_saver": None,
}


def _safe_schema(name: str) -> str:
    """Validate that the Postgres schema name contains safe identifier characters."""
    cleaned = name.strip().lower()
    if not _SCHEMA_RE.match(cleaned):
        raise ValueError(f"Invalid checkpointer schema name: {name!r}")
    return cleaned


def _create_postgres_pool(
    database_url: str,
    schema: str,
    pool_size: int,
) -> ConnectionPool[psycopg.Connection[DictRow]]:
    """Create a bounded synchronous Postgres ConnectionPool and set up tables once."""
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
    PostgresSaver(pool).setup()
    return pool


def new_checkpointer() -> BaseCheckpointSaver[Any]:
    """Return a fresh PostgresSaver on the shared pool (or shared InMemorySaver)."""
    cfg = get_agent_config()
    target_key = (
        f"pg:{cfg.database_url}:{cfg.database_schema}:{cfg.checkpointer_pool_size}"
        if cfg.database_url
        else "memory"
    )
    with _LOCK:
        if _STATE["key"] != target_key:
            old_pool = _STATE["pool"]
            if old_pool is not None:
                old_pool.close()
            _STATE["pool"] = None
            _STATE["memory_saver"] = None

            if cfg.database_url:
                _STATE["pool"] = _create_postgres_pool(
                    cfg.database_url,
                    cfg.database_schema,
                    cfg.checkpointer_pool_size,
                )
            else:
                _STATE["memory_saver"] = InMemorySaver()
            _STATE["key"] = target_key

        pool: ConnectionPool[psycopg.Connection[DictRow]] | None = _STATE["pool"]
        if pool is not None:
            # Each claim run gets its own PostgresSaver instance so concurrent
            # workers do not serialize behind PostgresSaver.lock while still
            # sharing the bounded 4-connection pool.
            return PostgresSaver(pool)
        memory_saver = _STATE["memory_saver"]
        if not isinstance(memory_saver, BaseCheckpointSaver):
            memory_saver = InMemorySaver()
            _STATE["memory_saver"] = memory_saver
        return memory_saver


def get_checkpointer() -> BaseCheckpointSaver[Any]:
    """Return a per-run PostgresSaver on the shared pool or the offline saver."""
    return new_checkpointer()


def delete_thread(
    thread_id: str,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
) -> None:
    """Delete all saved checkpoints for the given LangGraph thread ID."""
    saver = checkpointer or new_checkpointer()
    saver.delete_thread(thread_id)


def close_checkpointer() -> None:
    """Close any open Postgres connection pool and reset cached checkpointer state."""
    with _LOCK:
        pool = _STATE["pool"]
        _STATE["pool"] = None
        _STATE["memory_saver"] = None
        _STATE["key"] = None
    if pool is not None:
        pool.close()


atexit.register(close_checkpointer)
