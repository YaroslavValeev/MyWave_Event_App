"""P1-01 M02-TEST: prove isolation from the main app ORM/DB."""

from __future__ import annotations

from app.models.base import Base
from app.m02_test.base import M02TestBase
from app.m02_test.db import create_m02_test_engine, init_m02_test_db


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
    engine = create_m02_test_engine("sqlite://")
    init_m02_test_db(engine)
    after = set(Base.metadata.tables)
    assert before == after
    engine.dispose()
