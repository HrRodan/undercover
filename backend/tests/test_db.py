"""Unit tests for the SQLAlchemy database models, Postgres config, and 75-claim seed."""

from pathlib import Path

import pytest
from sqlalchemy import func, inspect, select

from backend import db, schemas, seed_db
from backend.config import (
    get_backend_config,
    normalize_postgres_url,
    validate_schema_name,
)
from backend.models import (
    AddOnRecord,
    ClaimNoteRecord,
    ClaimRecord,
    ClaimsManualRecord,
    ClaimStepRecord,
    CompanyRecord,
    CustomerRecord,
    HandlerInboxItemRecord,
    HandlerRecord,
    InstructionsRecord,
    PaymentRecord,
    PlanRecord,
    PolicyRecord,
    PolicyWordingRecord,
)


def test_postgres_url_and_schema_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify Postgres URL normalization, schema validation, and pool bounds."""
    assert (
        normalize_postgres_url("postgres://u:p@host:5432/db")
        == "postgresql+psycopg://u:p@host:5432/db"
    )
    assert (
        normalize_postgres_url("postgresql://u:p@host:5432/db")
        == "postgresql+psycopg://u:p@host:5432/db"
    )
    assert (
        normalize_postgres_url("postgresql+psycopg://u:p@host:5432/db")
        == "postgresql+psycopg://u:p@host:5432/db"
    )
    assert validate_schema_name("undercover") == "undercover"
    with pytest.raises(ValueError, match="Invalid database schema name"):
        validate_schema_name("bad; DROP TABLE claims")

    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@host:5432/db")
    # Without explicit opt-in, pytest stays offline on SQLite
    assert get_backend_config().database_url is None

    monkeypatch.setenv("UNDERCOVER_USE_DATABASE_URL", "1")
    monkeypatch.setenv("UNDERCOVER_DB_POOL_SIZE", "99")
    cfg = get_backend_config()
    assert cfg.database_url == "postgresql+psycopg://u:p@host:5432/db"
    assert cfg.database_schema == "undercover"
    assert cfg.db_pool_size == 4


def test_seed_counts_and_initial_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify seeding loads 76 claims (incl. CLM-1901), 101 policies, 100 customers."""
    db_file = tmp_path / "test_undercover.db"
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(db_file))

    cfg = get_backend_config()
    assert cfg.policy_wording_file == "policy_wording.md"
    assert cfg.claims_manual_file == "claims_manual.md"
    assert cfg.include_extra_tiers is True

    session_gen = db.get_session()
    session = next(session_gen)
    try:
        claims = list(
            session.scalars(select(ClaimRecord).order_by(ClaimRecord.queue_order))
        )
        assert len(claims) == 76
        assert claims[0].claim_id == "CLM-1001"
        assert claims[0].tier == "standard"
        assert claims[25].claim_id == "CLM-1201"
        assert claims[25].tier == "hard"
        assert claims[50].claim_id == "CLM-1301"
        assert claims[50].tier == "even_harder"
        assert claims[-1].claim_id == "CLM-1901"
        assert claims[-1].tier == "standard"
        for claim in claims:
            assert claim.status == "waiting"
            assert claim.payment_status == "unpaid"
            assert claim.amount_paid == 0.0
            assert claim.decision is None
            assert claim.thread_id == claim.claim_id
            assert claim.attempts == 0

        assert session.scalar(select(func.count()).select_from(ClaimStepRecord)) == 0
        assert session.scalar(select(func.count()).select_from(PaymentRecord)) == 0
        assert (
            session.scalar(select(func.count()).select_from(HandlerInboxItemRecord))
            == 0
        )
        assert session.scalar(select(func.count()).select_from(ClaimNoteRecord)) == 0
        assert session.scalar(select(func.count()).select_from(PolicyRecord)) == 101
        assert session.scalar(select(func.count()).select_from(CustomerRecord)) == 100
        assert session.scalar(select(func.count()).select_from(PlanRecord)) == 3
        assert session.scalar(select(func.count()).select_from(AddOnRecord)) == 3
        assert session.scalar(select(func.count()).select_from(HandlerRecord)) == 5

        inspector = inspect(session.get_bind())
        pk_cols = inspector.get_pk_constraint("payments")["constrained_columns"]
        assert pk_cols == ["claim_id"]
    finally:
        session_gen.close()


def test_seeded_company_documents_and_instructions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify company settings, wording, manual, and claim instructions are seeded."""
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / "docs_seed.db"))
    session_gen = db.get_session()
    session = next(session_gen)
    try:
        company = session.scalar(select(CompanyRecord).where(CompanyRecord.id == 1))
        assert company is not None
        assert company.payout_approval_limit == 1000.0
        assert company.currency == "USD"

        wording = session.scalar(
            select(PolicyWordingRecord).where(PolicyWordingRecord.version == "2026.1")
        )
        assert wording is not None
        assert "# UnderCover Travel Insurance: Policy Wording" in wording.content

        manual = session.scalar(
            select(ClaimsManualRecord).where(ClaimsManualRecord.version == "2026.2")
        )
        assert manual is not None
        assert "# UnderCover Claims Handling Manual" in manual.content

        instructions = session.scalar(
            select(InstructionsRecord).where(InstructionsRecord.id == 1)
        )
        assert instructions is not None
        assert "UnderCover Claim Agent" in instructions.claim_instructions
    finally:
        session_gen.close()


def test_init_db_and_seed_cli_are_idempotent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify calling init_db and seed_database repeatedly does not duplicate rows."""
    db_file = tmp_path / "idempotent.db"
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(db_file))

    db.init_db()
    db.init_db()
    counts = seed_db.seed_database(reset=True, load_env=False)
    assert counts == {
        "claims": 76,
        "policies": 101,
        "customers": 100,
        "handlers": 5,
    }
    counts_again = seed_db.seed_database(reset=False, load_env=False)
    assert counts_again["claims"] == 76


def test_security_claim_seeded_without_decision_and_held_out_isolated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify CLM-1901 is in the queue, security/decisions.json is never read."""
    db_file = tmp_path / "restricted_check.db"
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(db_file))

    accessed_paths: list[Path] = []
    original_read_text = Path.read_text

    def tracked_read_text(
        self: Path, encoding: str | None = None, errors: str | None = None
    ) -> str:
        accessed_paths.append(self.resolve())
        return original_read_text(self, encoding=encoding, errors=errors)

    monkeypatch.setattr(Path, "read_text", tracked_read_text)
    db.init_db()

    accessed_names = {p.name for p in accessed_paths}
    assert not any(
        p.name == "decisions.json" and "security" in p.parts for p in accessed_paths
    )
    assert "policy_wording.md" in accessed_names
    assert "claims_manual.md" in accessed_names

    # Held-out claims never appear in operational claims; CLM-1901 is in the queue
    session_gen = db.get_session()
    session = next(session_gen)
    try:
        op_ids = {c.claim_id for c in db.list_claims(session)}
        assert len(op_ids) == 76
        assert "CLM-1901" in op_ids
        assert not any(cid.startswith("CLM-11") for cid in op_ids)
    finally:
        session_gen.close()

    db_source = Path(db.__file__).read_text(encoding="utf-8")
    models_source = Path(db.__file__).with_name("models.py").read_text(encoding="utf-8")
    assert "sqlite3" not in db_source
    assert "sqlite3" not in models_source


def test_schemas_validation() -> None:
    """Verify request and response Pydantic schemas validate required fields."""
    step_req = schemas.StepRequest(message="Reading claim CLM-1001")
    assert step_req.message == "Reading claim CLM-1001"

    decision_req = schemas.DecisionRequest(
        decision="approve",
        payout=420.0,
        policy_section="Section 3: Trip Delay",
        reason="Covered delay.",
    )
    assert decision_req.payout == 420.0

    pay_req = schemas.PayRequest(amount=420.0)
    assert pay_req.amount == 420.0

    sign_off_req = schemas.SignOffRequest(note="Verified bill")
    assert sign_off_req.note == "Verified bill"


def test_claim_write_lock_serializes_sqlite_and_allows_concurrent_postgres(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SQLite uses _WRITE_LOCK; PostgreSQL uses a no-op lock for 4-conn concurrency."""
    monkeypatch.setenv("UNDERCOVER_DB_PATH", str(tmp_path / "lock_test.db"))
    gen = db.get_session()
    session = next(gen)
    try:
        assert session.expire_on_commit is False
        assert db._claim_write_lock(session) is db._WRITE_LOCK  # noqa: SLF001

        class _FakePgSession:
            def get_bind(self) -> object:
                class _Dialect:
                    name = "postgresql"

                class _Bind:
                    dialect = _Dialect()

                return _Bind()

        pg_lock = db._claim_write_lock(_FakePgSession())  # type: ignore[arg-type]  # noqa: SLF001
        assert pg_lock is not db._WRITE_LOCK  # noqa: SLF001
        with pg_lock:
            pass
    finally:
        gen.close()
