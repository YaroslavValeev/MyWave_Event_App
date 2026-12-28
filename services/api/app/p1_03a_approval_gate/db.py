"""Isolated in-memory SQLite engine for P1-03a only.

``create_p1_03a_engine`` accepts **ONLY** in-memory SQLite
(``sqlite://`` / ``sqlite:///:memory:``). Arbitrary / real DB URLs are
rejected **before** connect.

Append-only for immutable execution / decision / audit rows is enforced at
the **SQLite DB level** via BEFORE UPDATE / BEFORE DELETE triggers.
``PRAGMA recursive_triggers=ON`` makes INSERT OR REPLACE hit BEFORE DELETE.
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.p1_03a_approval_gate.base import P103AApprovalGateBase
from app.p1_03a_approval_gate.errors import UnsafeDatabaseUrlError

# Import models so metadata is populated before create_all.
from app.p1_03a_approval_gate import models as _models  # noqa: F401

_MEMORY_URLS = frozenset({"sqlite://", "sqlite:///:memory:"})

_IMMUTABLE_TABLES = (
    "p1_03a_decisions",
    "p1_03a_synthetic_artifacts",
    "p1_03a_audit_events",
)


def _forbid_update_sql(table: str) -> str:
    trigger = f"p1_03a_forbid_update_{table}"
    return f"""
    CREATE TRIGGER IF NOT EXISTS {trigger}
    BEFORE UPDATE ON {table}
    FOR EACH ROW
    BEGIN
      SELECT RAISE(
        ABORT,
        'immutability_violation: {table} rows cannot be updated'
      );
    END;
    """


def _forbid_delete_sql(table: str) -> str:
    trigger = f"p1_03a_forbid_delete_{table}"
    return f"""
    CREATE TRIGGER IF NOT EXISTS {trigger}
    BEFORE DELETE ON {table}
    FOR EACH ROW
    BEGIN
      SELECT RAISE(
        ABORT,
        'immutability_violation: {table} rows cannot be deleted'
      );
    END;
    """


def validate_p1_03a_database_url(url: str) -> str:
    """Allow only exact in-memory SQLite URLs. Reject everything else before connect."""
    if not isinstance(url, str) or not url.strip():
        raise UnsafeDatabaseUrlError("database URL is required")

    normalized = url.strip()
    if normalized in _MEMORY_URLS:
        return normalized

    raise UnsafeDatabaseUrlError(
        "only in-memory SQLite is allowed for P1-03a "
        f"(got {normalized!r})"
    )


def create_p1_03a_engine(url: str = "sqlite:///:memory:") -> Engine:
    """Create an in-memory engine. Never accepts file/real URLs."""
    safe_url = validate_p1_03a_database_url(url)

    engine = create_engine(
        safe_url,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_connection, _connection_record):  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA recursive_triggers=ON")
        cursor.close()

    return engine


def install_append_only_triggers(engine: Engine) -> None:
    """Install SQLite BEFORE UPDATE/DELETE triggers on immutable rows."""
    with engine.begin() as conn:
        conn.execute(text("PRAGMA recursive_triggers=ON"))
        for table in _IMMUTABLE_TABLES:
            conn.execute(text(_forbid_update_sql(table)))
            conn.execute(text(_forbid_delete_sql(table)))


def init_p1_03a_db(engine: Engine) -> None:
    P103AApprovalGateBase.metadata.create_all(bind=engine)
    install_append_only_triggers(engine)


def init_p1_03a_integration_db(engine: Engine) -> None:
    """Create P1-03a + P1-03 tables on the same memory engine (integration tests)."""
    from app.p1_03_legal_profile.base import P103LegalProfileBase
    from app.p1_03_legal_profile.db import install_append_only_triggers as install_p103
    from app.p1_03_legal_profile import models as _p103_models  # noqa: F401

    P103LegalProfileBase.metadata.create_all(bind=engine)
    install_p103(engine)
    init_p1_03a_db(engine)


def drop_p1_03a_db(engine: Engine) -> None:
    P103AApprovalGateBase.metadata.drop_all(bind=engine)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


@contextmanager
def p1_03a_session(engine: Engine) -> Generator[Session, None, None]:
    factory = make_session_factory(engine)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
