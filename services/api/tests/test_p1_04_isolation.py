"""P1-04: isolation from main app, historical M02, stage independence, zero network."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select

from app.models.base import Base
from app.m02_test.base import M02TestBase
from app.p1_03_legal_profile.base import P103LegalProfileBase
from app.p1_03a_approval_gate.base import P103AApprovalGateBase
from app.p1_04_integration_contracts.base import P104IntegrationBase
from app.p1_04_integration_contracts.constants import (
    HISTORICAL_M02_CALENDAR_IDS,
    INBOX_PROCESSED,
    INBOX_RECEIVED,
    OUTBOX_DELIVERED,
    OUTBOX_PENDING,
    SYNTHETIC_EVENT_ID,
)
from app.p1_04_integration_contracts.db import (
    create_p1_04_engine,
    init_p1_04_db,
    make_session_factory,
    validate_p1_04_database_url,
)
from app.p1_04_integration_contracts.errors import (
    CalendarMutationDenied,
    HistoricalM02Rejected,
    ProjectionNotFound,
    UnsafeDatabaseUrlError,
)
from app.p1_04_integration_contracts.fixtures import make_envelope, prepare_session
from app.p1_04_integration_contracts.models import InboxRow, OutboxRow
from app.p1_04_integration_contracts.projection import (
    calendar_consumer_mutate,
    calendar_consumer_self_publish,
    get_projection,
)
from app.p1_04_integration_contracts.schemas import TypedRef, reject_historical_m02_id
from app.p1_04_integration_contracts.store import (
    count_confirmations,
    deliver_outbox_to_inbox,
    process_inbox_to_projection,
    write_preparation_with_outbox,
)

PACKAGE_DIR = Path(__file__).resolve().parents[1] / "app" / "p1_04_integration_contracts"
GATE_PACKAGE_DIR = PACKAGE_DIR.parent / "p1_03a_approval_gate"


def test_p1_04_base_is_isolated():
    assert P104IntegrationBase is not Base
    assert P104IntegrationBase is not M02TestBase
    assert P104IntegrationBase is not P103LegalProfileBase
    assert P104IntegrationBase is not P103AApprovalGateBase
    assert P104IntegrationBase.metadata is not Base.metadata
    tables = set(P104IntegrationBase.metadata.tables)
    assert tables
    assert all(name.startswith("p1_04_") for name in tables)
    assert set(Base.metadata.tables).isdisjoint(tables)


def test_init_does_not_touch_main_metadata():
    before = set(Base.metadata.tables)
    engine = create_p1_04_engine()
    init_p1_04_db(engine)
    assert set(Base.metadata.tables) == before
    engine.dispose()


@pytest.mark.parametrize(
    "url",
    [
        "sqlite:///tmp/real.db",
        "postgresql://user:pass@localhost/db",
        "sqlite:///:memory:?p1_04=1",
        "",
        "  ",
    ],
)
def test_arbitrary_db_urls_rejected(url):
    with pytest.raises(UnsafeDatabaseUrlError):
        validate_p1_04_database_url(url)
    with pytest.raises(UnsafeDatabaseUrlError):
        create_p1_04_engine(url)


def test_main_app_does_not_import_or_mount_p1_04():
    import app.main as main_mod

    src = open(main_mod.__file__, encoding="utf-8").read()
    assert "p1_04" not in src
    assert "p1-04" not in src
    assert "integration_contracts" not in src
    assert "include_router" in src


def test_package_has_zero_network_adapters():
    forbidden = (
        "import requests",
        "import httpx",
        "import smtplib",
        "import telegram",
        "import slack",
        "import aiohttp",
        "from requests",
        "from httpx",
        "urllib.request",
        "webhook",
    )
    for path in PACKAGE_DIR.glob("*.py"):
        src = path.read_text(encoding="utf-8").lower()
        for token in forbidden:
            assert token not in src, f"{path.name} contains network token {token}"


def test_only_gate_binding_knows_the_p1_03a_gate():
    for path in PACKAGE_DIR.glob("*.py"):
        src = path.read_text(encoding="utf-8")
        assert "execute_approved_action" not in src
        if path.name != "gate_binding.py":
            assert "p1_03a_approval_gate" not in src, f"{path.name} couples to P1-03a"


def test_p1_03a_gate_does_not_import_p1_04():
    for path in GATE_PACKAGE_DIR.glob("*.py"):
        assert "p1_04" not in path.read_text(encoding="utf-8"), path.name


def test_no_bare_except_exception_in_isolated_packages():
    for package in (PACKAGE_DIR, GATE_PACKAGE_DIR):
        for path in package.glob("*.py"):
            src = path.read_text(encoding="utf-8")
            assert "except Exception" not in src, path.name
            assert "except BaseException" not in src, path.name
            assert "except:" not in src, path.name


@pytest.mark.parametrize("bad_id", sorted(HISTORICAL_M02_CALENDAR_IDS))
def test_historical_m02_and_p0_ambiguous_ids_rejected(bad_id):
    with pytest.raises(HistoricalM02Rejected):
        reject_historical_m02_id(bad_id)
    with pytest.raises(HistoricalM02Rejected):
        TypedRef(
            issuer="m02-test-issuer-a",
            entity_type="calendar_event_id",
            local_id=bad_id,
            tenant_id="m02-test-tenant-a",
        )


def test_synthetic_event_id_accepted_and_distinct_from_historical():
    ref = TypedRef(
        issuer="m02-test-issuer-a",
        entity_type="event_id",
        local_id=SYNTHETIC_EVENT_ID,
        tenant_id="m02-test-tenant-a",
    )
    assert ref.local_id == "m02-test-evt-0001"
    assert SYNTHETIC_EVENT_ID not in HISTORICAL_M02_CALENDAR_IDS
    assert len([x for x in HISTORICAL_M02_CALENDAR_IDS if x.startswith("p0-cal-m02-ambig-")]) == 9


def test_calendar_consumer_cannot_mutate_or_self_publish():
    with pytest.raises(CalendarMutationDenied):
        calendar_consumer_mutate(event_id=SYNTHETIC_EVENT_ID, starts_at="x")
    with pytest.raises(CalendarMutationDenied):
        calendar_consumer_self_publish()


def test_delivery_and_processing_are_separate_stages():
    engine = create_p1_04_engine()
    init_p1_04_db(engine)
    session = make_session_factory(engine)()
    prepare_session(session)
    session.commit()

    env = make_envelope(envelope_id="p1-04-env-indep", idempotency_key="p1-04-idem-indep-001")
    write_preparation_with_outbox(session, env)
    session.commit()
    assert session.get(OutboxRow, env.envelope_id).status == OUTBOX_PENDING
    assert list(session.scalars(select(InboxRow)).all()) == []

    inbox = deliver_outbox_to_inbox(session, env.envelope_id)
    session.commit()
    assert inbox.status == INBOX_RECEIVED
    assert session.get(OutboxRow, env.envelope_id).status == OUTBOX_DELIVERED
    with pytest.raises(ProjectionNotFound):
        get_projection(session, SYNTHETIC_EVENT_ID)

    process_inbox_to_projection(session, inbox.inbox_id)
    session.commit()
    assert session.get(InboxRow, inbox.inbox_id).status == INBOX_PROCESSED
    assert get_projection(session, SYNTHETIC_EVENT_ID).revision_seq == 1
    assert count_confirmations(session) == 0
    session.close()
    engine.dispose()
