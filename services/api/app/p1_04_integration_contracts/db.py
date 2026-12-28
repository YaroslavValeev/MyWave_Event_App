"""Isolated in-memory SQLite engine for P1-04 only.

``create_p1_04_engine`` accepts **ONLY** in-memory SQLite
(``sqlite://`` / ``sqlite:///:memory:``). Arbitrary / real DB URLs are
rejected **before** connect.
"""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.p1_04_integration_contracts.base import P104IntegrationBase
from app.p1_04_integration_contracts.errors import UnsafeDatabaseUrlError

# Import models so metadata is populated before create_all.
from app.p1_04_integration_contracts import models as _models  # noqa: F401

_MEMORY_URLS = frozenset({"sqlite://", "sqlite:///:memory:"})


def validate_p1_04_database_url(url: str) -> str:
    """Allow only exact in-memory SQLite URLs. Reject everything else before connect."""
    if not isinstance(url, str) or not url.strip():
        raise UnsafeDatabaseUrlError("database URL is required")

    normalized = url.strip()
    if normalized in _MEMORY_URLS:
        return normalized

    raise UnsafeDatabaseUrlError(
        "only in-memory SQLite is allowed for P1-04 "
        f"(got {normalized!r})"
    )


def create_p1_04_engine(url: str = "sqlite:///:memory:") -> Engine:
    """Create an in-memory engine. Never accepts file/real URLs."""
    safe_url = validate_p1_04_database_url(url)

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


def init_p1_04_db(engine: Engine) -> None:
    P104IntegrationBase.metadata.create_all(bind=engine)


def drop_p1_04_db(engine: Engine) -> None:
    P104IntegrationBase.metadata.drop_all(bind=engine)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


@contextmanager
def p1_04_session(engine: Engine) -> Generator[Session, None, None]:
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


def assert_memory_only(engine: Engine) -> None:
    """Defensive check used by tests."""
    url = str(engine.url)
    if url not in _MEMORY_URLS and ":memory:" not in url:
        raise UnsafeDatabaseUrlError(f"engine URL not memory-only: {url!r}")
    # Touch pragma to prove connect works.
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
