"""P1-03: prove isolation from main app ORM/DB and m02_test base."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from app.models.base import Base
from app.m02_test.base import M02TestBase
from app.p1_03_legal_profile.base import P103LegalProfileBase
from app.p1_03_legal_profile.db import (
    create_p1_03_engine,
    init_p1_03_db,
    make_session_factory,
    validate_p1_03_database_url,
)
from app.p1_03_legal_profile.errors import UnsafeDatabaseUrlError
from app.p1_03_legal_profile.fixtures import make_profile, prepare_session, scope_a
from app.p1_03_legal_profile.store import commit_profile


def test_p1_03_base_is_not_main_or_m02_base():
    assert P103LegalProfileBase is not Base
    assert P103LegalProfileBase is not M02TestBase
    assert P103LegalProfileBase.metadata is not Base.metadata
    assert P103LegalProfileBase.metadata is not M02TestBase.metadata


def test_p1_03_tables_not_registered_on_main_metadata():
    main_tables = set(Base.metadata.tables)
    p103_tables = set(P103LegalProfileBase.metadata.tables)
    assert p103_tables, "p1_03 models must register on P103LegalProfileBase"
    assert main_tables.isdisjoint(p103_tables)
    assert all(name.startswith("p1_03_") for name in p103_tables)


def test_init_p1_03_does_not_touch_main_metadata():
    before = set(Base.metadata.tables)
    engine = create_p1_03_engine("sqlite:///:memory:")
    init_p1_03_db(engine)
    after = set(Base.metadata.tables)
    assert before == after
    engine.dispose()


@pytest.mark.parametrize(
    "url",
    [
        "sqlite:///tmp/real.db",
        "sqlite:////var/lib/mywave.db",
        "postgresql://user:pass@localhost/db",
        "sqlite:///:memory:?m02_test_synthetic_=1",
        "sqlite://?mode=rw",
        "",
        "  ",
    ],
)
def test_arbitrary_db_urls_rejected_before_connect(url):
    with pytest.raises(UnsafeDatabaseUrlError):
        validate_p1_03_database_url(url)
    with pytest.raises(UnsafeDatabaseUrlError):
        create_p1_03_engine(url)


def test_memory_urls_accepted():
    assert validate_p1_03_database_url("sqlite://") == "sqlite://"
    assert validate_p1_03_database_url("sqlite:///:memory:") == "sqlite:///:memory:"
    engine = create_p1_03_engine()
    init_p1_03_db(engine)
    engine.dispose()


def test_main_app_does_not_import_p1_03_router():
    import app.main as main_mod

    src = open(main_mod.__file__, encoding="utf-8").read()
    assert "p1_03" not in src
    assert "p1-03" not in src


def test_sqlite_triggers_reject_orm_update_and_delete():
    engine = create_p1_03_engine()
    init_p1_03_db(engine)
    factory = make_session_factory(engine)
    session = factory()
    prepare_session(session)
    commit_profile(session, make_profile(), scope=scope_a())
    session.commit()

    # Real SQL UPDATE against committed row → DB-level abort.
    with pytest.raises(Exception):
        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE p1_03_legal_profile_versions "
                    "SET purpose = 'SYNTHETIC_AUDIT_TRAIL' WHERE version = 1"
                )
            )
    session.rollback()

    # Real SQL DELETE against committed row → DB-level abort.
    with pytest.raises(Exception):
        with engine.begin() as conn:
            conn.execute(
                text("DELETE FROM p1_03_legal_profile_versions WHERE version = 1")
            )
    session.close()
    engine.dispose()
