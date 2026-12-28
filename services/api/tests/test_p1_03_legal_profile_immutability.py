"""P1-03: append-only immutability + DB triggers + frozen scope identity."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, text

from app.p1_03_legal_profile.constants import (
    EVIDENCE_CHARTER_B,
    LEGAL_ENTITY_A,
    LEGAL_ENTITY_B,
    ORG_A,
    ORG_B,
    PD_OPERATOR_B,
    SIGNER_A,
    SIGNER_B,
    TENANT_B,
)
from app.p1_03_legal_profile.db import create_p1_03_engine, init_p1_03_db, make_session_factory
from app.p1_03_legal_profile.errors import ExpiredAuthority, ImmutabilityError, ScopeIdentityFrozen
from app.p1_03_legal_profile.fixtures import make_profile, make_signer, prepare_session, scope_a
from app.p1_03_legal_profile.models import AuthorityRegistryRow, LegalEntityRegistryRow
from app.p1_03_legal_profile.registry import get_legal_entity_status
from app.p1_03_legal_profile.schemas import EvidenceRef, ServerScope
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
    v1 = commit_profile(session, make_profile(), scope=scope_a())
    assert v1.commit_state == "COMMITTED"
    with pytest.raises(ImmutabilityError):
        mutate_committed_in_place(
            session, v1.profile_id, v1.version, purpose="SYNTHETIC_AUDIT_TRAIL"
        )
    row = get_version_row(session, v1.profile_id, 1)
    assert row is not None
    assert row.purpose == "SYNTHETIC_EVENT_OPS"


def test_commit_then_delete_raises(session):
    v1 = commit_profile(session, make_profile(), scope=scope_a())
    with pytest.raises(ImmutabilityError):
        delete_committed_version(session, v1.profile_id, v1.version)
    assert get_version_row(session, v1.profile_id, 1) is not None


def test_new_decision_appends_version_with_revalidation(session):
    v1 = commit_profile(session, make_profile(), scope=scope_a())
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
    v2 = commit_profile(session, v2_draft, scope=scope_a())
    assert v2.commit_state == "COMMITTED"
    assert get_version_row(session, v1.profile_id, 1).registration_status == "UNKNOWN"
    assert get_version_row(session, v1.profile_id, 2).registration_status == "SYNTHETIC_ACTIVE"


def test_cannot_change_tenant_or_org_on_subsequent_version(session):
    v1 = commit_profile(session, make_profile(), scope=scope_a())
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
        commit_profile(
            session,
            bad,
            scope=ServerScope(tenant_id=TENANT_B, organization_id=ORG_B),
        )


def test_revoke_appends_without_rewriting_or_touching_legal_entity(session):
    v1 = commit_profile(session, make_profile(), scope=scope_a())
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
    commit_profile(session, make_profile(), scope=scope_a())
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
    commit_profile(session, make_profile(), scope=scope_a())
    with pytest.raises(ImmutabilityError):
        commit_profile(session, make_profile(), scope=scope_a())  # duplicate version 1
    latest = get_latest_row(session, "p1-03-profile-a")
    assert latest is not None and latest.version == 1
    nxt = new_version_from(_row_to_profile(latest))
    committed = commit_profile(session, nxt, scope=scope_a())
    assert committed.version == 2


def test_insert_or_replace_rejected_for_committed_profile_and_audit(session):
    commit_profile(session, make_profile(), scope=scope_a())
    session.commit()
    engine = session.get_bind()

    with engine.connect() as conn:
        profile_before = conn.execute(
            text(
                "SELECT id, purpose, commit_state FROM p1_03_legal_profile_versions "
                "WHERE profile_id=:p AND version=1"
            ),
            {"p": "p1-03-profile-a"},
        ).mappings().one()
        audit_before = conn.execute(
            text("SELECT id, event_type, detail_code FROM p1_03_audit_events ORDER BY id")
        ).mappings().all()
        assert audit_before

    with pytest.raises(Exception):
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    INSERT OR REPLACE INTO p1_03_legal_profile_versions
                    SELECT id, version_record_id, profile_id, version, previous_version_id,
                           legal_entity_id, organization_id, tenant_id, pd_operator_id, subject_id,
                           processing_basis, 'SYNTHETIC_AUDIT_TRAIL', retention_period,
                           allowed_recipients_json, data_category, consent_id, consent_version,
                           signer_id, signer_role, signer_status, signer_valid_from, signer_valid_to,
                           valid_from, valid_to, evidence_refs_json,
                           registration_status, accreditation_status, authority_status,
                           pd_operator_status, technical_activation_status,
                           synthetic_marker, is_synthetic, official_release_forbidden,
                           commit_state, revoked_at, revocation_reason, created_at
                    FROM p1_03_legal_profile_versions
                    WHERE profile_id=:p AND version=1
                    """
                ),
                {"p": "p1-03-profile-a"},
            )

    with pytest.raises(Exception):
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    REPLACE INTO p1_03_legal_profile_versions
                    SELECT id, version_record_id, profile_id, version, previous_version_id,
                           legal_entity_id, organization_id, tenant_id, pd_operator_id, subject_id,
                           processing_basis, 'SYNTHETIC_AUDIT_TRAIL', retention_period,
                           allowed_recipients_json, data_category, consent_id, consent_version,
                           signer_id, signer_role, signer_status, signer_valid_from, signer_valid_to,
                           valid_from, valid_to, evidence_refs_json,
                           registration_status, accreditation_status, authority_status,
                           pd_operator_status, technical_activation_status,
                           synthetic_marker, is_synthetic, official_release_forbidden,
                           commit_state, revoked_at, revocation_reason, created_at
                    FROM p1_03_legal_profile_versions
                    WHERE profile_id=:p AND version=1
                    """
                ),
                {"p": "p1-03-profile-a"},
            )

    with pytest.raises(Exception):
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    INSERT OR REPLACE INTO p1_03_audit_events
                    SELECT id, 'disclose', profile_id, version_record_id, tenant_id,
                           organization_id, 'DISCLOSE_ALLOWED', synthetic_marker,
                           is_synthetic, created_at
                    FROM p1_03_audit_events
                    ORDER BY id LIMIT 1
                    """
                )
            )

    with engine.connect() as conn:
        profile_after = conn.execute(
            text(
                "SELECT id, purpose, commit_state FROM p1_03_legal_profile_versions "
                "WHERE profile_id=:p AND version=1"
            ),
            {"p": "p1-03-profile-a"},
        ).mappings().one()
        audit_after = conn.execute(
            text("SELECT id, event_type, detail_code FROM p1_03_audit_events ORDER BY id")
        ).mappings().all()
    assert dict(profile_after) == dict(profile_before)
    assert profile_after["purpose"] == "SYNTHETIC_EVENT_OPS"
    assert [dict(r) for r in audit_after] == [dict(r) for r in audit_before]


def test_atomic_revoke_rolls_back_when_registry_window_expired(session):
    v1 = commit_profile(session, make_profile(), scope=scope_a())
    now = datetime.now(timezone.utc)
    auth = session.scalars(
        select(AuthorityRegistryRow).where(
            AuthorityRegistryRow.signer_id == SIGNER_A,
            AuthorityRegistryRow.organization_id == ORG_A,
        )
    ).first()
    assert auth is not None
    auth.valid_to = now - timedelta(minutes=1)
    session.flush()
    le_before = session.get(LegalEntityRegistryRow, LEGAL_ENTITY_A)
    assert le_before is not None and le_before.status == "SYNTHETIC_ACTIVE"

    with pytest.raises(ExpiredAuthority):
        revoke_profile(
            session,
            v1.profile_id,
            scope=scope_a(),
            reason="SYNTHETIC_TEST_REVOKE",
            now=now,
        )

    latest = get_latest_row(session, v1.profile_id)
    assert latest is not None
    assert latest.version == 1
    assert latest.commit_state == "COMMITTED"
    le_after = session.get(LegalEntityRegistryRow, LEGAL_ENTITY_A)
    assert le_after is not None
    assert le_after.status == "SYNTHETIC_ACTIVE"
