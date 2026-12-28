"""P1-03a: isolation from main app, memory-only DB, immutability, zero network."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import text

from app.models.base import Base
from app.m02_test.base import M02TestBase
from app.p1_03_legal_profile.base import P103LegalProfileBase
from app.p1_03a_approval_gate.base import P103AApprovalGateBase
from app.p1_03a_approval_gate.db import (
    create_p1_03a_engine,
    init_p1_03a_db,
    init_p1_03a_integration_db,
    make_session_factory,
    validate_p1_03a_database_url,
)
from app.p1_03a_approval_gate.errors import UnsafeDatabaseUrlError
from app.p1_03a_approval_gate.fixtures import (
    SYNTHETIC_ARTIFACT_BYTES,
    SYNTHETIC_PAYLOAD,
    TARGET_VERSION_A,
    make_approval_request,
    m02_org_ref_a,
    new_session_store,
    prepare_gate_session,
    simulated_approve_command,
)
from app.p1_03a_approval_gate.live_auth import (
    create_approval_live,
    decide_live,
    execute_live,
    issue_gate_bearer,
)

PACKAGE_DIR = Path(__file__).resolve().parents[1] / "app" / "p1_03a_approval_gate"


def test_p1_03a_base_is_isolated():
    assert P103AApprovalGateBase is not Base
    assert P103AApprovalGateBase is not M02TestBase
    assert P103AApprovalGateBase is not P103LegalProfileBase
    assert P103AApprovalGateBase.metadata is not Base.metadata
    tables = set(P103AApprovalGateBase.metadata.tables)
    assert tables
    assert all(name.startswith("p1_03a_") for name in tables)
    assert set(Base.metadata.tables).isdisjoint(tables)


def test_init_does_not_touch_main_metadata():
    before = set(Base.metadata.tables)
    engine = create_p1_03a_engine()
    init_p1_03a_db(engine)
    assert set(Base.metadata.tables) == before
    engine.dispose()


@pytest.mark.parametrize(
    "url",
    [
        "sqlite:///tmp/real.db",
        "postgresql://user:pass@localhost/db",
        "sqlite:///:memory:?p1_03a=1",
        "",
        "  ",
    ],
)
def test_arbitrary_db_urls_rejected(url):
    with pytest.raises(UnsafeDatabaseUrlError):
        validate_p1_03a_database_url(url)
    with pytest.raises(UnsafeDatabaseUrlError):
        create_p1_03a_engine(url)


def test_main_app_does_not_import_or_mount_p1_03a():
    import app.main as main_mod

    src = open(main_mod.__file__, encoding="utf-8").read()
    assert "p1_03a" not in src
    assert "p1-03a" not in src
    assert "approval_gate" not in src
    assert "include_router" in src  # main still mounts only its own routers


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


def test_sqlite_triggers_block_update_delete_and_insert_or_replace():
    engine = create_p1_03a_engine()
    init_p1_03a_integration_db(engine)
    factory = make_session_factory(engine)
    session = factory()
    prepare_gate_session(session)
    session.commit()
    store = new_session_store()
    agent = issue_gate_bearer(session, store, tenant="A", role="agent")
    owner = issue_gate_bearer(session, store, tenant="A", role="owner")
    create_approval_live(
        session,
        store,
        agent,
        make_approval_request(),
        m02_org_ref=m02_org_ref_a(),
    )
    decide_live(session, store, owner, simulated_approve_command(session))
    execute_live(
        session,
        store,
        agent,
        "p1-03a-approval-a-001",
        idempotency_key="p1-03a-idem-immut",
        artifact_bytes=SYNTHETIC_ARTIFACT_BYTES,
        payload=SYNTHETIC_PAYLOAD,
        target_object_version=TARGET_VERSION_A,
        m02_org_ref=m02_org_ref_a(),
    )

    with pytest.raises(Exception):
        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE p1_03a_synthetic_artifacts "
                    "SET target_object_version = 'v9'"
                )
            )

    with pytest.raises(Exception):
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM p1_03a_synthetic_artifacts"))

    with pytest.raises(Exception):
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT OR REPLACE INTO p1_03a_synthetic_artifacts ("
                    "artifact_id, approval_id, idempotency_key, tenant_id, "
                    "organization_id, event_id, action_type, target_object_ref, "
                    "target_object_version, artifact_sha256, payload_sha256, "
                    "decision_fingerprint, result_payload_json, synthetic_marker, "
                    "is_synthetic, created_at"
                    ") SELECT artifact_id, approval_id, idempotency_key, tenant_id, "
                    "organization_id, event_id, action_type, target_object_ref, "
                    "'v-replaced', artifact_sha256, payload_sha256, "
                    "decision_fingerprint, result_payload_json, synthetic_marker, "
                    "is_synthetic, created_at FROM p1_03a_synthetic_artifacts"
                )
            )

    with pytest.raises(Exception):
        with engine.begin() as conn:
            conn.execute(
                text("UPDATE p1_03a_decisions SET reason_code = 'SYNTHETIC_EXPIRED'")
            )

    session.close()
    engine.dispose()
