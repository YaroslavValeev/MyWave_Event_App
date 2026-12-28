"""P1-03: five independent statuses never collapse."""

from __future__ import annotations

import pytest

from app.p1_03_legal_profile.constants import ACTIVE_STATUS, INDEPENDENT_STATUSES, LEGAL_ENTITY_A
from app.p1_03_legal_profile.db import create_p1_03_engine, init_p1_03_db, make_session_factory
from app.p1_03_legal_profile.errors import OfficialReleaseForbidden, StatusMatrixDenied
from app.p1_03_legal_profile.fixtures import (
    make_fully_active_contract_profile,
    make_fully_active_synthetic_profile,
    make_profile,
    prepare_session,
    scope_a,
)
from app.p1_03_legal_profile.models import LegalEntityRegistryRow
from app.p1_03_legal_profile.policy import assert_action_status_matrix, try_official_release
from app.p1_03_legal_profile.registry import get_legal_entity_status
from app.p1_03_legal_profile.store import (
    authorize_processing,
    commit_profile,
    new_version_from,
    revoke_profile,
)


def test_defaults_are_unknown_not_active():
    profile = make_profile()
    for name in INDEPENDENT_STATUSES:
        assert getattr(profile, name) == "UNKNOWN"


def test_technical_activation_does_not_imply_others():
    profile = make_profile(
        technical_activation_status=ACTIVE_STATUS,
        pd_operator_status="UNKNOWN",
        accreditation_status="DRAFT",
        registration_status="DRAFT",
        authority_status="UNKNOWN",
    )
    assert profile.technical_activation_status == ACTIVE_STATUS
    assert profile.pd_operator_status != ACTIVE_STATUS
    assert profile.accreditation_status != ACTIVE_STATUS
    assert profile.registration_status != ACTIVE_STATUS
    assert profile.authority_status != ACTIVE_STATUS


def test_each_status_can_differ_independently():
    profile = make_profile(
        registration_status=ACTIVE_STATUS,
        accreditation_status="DRAFT",
        authority_status="SUSPENDED",
        pd_operator_status="EXPIRED",
        technical_activation_status="REVOKED",
    )
    values = {getattr(profile, name) for name in INDEPENDENT_STATUSES}
    assert len(values) == 5


def test_all_five_active_still_not_official():
    profile = make_fully_active_synthetic_profile()
    for name in INDEPENDENT_STATUSES:
        assert getattr(profile, name) == ACTIVE_STATUS
    with pytest.raises(OfficialReleaseForbidden):
        try_official_release(profile)


def test_setting_one_status_active_does_not_activate_others():
    profile = make_profile(registration_status=ACTIVE_STATUS)
    assert profile.registration_status == ACTIVE_STATUS
    for name in INDEPENDENT_STATUSES:
        if name == "registration_status":
            continue
        assert getattr(profile, name) == "UNKNOWN"
    with pytest.raises(StatusMatrixDenied):
        assert_action_status_matrix(profile, "authorize_processing")


def test_read_metadata_has_no_five_status_requirement():
    profile = make_profile()
    assert_action_status_matrix(profile, "read_profile_metadata")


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


def test_revoke_never_mutates_legal_entity_registry_row(session):
    v1 = commit_profile(session, make_fully_active_contract_profile(), scope=scope_a())
    le = session.get(LegalEntityRegistryRow, LEGAL_ENTITY_A)
    assert le is not None
    snapshot = (le.legal_entity_id, le.status, le.synthetic_marker, le.is_synthetic)
    assert snapshot[1] == "SYNTHETIC_ACTIVE"

    revoked = revoke_profile(
        session,
        v1.profile_id,
        scope=scope_a(),
        reason="SYNTHETIC_TEST_REVOKE",
    )
    assert revoked.commit_state == "REVOKED"

    le_after = session.get(LegalEntityRegistryRow, LEGAL_ENTITY_A)
    assert le_after is not None
    assert (
        le_after.legal_entity_id,
        le_after.status,
        le_after.synthetic_marker,
        le_after.is_synthetic,
    ) == snapshot
    assert get_legal_entity_status(session, LEGAL_ENTITY_A) == "SYNTHETIC_ACTIVE"

    # New version after revocation path must still leave LegalEntity SYNTHETIC_ACTIVE.
    nxt = new_version_from(revoked, updates={"purpose": "SYNTHETIC_AUDIT_TRAIL"})
    commit_profile(session, nxt, scope=scope_a())
    le_final = session.get(LegalEntityRegistryRow, LEGAL_ENTITY_A)
    assert le_final is not None
    assert le_final.status == "SYNTHETIC_ACTIVE"
    assert (
        le_final.legal_entity_id,
        le_final.status,
        le_final.synthetic_marker,
        le_final.is_synthetic,
    ) == snapshot


def test_partial_active_statuses_cannot_authorize(session):
    profile = make_fully_active_contract_profile(accreditation_status="UNKNOWN")
    commit_profile(session, profile, scope=scope_a())
    with pytest.raises(StatusMatrixDenied):
        authorize_processing(session, profile.profile_id, scope=scope_a())
