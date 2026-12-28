"""P1-03: positive happy-path tests for synthetic legal profile."""

from __future__ import annotations

from app.p1_03_legal_profile.constants import (
    CONSENT_VERSION_A,
    RECIPIENT_ORG_A,
    TENANT_A,
)
from app.p1_03_legal_profile.db import create_p1_03_engine, init_p1_03_db, make_session_factory
from app.p1_03_legal_profile.fixtures import (
    make_consent,
    make_fully_active_synthetic_profile,
    make_profile,
)
from app.p1_03_legal_profile.store import (
    commit_profile,
    list_audit,
    new_version_from,
    read_profile,
    store_consent,
    transfer_or_disclose,
)
import pytest


@pytest.fixture()
def session():
    engine = create_p1_03_engine()
    init_p1_03_db(engine)
    factory = make_session_factory(engine)
    sess = factory()
    try:
        yield sess
        sess.commit()
    finally:
        sess.close()
        engine.dispose()


def test_commit_and_read_within_tenant(session):
    profile = make_profile()
    committed = commit_profile(session, profile)
    assert committed.commit_state == "COMMITTED"
    assert committed.synthetic_marker == "SYNTHETIC"
    assert committed.is_synthetic is True
    assert committed.official_release_forbidden is True

    loaded = read_profile(session, profile.profile_id, requester_tenant_id=TENANT_A)
    assert loaded.version == 1
    assert loaded.legal_entity_id == profile.legal_entity_id
    assert loaded.organization_id == profile.organization_id
    assert loaded.tenant_id == profile.tenant_id
    assert loaded.pd_operator_id == profile.pd_operator_id


def test_consent_basis_with_matching_consent(session):
    profile = make_fully_active_synthetic_profile(
        processing_basis="SYNTHETIC_CONSENT",
        consent_version=CONSENT_VERSION_A,
    )
    commit_profile(session, profile)
    consent = make_consent(status="ACTIVE")
    store_consent(session, consent)
    loaded = read_profile(
        session,
        profile.profile_id,
        requester_tenant_id=TENANT_A,
        consent=consent,
    )
    assert loaded.consent_version == CONSENT_VERSION_A


def test_allowed_recipient_disclosure(session):
    profile = make_profile()
    commit_profile(session, profile)
    disclosed = transfer_or_disclose(
        session,
        profile.profile_id,
        requester_tenant_id=TENANT_A,
        recipient=RECIPIENT_ORG_A,
    )
    assert disclosed.profile_id == profile.profile_id
    events = list_audit(session, tenant_id=TENANT_A, profile_id=profile.profile_id)
    assert any(e.event_type == "disclose" for e in events)


def test_identity_fields_never_conflated():
    profile = make_profile()
    ids = {
        profile.legal_entity_id,
        profile.organization_id,
        profile.tenant_id,
        profile.pd_operator_id,
    }
    assert len(ids) == 4


def test_append_only_history_readable(session):
    v1 = commit_profile(session, make_profile())
    v2 = commit_profile(
        session,
        new_version_from(
            v1,
            updates={"registration_status": "SYNTHETIC_ACTIVE"},
        ),
    )
    assert v2.version == 2
    assert v2.previous_version_id.endswith("@v1")
    loaded = read_profile(session, v1.profile_id, requester_tenant_id=TENANT_A)
    assert loaded.version == 2
    assert loaded.registration_status == "SYNTHETIC_ACTIVE"
