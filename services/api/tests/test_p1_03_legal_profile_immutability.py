"""P1-03: append-only immutability of committed profile versions."""

from __future__ import annotations

import pytest

from app.p1_03_legal_profile.db import create_p1_03_engine, init_p1_03_db, make_session_factory
from app.p1_03_legal_profile.errors import ImmutabilityError
from app.p1_03_legal_profile.fixtures import make_profile
from app.p1_03_legal_profile.store import (
    commit_profile,
    delete_committed_version,
    get_version_row,
    make_version_record_id,
    mutate_committed_in_place,
    new_version_from,
    revoke_profile,
)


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


def test_commit_then_in_place_mutation_raises(session):
    v1 = commit_profile(session, make_profile())
    assert v1.commit_state == "COMMITTED"
    with pytest.raises(ImmutabilityError):
        mutate_committed_in_place(
            session, v1.profile_id, v1.version, purpose="SYNTHETIC_HACKED"
        )
    row = get_version_row(session, v1.profile_id, 1)
    assert row is not None
    assert row.purpose == "SYNTHETIC_EVENT_OPS"


def test_commit_then_delete_raises(session):
    v1 = commit_profile(session, make_profile())
    with pytest.raises(ImmutabilityError):
        delete_committed_version(session, v1.profile_id, v1.version)
    assert get_version_row(session, v1.profile_id, 1) is not None


def test_new_decision_appends_version(session):
    v1 = commit_profile(session, make_profile())
    v2_draft = new_version_from(
        v1,
        updates={
            "registration_status": "SYNTHETIC_ACTIVE",
            "technical_activation_status": "SYNTHETIC_ACTIVE",
        },
    )
    assert v2_draft.version == 2
    assert v2_draft.previous_version_id == make_version_record_id(v1.profile_id, 1)
    v2 = commit_profile(session, v2_draft)
    assert v2.commit_state == "COMMITTED"
    # History preserved
    assert get_version_row(session, v1.profile_id, 1).registration_status == "UNKNOWN"
    assert get_version_row(session, v1.profile_id, 2).registration_status == "SYNTHETIC_ACTIVE"


def test_revoke_appends_without_rewriting(session):
    v1 = commit_profile(session, make_profile())
    revoked = revoke_profile(session, v1.profile_id, reason="SYNTHETIC_TEST_REVOKE")
    assert revoked.version == 2
    assert revoked.commit_state == "REVOKED"
    historical = get_version_row(session, v1.profile_id, 1)
    assert historical.commit_state == "COMMITTED"
    assert historical.revoked_at is None
