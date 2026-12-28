"""P1-02 M02-TEST: prove isolation from the main app ORM/DB + URL guard."""

from __future__ import annotations

import pytest

from app.models.base import Base
from app.m02_test.base import M02TestBase
from app.m02_test.db import (
    SYNTHETIC_DB_MARKER,
    UnsafeDatabaseUrlError,
    create_m02_test_engine,
    init_m02_test_db,
    make_synthetic_temp_sqlite_url,
    validate_m02_test_database_url,
)


def test_m02_base_is_not_main_base():
    assert M02TestBase is not Base
    assert M02TestBase.metadata is not Base.metadata


def test_m02_tables_not_registered_on_main_metadata():
    main_tables = set(Base.metadata.tables)
    m02_tables = set(M02TestBase.metadata.tables)
    assert m02_tables, "m02 models must register on M02TestBase"
    assert main_tables.isdisjoint(m02_tables)
    assert all(name.startswith("m02_test_") for name in m02_tables)


def test_init_m02_does_not_touch_main_metadata():
    before = set(Base.metadata.tables)
    engine = create_m02_test_engine("sqlite:///:memory:")
    init_m02_test_db(engine)
    after = set(Base.metadata.tables)
    assert before == after
    engine.dispose()


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://db.example.invalid:5432/prod",
        "postgres://db.example.invalid/db",
        "mysql://db.example.invalid/app",
        "mariadb+pymysql://db.example.invalid/app",
        "sqlite:////var/lib/mywave/prod.db",
        "sqlite:///./real_app.db",
        "sqlite:////tmp/not_synthetic_marker/app.db",
        "oracle://db.example.invalid/xe",
    ],
)
def test_real_database_url_rejected_before_connect(url):
    with pytest.raises(UnsafeDatabaseUrlError):
        validate_m02_test_database_url(url)
    with pytest.raises(UnsafeDatabaseUrlError):
        create_m02_test_engine(url)


def test_in_memory_sqlite_allowed():
    for url in ("sqlite://", "sqlite:///:memory:"):
        assert validate_m02_test_database_url(url) == url
        engine = create_m02_test_engine(url)
        engine.dispose()


def test_synthetic_temp_sqlite_allowed():
    url = make_synthetic_temp_sqlite_url()
    assert SYNTHETIC_DB_MARKER in url
    assert validate_m02_test_database_url(url) == url
    engine = create_m02_test_engine(url)
    init_m02_test_db(engine)
    engine.dispose()
