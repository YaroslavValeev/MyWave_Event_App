"""Изолированный SQLite в памяти для P1-05.

В одной базе живут таблицы M02-TEST (вход и роли), P1-04 (Knowledge и обмен) и
P1-05. Так статус источника всегда читается из единственного хранилища Knowledge.
Неизменяемость строк P1-05 обеспечивают триггеры самой базы.
"""

from __future__ import annotations

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.m02_test import models as _m02_models  # noqa: F401
from app.m02_test.base import M02TestBase
from app.p1_04_integration_contracts.db import init_p1_04_db
from app.p1_05_organizer_brief import models as _models  # noqa: F401
from app.p1_05_organizer_brief.base import P105OrganizerBriefBase
from app.p1_05_organizer_brief.errors import UnsafeDatabaseUrlError

_MEMORY_URLS = frozenset({"sqlite://", "sqlite:///:memory:"})

IMMUTABLE_TABLES = (
    "p1_05_briefs",
    "p1_05_brief_revisions",
    "p1_05_regulation_snapshots",
    "p1_05_preview_acks",
    "p1_05_approval_requests",
    "p1_05_approval_decisions",
)


def validate_p1_05_database_url(url: str) -> str:
    """Разрешить только SQLite в памяти; всё остальное отклонить до подключения."""
    if isinstance(url, str) and url.strip() in _MEMORY_URLS:
        return url.strip()
    raise UnsafeDatabaseUrlError("Для P1-05 разрешён только SQLite в памяти.")


def create_p1_05_engine(url: str = "sqlite:///:memory:") -> Engine:
    engine = create_engine(
        validate_p1_05_database_url(url),
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_connection, _connection_record):  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        # REPLACE = DELETE + INSERT: без этой настройки триггер DELETE не сработает.
        cursor.execute("PRAGMA recursive_triggers=ON")
        cursor.close()

    return engine


def init_p1_05_db(engine: Engine) -> None:
    M02TestBase.metadata.create_all(bind=engine)
    init_p1_04_db(engine)
    P105OrganizerBriefBase.metadata.create_all(bind=engine)
    with engine.begin() as connection:
        for table in IMMUTABLE_TABLES:
            for action in ("UPDATE", "DELETE"):
                connection.execute(
                    text(
                        f"CREATE TRIGGER IF NOT EXISTS {table}_forbid_{action.lower()} "
                        f"BEFORE {action} ON {table} FOR EACH ROW BEGIN "
                        f"SELECT RAISE(ABORT, 'immutability_violation: {table}'); END;"
                    )
                )


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
