"""CLI entry point to initialize and seed Supabase Postgres or local SQLite."""

import argparse
import os
import sys

import psycopg
from dotenv import load_dotenv
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import sql
from psycopg.rows import DictRow, dict_row
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend import db
from backend.config import get_backend_config, validate_schema_name
from backend.models import (
    ClaimRecord,
    CustomerRecord,
    HandlerRecord,
    PolicyRecord,
)


def setup_postgres_checkpointer(raw_database_url: str, schema: str) -> None:
    """Ensure the LangGraph PostgresSaver tables exist in the target schema."""
    safe_schema = validate_schema_name(schema)
    with psycopg.Connection[DictRow].connect(
        raw_database_url,
        autocommit=True,
        prepare_threshold=0,
        row_factory=dict_row,
        options=f"-c search_path={safe_schema}",
    ) as conn:
        conn.execute(
            sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(
                sql.Identifier(safe_schema)
            )
        )
        PostgresSaver(conn).setup()


def seed_database(*, reset: bool = True, load_env: bool = True) -> dict[str, int]:
    """Initialize tables, seed operational records, and return table counts."""
    if load_env:
        load_dotenv(override=True)
    cfg = get_backend_config()
    engine = db.get_engine()
    if reset:
        db.reset_db(engine)
    else:
        db.init_db(engine)

    raw_url = os.getenv("DATABASE_URL", "").strip()
    if cfg.database_url and raw_url:
        setup_postgres_checkpointer(raw_url, cfg.database_schema)

    with Session(engine) as session:
        counts = {
            "claims": int(
                session.scalar(select(func.count()).select_from(ClaimRecord)) or 0
            ),
            "policies": int(
                session.scalar(select(func.count()).select_from(PolicyRecord)) or 0
            ),
            "customers": int(
                session.scalar(select(func.count()).select_from(CustomerRecord)) or 0
            ),
            "handlers": int(
                session.scalar(select(func.count()).select_from(HandlerRecord)) or 0
            ),
        }
    return counts


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI options for database seeding."""
    parser = argparse.ArgumentParser(description="Seed the UnderCover database.")
    parser.add_argument(
        "--if-empty",
        action="store_true",
        help="Only seed if tables are empty instead of dropping and reseeding.",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Drop all tables, clear checkpoints, and reseed from scratch.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run the database seeder and print summary counts."""
    args = parse_args(argv)
    do_reset = not args.if_empty or args.reset
    counts = seed_database(reset=do_reset)
    cfg = get_backend_config()
    target = (
        f"Postgres ({cfg.database_schema})"
        if cfg.database_url
        else f"SQLite ({cfg.db_path})"
    )
    print(
        f"Seeded {target}: {counts['claims']} claims, {counts['policies']} policies, "
        f"{counts['customers']} customers, {counts['handlers']} handlers."
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
