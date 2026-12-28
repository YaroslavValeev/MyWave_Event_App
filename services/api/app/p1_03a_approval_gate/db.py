"""Isolated in-memory SQLite engine for P1-03a only.

``create_p1_03a_engine`` accepts **ONLY** in-memory SQLite
(``sqlite://`` / ``sqlite:///:memory:``), or a named shared-cache memory database
``sqlite:///file:p1-03a-<name>?mode=memory&cache=shared&uri=true`` whose sessions
use separate DBAPI connections. Arbitrary / real DB URLs are rejected **before**
connect.

Append-only for immutable execution / decision / audit rows is enforced at
the **SQLite DB level** via BEFORE UPDATE / BEFORE DELETE triggers.
``PRAGMA recursive_triggers=ON`` makes INSERT OR REPLACE hit BEFORE DELETE.
Transactions use ``BEGIN IMMEDIATE`` so concurrent writers serialize.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool, StaticPool

from app.p1_03a_approval_gate.base import P103AApprovalGateBase
from app.p1_03a_approval_gate.errors import UnsafeDatabaseUrlError

# Import models so metadata is populated before create_all.
from app.p1_03a_approval_gate import models as _models  # noqa: F401

_MEMORY_URLS = frozenset({"sqlite://", "sqlite:///:memory:"})

# Exact shape only: fixed prefix, no path separators, fixed parameters and order.
_SHARED_MEMORY_URL_RE = re.compile(
    r"sqlite:///file:(p1-03a-[a-z0-9-]{1,64})\?mode=memory&cache=shared&uri=true"
)

_IMMUTABLE_TABLES = (
    "p1_03a_decisions",
    "p1_03a_synthetic_artifacts",
    "p1_03a_audit_events",
)

_APPROVAL_IMMUTABLE_COLUMNS = (
    "approval_id",
    "tenant_id",
    "organization_id",
    "event_id",
    "action_type",
    "target_object_ref",
    "target_object_version",
    "artifact_sha256",
    "payload_sha256",
    "legal_profile_id",
    "legal_profile_version",
    "authority_basis_id",
    "expires_at",
    "initiator_principal_id",
    "assigned_approver_principal_id",
    "synthetic_marker",
    "is_synthetic",
    "created_at",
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


def _approval_immutable_update_sql() -> str:
    predicates = " OR ".join(
        f"NEW.{col} IS NOT OLD.{col}" for col in _APPROVAL_IMMUTABLE_COLUMNS
    )
    return f"""
    CREATE TRIGGER IF NOT EXISTS p1_03a_forbid_approval_immutable_update
    BEFORE UPDATE ON p1_03a_approval_requests
    FOR EACH ROW
    WHEN {predicates}
    BEGIN
      SELECT RAISE(
        ABORT,
        'immutability_violation: approval identity fields cannot be updated'
      );
    END;
    """


def _approval_approved_requires_decision_sql() -> str:
    return """
    CREATE TRIGGER IF NOT EXISTS p1_03a_approved_requires_decision
    BEFORE UPDATE ON p1_03a_approval_requests
    FOR EACH ROW
    WHEN NEW.status = 'APPROVED' AND OLD.status IS NOT 'APPROVED'
    BEGIN
      SELECT CASE
        WHEN NOT EXISTS (
          SELECT 1 FROM p1_03a_decisions
          WHERE approval_id = NEW.approval_id
            AND decision = 'APPROVED'
            AND decision_mode = 'SIMULATED'
        )
        THEN RAISE(
          ABORT,
          'immutability_violation: APPROVED requires matching DecisionRow'
        )
      END;
    END;
    """


def validate_p1_03a_database_url(url: str) -> str:
    """Allow only in-memory SQLite URLs. Reject everything else before connect."""
    if not isinstance(url, str) or not url.strip():
        raise UnsafeDatabaseUrlError("database URL is required")

    normalized = url.strip()
    if normalized in _MEMORY_URLS or _SHARED_MEMORY_URL_RE.fullmatch(normalized):
        return normalized

    raise UnsafeDatabaseUrlError(
        "only in-memory SQLite is allowed for P1-03a "
        f"(got {normalized!r})"
    )


def create_p1_03a_engine(url: str = "sqlite:///:memory:") -> Engine:
    """Create an in-memory engine. Never accepts file/real URLs."""
    safe_url = validate_p1_03a_database_url(url)
    shared = _SHARED_MEMORY_URL_RE.fullmatch(safe_url)

    engine = create_engine(
        safe_url,
        connect_args={"check_same_thread": False},
        # NullPool: every session transaction gets its own DBAPI connection.
        poolclass=NullPool if shared else StaticPool,
        future=True,
    )

    if shared:
        # A shared-cache memory DB lives only while a connection to it is open.
        anchor = sqlite3.connect(
            f"file:{shared.group(1)}?mode=memory&cache=shared",
            uri=True,
            check_same_thread=False,
        )

        @event.listens_for(engine, "engine_disposed")
        def _close_anchor(_engine):  # type: ignore[no-untyped-def]
            anchor.close()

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
        conn.execute(text(_approval_immutable_update_sql()))
        conn.execute(text(_approval_approved_requires_decision_sql()))
        conn.execute(text(_forbid_delete_sql("p1_03a_approval_requests")))


def init_p1_03a_db(engine: Engine) -> None:
    P103AApprovalGateBase.metadata.create_all(bind=engine)
    install_append_only_triggers(engine)


def init_p1_03a_integration_db(engine: Engine) -> None:
    """Create M02 + P1-03 + P1-03a tables on the same memory engine."""
    from app.m02_test.base import M02TestBase
    from app.m02_test import models as _m02_models  # noqa: F401
    from app.p1_03_legal_profile.base import P103LegalProfileBase
    from app.p1_03_legal_profile.db import install_append_only_triggers as install_p103
    from app.p1_03_legal_profile import models as _p103_models  # noqa: F401

    M02TestBase.metadata.create_all(bind=engine)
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
    finally:
        # close() rolls back whatever was not committed.
        session.close()
