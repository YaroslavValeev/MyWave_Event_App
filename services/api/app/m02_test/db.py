"""Isolated in-memory / synthetic-temp SQLite engine for M02-TEST only.

P1-02: ``create_m02_test_engine`` must NEVER accept arbitrary SQLAlchemy URLs
or arbitrary SQLite file paths. Only:

* in-memory SQLite (``sqlite://``, ``sqlite:///:memory:``) with StaticPool, or
* file SQLite inside a unique temporary directory whose path contains the
  explicit synthetic marker ``m02_test_synthetic_``.

Real database URLs (postgresql, mysql, arbitrary sqlite paths) are rejected
**before** any connection attempt.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.m02_test.base import M02TestBase

# Import models so metadata is populated before create_all.
from app.m02_test import models as _models  # noqa: F401

SYNTHETIC_DB_MARKER = "m02_test_synthetic_"

_MEMORY_URLS = frozenset({"sqlite://", "sqlite:///:memory:"})

_FORBIDDEN_SCHEMES = (
    "postgresql",
    "postgres",
    "mysql",
    "mariadb",
    "oracle",
    "mssql",
    "cockroachdb",
)


class UnsafeDatabaseUrlError(ValueError):
    """Raised when a non-synthetic / real database URL is supplied."""


def _is_allowed_file_sqlite(url: str) -> bool:
    """Allow only sqlite file URLs under a synthetic temp marker path."""
    if not url.startswith("sqlite:///"):
        return False
    # sqlite:////absolute or sqlite:///relative
    raw = url[len("sqlite:///") :]
    if raw in {"", ":memory:"}:
        return False
    path = Path(raw).resolve()
    parts = path.parts
    # Require the synthetic marker somewhere in the absolute path.
    if not any(SYNTHETIC_DB_MARKER in part for part in parts):
        return False
    # Must live under the system temp directory.
    tmp = Path(tempfile.gettempdir()).resolve()
    try:
        path.relative_to(tmp)
    except ValueError:
        return False
    return True


def validate_m02_test_database_url(url: str) -> str:
    """Validate URL without connecting. Raises ``UnsafeDatabaseUrlError``."""
    if not isinstance(url, str) or not url.strip():
        raise UnsafeDatabaseUrlError("database URL is required")

    normalized = url.strip()
    lower = normalized.lower()

    for scheme in _FORBIDDEN_SCHEMES:
        if lower.startswith(f"{scheme}:") or lower.startswith(f"{scheme}+"):
            raise UnsafeDatabaseUrlError(
                f"real database URL rejected before connect: {scheme}"
            )

    if normalized in _MEMORY_URLS:
        return normalized

    if lower.startswith("sqlite:"):
        if _is_allowed_file_sqlite(normalized):
            return normalized
        raise UnsafeDatabaseUrlError(
            "sqlite file URL rejected: only in-memory or "
            f"temp path containing {SYNTHETIC_DB_MARKER!r} is allowed"
        )

    raise UnsafeDatabaseUrlError(
        f"unsupported database URL rejected before connect: {normalized!r}"
    )


def make_synthetic_temp_sqlite_url() -> str:
    """Create a unique temp directory with synthetic marker; return sqlite URL."""
    base = tempfile.mkdtemp(prefix=f"{SYNTHETIC_DB_MARKER}")
    db_path = os.path.join(base, "m02_test.sqlite")
    # Absolute path form for SQLAlchemy.
    return f"sqlite:///{db_path}"


def create_m02_test_engine(url: str = "sqlite:///:memory:") -> Engine:
    """Create an engine that is never shared with the main app DB.

    Rejects unsafe URLs before any ``create_engine`` / connect attempt.
    """
    safe_url = validate_m02_test_database_url(url)

    connect_args: dict = {"check_same_thread": False}
    engine_kwargs: dict = {"future": True}
    if safe_url in _MEMORY_URLS:
        engine_kwargs["poolclass"] = StaticPool

    engine = create_engine(safe_url, connect_args=connect_args, **engine_kwargs)

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_connection, _connection_record):  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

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
