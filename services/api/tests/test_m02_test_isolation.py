"""P1-02 M02-TEST: DB isolation — in-memory only + bypass negatives."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from app.models.base import Base
from app.m02_test.base import M02TestBase
from app.m02_test.db import (
    SYNTHETIC_DB_MARKER,
    UnsafeDatabaseUrlError,
    create_m02_test_engine,
    create_m02_test_file_engine,
    init_m02_test_db,
    validate_m02_test_database_url,
)


def test_m02_base_is_not_main_base():
    assert M02TestBase is not Base
    assert M02TestBase.metadata is not Base.metadata


def test_m02_tables_not_registered_on_main_metadata():
    main_tables = set(Base.metadata.tables)
    m02_tables = set(M02TestBase.metadata.tables)
    assert m02_tables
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
        "oracle://db.example.invalid/xe",
        # Marker only in query parameter — must NOT bypass.
        f"sqlite:////tmp/anything.db?marker={SYNTHETIC_DB_MARKER}bypass",
        f"sqlite:////tmp/x?{SYNTHETIC_DB_MARKER}=1",
        # Pre-existing path with marker in name — create_m02_test_engine must reject.
        f"sqlite:////tmp/{SYNTHETIC_DB_MARKER}preexisting/db.sqlite",
    ],
)
def test_real_or_bypass_url_rejected_before_connect(url):
    with pytest.raises(UnsafeDatabaseUrlError):
        validate_m02_test_database_url(url)

    connected = False

    def _boom(*_a, **_k):
        nonlocal connected
        connected = True
        raise AssertionError("create_engine must not be called for unsafe URL")

    with patch("app.m02_test.db.create_engine", side_effect=_boom):
        with pytest.raises(UnsafeDatabaseUrlError):
            create_m02_test_engine(url)
    assert connected is False


def test_preexisting_marker_directory_url_rejected(tmp_path: Path):
    preexisting = tmp_path / f"{SYNTHETIC_DB_MARKER}existing"
    preexisting.mkdir()
    db_file = preexisting / "m02_test.sqlite"
    db_file.write_text("not-a-db")
    url = f"sqlite:///{db_file}"
    with pytest.raises(UnsafeDatabaseUrlError):
        validate_m02_test_database_url(url)
    with pytest.raises(UnsafeDatabaseUrlError):
        create_m02_test_engine(url)


def test_symlink_path_url_rejected(tmp_path: Path):
    real = tmp_path / "real_dir"
    real.mkdir()
    link = tmp_path / f"{SYNTHETIC_DB_MARKER}link"
    os.symlink(real, link)
    db = link / "m02_test.sqlite"
    url = f"sqlite:///{db}"
    with pytest.raises(UnsafeDatabaseUrlError):
        create_m02_test_engine(url)


def test_in_memory_sqlite_allowed():
    for url in ("sqlite://", "sqlite:///:memory:"):
        assert validate_m02_test_database_url(url) == url
        engine = create_m02_test_engine(url)
        engine.dispose()


def test_file_engine_helper_creates_controlled_temp():
    engine = create_m02_test_file_engine()
    try:
        init_m02_test_db(engine)
        db_dir = getattr(engine, "_m02_test_db_dir", None)
        assert db_dir is not None
        assert SYNTHETIC_DB_MARKER in Path(db_dir).name
        assert Path(db_dir).is_dir()
    finally:
        engine.dispose()


def test_create_m02_test_engine_rejects_file_helper_url():
    """Even a URL produced by the file helper is rejected by create_m02_test_engine."""
    engine = create_m02_test_file_engine()
    try:
        db_dir = engine._m02_test_db_dir  # type: ignore[attr-defined]
        url = f"sqlite:///{db_dir}/m02_test.sqlite"
        with pytest.raises(UnsafeDatabaseUrlError):
            create_m02_test_engine(url)
    finally:
        engine.dispose()
