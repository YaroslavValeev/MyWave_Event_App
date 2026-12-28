"""Isolated in-memory SQLite engine for M02-TEST only.

P1-02 delta: ``create_m02_test_engine`` accepts **ONLY** in-memory SQLite
(``sqlite://`` / ``sqlite:///:memory:``). Arbitrary URLs, query-param marker
bypasses, pre-existing paths, and symlinks are rejected **before** connect.

File-based SQLite — if ever needed — is created exclusively via
``create_m02_test_file_engine()``, which internally calls ``tempfile.mkdtemp``
and never accepts a caller-supplied URL/path.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.m02_test.base import M02TestBase

# Import models so metadata is populated before create_all.
from app.m02_test import models as _models  # noqa: F401

SYNTHETIC_DB_MARKER = "m02_test_synthetic_"

_MEMORY_URLS = frozenset({"sqlite://", "sqlite:///:memory:"})


class UnsafeDatabaseUrlError(ValueError):
    """Raised when a non-memory / real database URL is supplied."""


def validate_m02_test_database_url(url: str) -> str:
    """Allow only exact in-memory SQLite URLs. Reject everything else before connect."""
    if not isinstance(url, str) or not url.strip():
        raise UnsafeDatabaseUrlError("database URL is required")

    normalized = url.strip()
    if normalized in _MEMORY_URLS:
        return normalized

    # Explicitly reject query-string / fragment marker bypasses and any file URL.
    raise UnsafeDatabaseUrlError(
        "only in-memory SQLite is allowed "
        f"(got {normalized!r}); use create_m02_test_file_engine() for file DBs"
    )


def create_m02_test_engine(url: str = "sqlite:///:memory:") -> Engine:
    """Create an in-memory engine. Never accepts file/real URLs."""
    safe_url = validate_m02_test_database_url(url)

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
        cursor.close()

    return engine


def create_m02_test_file_engine() -> Engine:
    """Create file SQLite inside a brand-new controlled temp directory.

    Callers cannot supply a path/URL. The directory is created here via
    ``tempfile.mkdtemp`` with the synthetic marker prefix.
    """
    base = tempfile.mkdtemp(prefix=SYNTHETIC_DB_MARKER)
    # Refuse to proceed if somehow not a fresh directory we own.
    base_path = Path(base).resolve()
    if not base_path.is_dir():
        raise UnsafeDatabaseUrlError("synthetic temp directory missing")
    if SYNTHETIC_DB_MARKER not in base_path.name:
        raise UnsafeDatabaseUrlError("synthetic temp marker missing")

    db_path = base_path / "m02_test.sqlite"
    # Guard: do not follow a pre-planted symlink as the DB file.
    if db_path.exists() or db_path.is_symlink():
        raise UnsafeDatabaseUrlError("refusing pre-existing or symlink DB path")

    url = f"sqlite:///{db_path}"
    engine = create_engine(
        url,
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_connection, _connection_record):  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    # Stash path for tests/cleanup.
    engine._m02_test_db_dir = str(base_path)  # type: ignore[attr-defined]
    return engine


def init_m02_test_db(engine: Engine) -> None:
    M02TestBase.metadata.create_all(bind=engine)


def drop_m02_test_db(engine: Engine) -> None:
    M02TestBase.metadata.drop_all(bind=engine)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


@contextmanager
def m02_test_session(engine: Engine) -> Generator[Session, None, None]:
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
