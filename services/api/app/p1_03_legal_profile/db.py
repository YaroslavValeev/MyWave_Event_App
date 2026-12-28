"""Isolated in-memory SQLite engine for P1-03 only.

``create_p1_03_engine`` accepts **ONLY** in-memory SQLite
(``sqlite://`` / ``sqlite:///:memory:``). Arbitrary / real DB URLs are
rejected **before** connect.

Append-only for committed profile versions is enforced at the **SQLite DB level**
via BEFORE UPDATE / BEFORE DELETE triggers.
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.p1_03_legal_profile.base import P103LegalProfileBase
from app.p1_03_legal_profile.errors import UnsafeDatabaseUrlError

# Import models so metadata is populated before create_all.
from app.p1_03_legal_profile import models as _models  # noqa: F401

_MEMORY_URLS = frozenset({"sqlite://", "sqlite:///:memory:"})

_APPEND_ONLY_TRIGGERS = (
    """
    CREATE TRIGGER IF NOT EXISTS p1_03_forbid_update_committed
    BEFORE UPDATE ON p1_03_legal_profile_versions
    FOR EACH ROW
    WHEN OLD.commit_state IN ('COMMITTED', 'REVOKED', 'EXPIRED')
    BEGIN
      SELECT RAISE(
        ABORT,
        'immutability_violation: committed profile versions cannot be updated'
      );
    END;
    """,
    """
    CREATE TRIGGER IF NOT EXISTS p1_03_forbid_delete_committed
    BEFORE DELETE ON p1_03_legal_profile_versions
    FOR EACH ROW
    WHEN OLD.commit_state IN ('COMMITTED', 'REVOKED', 'EXPIRED')
    BEGIN
      SELECT RAISE(
        ABORT,
        'immutability_violation: committed profile versions cannot be deleted'
      );
    END;
    """,
    """
    CREATE TRIGGER IF NOT EXISTS p1_03_forbid_insert_replace_committed
    BEFORE INSERT ON p1_03_legal_profile_versions
    FOR EACH ROW
    WHEN EXISTS (
      SELECT 1 FROM p1_03_legal_profile_versions
      WHERE commit_state IN ('COMMITTED', 'REVOKED', 'EXPIRED')
        AND (
          (profile_id = NEW.profile_id AND version = NEW.version)
          OR version_record_id = NEW.version_record_id
          OR (NEW.id IS NOT NULL AND id = NEW.id)
        )
    )
    BEGIN
      SELECT RAISE(
        ABORT,
        'immutability_violation: INSERT OR REPLACE of committed profile versions is forbidden'
      );
    END;
    """,
    """
    CREATE TRIGGER IF NOT EXISTS p1_03_forbid_update_audit
    BEFORE UPDATE ON p1_03_audit_events
    FOR EACH ROW
    BEGIN
      SELECT RAISE(
        ABORT,
        'immutability_violation: audit events cannot be updated'
      );
    END;
    """,
    """
    CREATE TRIGGER IF NOT EXISTS p1_03_forbid_delete_audit
    BEFORE DELETE ON p1_03_audit_events
    FOR EACH ROW
    BEGIN
      SELECT RAISE(
        ABORT,
        'immutability_violation: audit events cannot be deleted'
      );
    END;
    """,
    """
    CREATE TRIGGER IF NOT EXISTS p1_03_forbid_insert_replace_audit
    BEFORE INSERT ON p1_03_audit_events
    FOR EACH ROW
    WHEN NEW.id IS NOT NULL AND EXISTS (
      SELECT 1 FROM p1_03_audit_events WHERE id = NEW.id
    )
    BEGIN
      SELECT RAISE(
        ABORT,
        'immutability_violation: INSERT OR REPLACE of audit events is forbidden'
      );
    END;
    """,
)


def validate_p1_03_database_url(url: str) -> str:
    """Allow only exact in-memory SQLite URLs. Reject everything else before connect."""
    if not isinstance(url, str) or not url.strip():
        raise UnsafeDatabaseUrlError("database URL is required")

    normalized = url.strip()
    if normalized in _MEMORY_URLS:
        return normalized

    raise UnsafeDatabaseUrlError(
        "only in-memory SQLite is allowed for P1-03 "
        f"(got {normalized!r})"
    )


def create_p1_03_engine(url: str = "sqlite:///:memory:") -> Engine:
    """Create an in-memory engine. Never accepts file/real URLs."""
    safe_url = validate_p1_03_database_url(url)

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
        # REPLACE = DELETE+INSERT; recursive_triggers makes DELETE triggers fire.
        cursor.execute("PRAGMA recursive_triggers=ON")
        cursor.close()

    return engine


def install_append_only_triggers(engine: Engine) -> None:
    """Install SQLite BEFORE UPDATE/DELETE triggers on committed profile rows."""
    with engine.begin() as conn:
        for stmt in _APPEND_ONLY_TRIGGERS:
            conn.execute(text(stmt))


def init_p1_03_db(engine: Engine) -> None:
    P103LegalProfileBase.metadata.create_all(bind=engine)
    install_append_only_triggers(engine)


def drop_p1_03_db(engine: Engine) -> None:
    P103LegalProfileBase.metadata.drop_all(bind=engine)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


@contextmanager
def p1_03_session(engine: Engine) -> Generator[Session, None, None]:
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
