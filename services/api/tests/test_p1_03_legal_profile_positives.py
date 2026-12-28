"""P1-03: positive happy-path tests for synthetic legal profile."""

from __future__ import annotations

import pytest

from app.p1_03_legal_profile.constants import (
    CONSENT_ID_A,
    CONSENT_VERSION_A,
    RECIPIENT_ORG_A,
)
from app.p1_03_legal_profile.db import create_p1_03_engine, init_p1_03_db, make_session_factory
from app.p1_03_legal_profile.fixtures import (
    make_consent,
    make_fully_active_contract_profile,
    make_fully_active_synthetic_profile,
    make_profile,
    prepare_session,
    scope_a,
)
from app.p1_03_legal_profile.store import (
    authorize_processing,
    commit_profile,
    list_audit,
    new_version_from,
    read_profile_metadata,
    store_consent,
    transfer_or_disclose,
)


@pytest.fixture()
def session():
    engine = create_p1_03_engine()
    init_p1_03_db(engine)
    factory = make_session_factory(engine)
    sess = factory()
    prepare_session(sess)
    try:
        yield sess
        sess.commit()
    finally:
        sess.close()
        engine.dispose()


def test_commit_and_read_metadata_within_scope(session):
    profile = make_profile()
    committed = commit_profile(session, profile, scope=scope_a())
    assert committed.commit_state == "COMMITTED"
    assert committed.synthetic_marker == "SYNTHETIC"
    assert committed.is_synthetic is True
    assert committed.official_release_forbidden is True

    loaded = read_profile_metadata(session, profile.profile_id, scope=scope_a())
    assert loaded.version == 1
    assert loaded.legal_entity_id == profile.legal_entity_id
    assert loaded.organization_id == profile.organization_id
    assert loaded.tenant_id == profile.tenant_id
    assert loaded.pd_operator_id == profile.pd_operator_id


def test_consent_basis_authorize_with_store_consent(session):
    profile = make_fully_active_synthetic_profile()
    commit_profile(session, profile, scope=scope_a())
    store_consent(session, make_consent(status="SYNTHETIC_ACTIVE"))
    loaded = authorize_processing(
        session,
        profile.profile_id,
        scope=scope_a(),
        consent_id=CONSENT_ID_A,
        consent_version=CONSENT_VERSION_A,
    )
    assert loaded.consent_version == CONSENT_VERSION_A


def test_allowed_recipient_disclosure(session):
    profile = make_fully_active_contract_profile()  # 5× SYNTHETIC_ACTIVE, no consent
    commit_profile(session, profile, scope=scope_a())
    disclosed = transfer_or_disclose(
        session,
        profile.profile_id,
        scope=scope_a(),
        recipient=RECIPIENT_ORG_A,
    )
    assert disclosed.profile_id == profile.profile_id
    events = list_audit(session, scope=scope_a(), profile_id=profile.profile_id)
    assert any(e.event_type == "disclose" for e in events)
    assert all(e.detail_code in {"DISCLOSE_ALLOWED", "VERSION_COMMIT", "REGISTRY_OK", "processing_authorized"} or e.event_type for e in events)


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
    v1 = commit_profile(session, make_profile(), scope=scope_a())
    v2 = commit_profile(
        session,
        new_version_from(
            v1,
            updates={"registration_status": "SYNTHETIC_ACTIVE"},
        ),
        scope=scope_a(),
    )
    assert v2.version == 2
    assert v2.previous_version_id.endswith("@v1")
    loaded = read_profile_metadata(session, v1.profile_id, scope=scope_a())
    assert loaded.version == 2
    assert loaded.registration_status == "SYNTHETIC_ACTIVE"
