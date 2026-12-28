"""P1-03: append-only immutability + DB triggers + frozen scope identity."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from datetime import datetime, timedelta, timezone

from app.p1_03_legal_profile.constants import (
    EVIDENCE_CHARTER_B,
    LEGAL_ENTITY_A,
    LEGAL_ENTITY_B,
    ORG_B,
    PD_OPERATOR_B,
    SIGNER_B,
    TENANT_B,
)
from app.p1_03_legal_profile.db import create_p1_03_engine, init_p1_03_db, make_session_factory
from app.p1_03_legal_profile.errors import ImmutabilityError, ScopeIdentityFrozen
from app.p1_03_legal_profile.fixtures import make_profile, make_signer, prepare_session, scope_a
from app.p1_03_legal_profile.registry import get_legal_entity_status
from app.p1_03_legal_profile.schemas import EvidenceRef
from app.p1_03_legal_profile.store import (
    _row_to_profile,
    commit_profile,
    delete_committed_version,
    get_latest_row,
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
    prepare_session(sess)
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
            session, v1.profile_id, v1.version, purpose="SYNTHETIC_AUDIT_TRAIL"
        )
    row = get_version_row(session, v1.profile_id, 1)
    assert row is not None
    assert row.purpose == "SYNTHETIC_EVENT_OPS"


def test_commit_then_delete_raises(session):
    v1 = commit_profile(session, make_profile())
    with pytest.raises(ImmutabilityError):
        delete_committed_version(session, v1.profile_id, v1.version)
    assert get_version_row(session, v1.profile_id, 1) is not None


def test_new_decision_appends_version_with_revalidation(session):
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
    with pytest.raises(Exception):
        new_version_from(v1, updates={"tenant_id": "not-allowlisted"})
    v2 = commit_profile(session, v2_draft)
    assert v2.commit_state == "COMMITTED"
    assert get_version_row(session, v1.profile_id, 1).registration_status == "UNKNOWN"
    assert get_version_row(session, v1.profile_id, 2).registration_status == "SYNTHETIC_ACTIVE"


def test_cannot_change_tenant_or_org_on_subsequent_version(session):
    v1 = commit_profile(session, make_profile())
    now = datetime.now(timezone.utc)
    bad = new_version_from(
        v1,
        updates={
            "tenant_id": TENANT_B,
            "organization_id": ORG_B,
            "legal_entity_id": LEGAL_ENTITY_B,
            "pd_operator_id": PD_OPERATOR_B,
            "signer_authority": make_signer(
                signer_id=SIGNER_B,
                organization_id=ORG_B,
                legal_entity_id=LEGAL_ENTITY_B,
            ),
            "evidence_refs": [
                EvidenceRef(
                    evidence_id=EVIDENCE_CHARTER_B,
                    kind="SYNTHETIC_CHARTER",
                    issued_at=now - timedelta(hours=1),
                    synthetic_marker="SYNTHETIC",
                    is_synthetic=True,
                )
            ],
        },
    )
    with pytest.raises(ScopeIdentityFrozen):
        commit_profile(session, bad)


def test_revoke_appends_without_rewriting_or_touching_legal_entity(session):
    v1 = commit_profile(session, make_profile())
    before = get_legal_entity_status(session, LEGAL_ENTITY_A)
    assert before == "SYNTHETIC_ACTIVE"
    revoked = revoke_profile(
        session,
        v1.profile_id,
        scope=scope_a(),
        reason="SYNTHETIC_TEST_REVOKE",
    )
    assert revoked.version == 2
    assert revoked.commit_state == "REVOKED"
    historical = get_version_row(session, v1.profile_id, 1)
    assert historical.commit_state == "COMMITTED"
    assert historical.revoked_at is None
    after = get_legal_entity_status(session, LEGAL_ENTITY_A)
    assert after == before == "SYNTHETIC_ACTIVE"


def test_db_level_update_delete_triggers(session):
    commit_profile(session, make_profile())
    session.commit()
    engine = session.get_bind()

    with pytest.raises(Exception):
        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE p1_03_legal_profile_versions "
                    "SET purpose='SYNTHETIC_AUDIT_TRAIL' WHERE profile_id=:p AND version=1"
                ),
                {"p": "p1-03-profile-a"},
            )

    with pytest.raises(Exception):
        with engine.begin() as conn:
            conn.execute(
                text(
                    "DELETE FROM p1_03_legal_profile_versions "
                    "WHERE profile_id=:p AND version=1"
                ),
                {"p": "p1-03-profile-a"},
            )


def test_duplicate_profile_version_rolls_back_cleanly(session):
    commit_profile(session, make_profile())
    with pytest.raises(ImmutabilityError):
        commit_profile(session, make_profile())  # duplicate version 1
    latest = get_latest_row(session, "p1-03-profile-a")
    assert latest is not None and latest.version == 1
    nxt = new_version_from(_row_to_profile(latest))
    committed = commit_profile(session, nxt)
    assert committed.version == 2
