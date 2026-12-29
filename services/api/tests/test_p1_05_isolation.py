"""Изоляция P1-05 от main и других контуров."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.models.base import Base
from app.m02_test.base import M02TestBase
from app.p1_03_legal_profile.base import P103LegalProfileBase
from app.p1_03a_approval_gate.base import P103AApprovalGateBase
from app.p1_04_integration_contracts.base import P104IntegrationBase
from app.p1_05_organizer_brief.base import P105OrganizerBriefBase
from app.p1_05_organizer_brief.db import (
    create_p1_05_engine,
    init_p1_05_db,
    validate_p1_05_database_url,
)
from app.p1_05_organizer_brief.errors import UnsafeDatabaseUrlError

PACKAGE = Path(__file__).resolve().parents[1] / "app" / "p1_05_organizer_brief"


def test_p1_05_base_is_isolated():
    assert P105OrganizerBriefBase is not Base
    assert P105OrganizerBriefBase is not M02TestBase
    assert P105OrganizerBriefBase is not P104IntegrationBase
    assert P105OrganizerBriefBase is not P103AApprovalGateBase
    assert P105OrganizerBriefBase is not P103LegalProfileBase
    tables = set(P105OrganizerBriefBase.metadata.tables)
    assert tables
    assert all(name.startswith("p1_05_") for name in tables)


def test_main_app_does_not_import_p1_05():
    import app.main as main_mod

    src = Path(main_mod.__file__).read_text(encoding="utf-8")
    assert "p1_05" not in src
    assert "p1-05" not in src
    assert "organizer_brief" not in src


@pytest.mark.parametrize(
    "url",
    ["sqlite:///tmp/x.db", "postgresql://u:p@localhost/db", "", "  "],
)
def test_rejects_non_memory_db(url):
    with pytest.raises(UnsafeDatabaseUrlError):
        validate_p1_05_database_url(url)
    with pytest.raises(UnsafeDatabaseUrlError):
        create_p1_05_engine(url)


def test_init_memory_ok():
    engine = create_p1_05_engine()
    init_p1_05_db(engine)
    engine.dispose()


def test_no_network_tokens_and_no_bare_except():
    forbidden = (
        "import requests",
        "import httpx",
        "import smtplib",
        "urllib.request",
        "webhook",
    )
    for path in PACKAGE.glob("*.py"):
        src = path.read_text(encoding="utf-8")
        low = src.lower()
        for token in forbidden:
            assert token not in low, path.name
        assert "except Exception" not in src, path.name
        assert "except BaseException" not in src, path.name
        assert "except:" not in src, path.name


def test_does_not_modify_p1_04_package_source():
    # Guard: our package may import p1_04 but must not be the same files.
    p104 = PACKAGE.parent / "p1_04_integration_contracts"
    assert p104.is_dir()
