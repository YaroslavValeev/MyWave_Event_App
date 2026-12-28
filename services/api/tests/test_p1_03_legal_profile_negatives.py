"""P1-03: mandatory negative tests (denials & prohibitions)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.p1_03_legal_profile.constants import (
    CONSENT_VERSION_A,
    CONSENT_VERSION_B,
    LEGAL_ENTITY_A,
    LEGAL_ENTITY_B,
    ORG_A,
    ORG_B,
    PURPOSE_AUDIT,
    PURPOSE_EVENT_OPS,
    RECIPIENT_ORG_A,
    RECIPIENT_ORG_B,
    SUBJECT_A,
    SUBJECT_B,
    TENANT_A,
    TENANT_B,
)
from app.p1_03_legal_profile.db import create_p1_03_engine, init_p1_03_db, make_session_factory
from app.p1_03_legal_profile.errors import (
    CrossTenantDenied,
    DisallowedRecipient,
    ExpiredAuthority,
    ExpiredProfile,
    ForeignConsentReuse,
    OfficialReleaseForbidden,
    OrgLegalEntityMismatch,
    RevokedAuthority,
    RevokedProfile,
)
from app.p1_03_legal_profile.fixtures import (
    make_consent,
    make_fully_active_synthetic_profile,
    make_profile,
    make_signer,
)
from app.p1_03_legal_profile.store import (
    commit_profile,
    list_audit,
    read_profile,
    request_official_release,
    revoke_consent,
    revoke_profile,
    store_consent,
    transfer_or_disclose,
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


def test_official_release_forbidden_even_when_fully_active(session):
    profile = make_fully_active_synthetic_profile()
    commit_profile(session, profile)
    with pytest.raises(OfficialReleaseForbidden) as exc:
        request_official_release(session, profile.profile_id)
    assert exc.value.code == "official_release_forbidden"


def test_real_pii_marker_rejected():
    with pytest.raises(ValidationError):
        make_profile(data_category="REAL_EMAIL")
    with pytest.raises(ValidationError):
        make_profile(purpose="REAL_FULL_NAME")


def test_missing_processing_basis_rejected():
    with pytest.raises(ValidationError):
        make_profile(processing_basis=None)
    with pytest.raises(ValidationError):
        make_profile(processing_basis="NOT_A_BASIS")


def test_consent_required_when_basis_is_consent():
    with pytest.raises(ValidationError):
        make_profile(processing_basis="SYNTHETIC_CONSENT", consent_version=None)


def test_expired_signer_authority_denied(session):
    now = datetime.now(timezone.utc)
    profile = make_profile(
        signer_authority=make_signer(
            status="EXPIRED",
            valid_from=now - timedelta(days=30),
            valid_to=now - timedelta(days=1),
        )
    )
    commit_profile(session, profile)
    with pytest.raises(ExpiredAuthority):
        read_profile(session, profile.profile_id, requester_tenant_id=TENANT_A)


def test_revoked_signer_authority_denied(session):
    profile = make_profile(signer_authority=make_signer(status="REVOKED"))
    commit_profile(session, profile)
    with pytest.raises(RevokedAuthority):
        read_profile(session, profile.profile_id, requester_tenant_id=TENANT_A)


def test_expired_profile_window_denied(session):
    now = datetime.now(timezone.utc)
    profile = make_profile(
        valid_from=now - timedelta(days=10),
        valid_to=now - timedelta(days=1),
    )
    commit_profile(session, profile)
    with pytest.raises(ExpiredProfile):
        read_profile(session, profile.profile_id, requester_tenant_id=TENANT_A, now=now)


def test_cross_tenant_denied(session):
    profile = make_profile(tenant_id=TENANT_A)
    commit_profile(session, profile)
    with pytest.raises(CrossTenantDenied):
        read_profile(session, profile.profile_id, requester_tenant_id=TENANT_B)


def test_org_legal_entity_mismatch_denied(session):
    profile = make_profile(
        organization_id=ORG_A,
        legal_entity_id=LEGAL_ENTITY_A,
    )
    commit_profile(session, profile)
    with pytest.raises(OrgLegalEntityMismatch):
        read_profile(
            session,
            profile.profile_id,
            requester_tenant_id=TENANT_A,
            requester_organization_id=ORG_B,
        )
    with pytest.raises(OrgLegalEntityMismatch):
        read_profile(
            session,
            profile.profile_id,
            requester_tenant_id=TENANT_A,
            requester_legal_entity_id=LEGAL_ENTITY_B,
        )


def test_disallowed_recipient_denied(session):
    profile = make_profile(allowed_recipients=[RECIPIENT_ORG_A])
    commit_profile(session, profile)
    with pytest.raises(DisallowedRecipient):
        transfer_or_disclose(
            session,
            profile.profile_id,
            requester_tenant_id=TENANT_A,
            recipient=RECIPIENT_ORG_B,
        )


def test_foreign_consent_reuse_denied(session):
    profile = make_fully_active_synthetic_profile(
        processing_basis="SYNTHETIC_CONSENT",
        consent_version=CONSENT_VERSION_A,
        tenant_id=TENANT_A,
        organization_id=ORG_A,
        subject_id=SUBJECT_A,
        purpose=PURPOSE_EVENT_OPS,
    )
    commit_profile(session, profile)

    foreign_tenant = make_consent(tenant_id=TENANT_B, consent_version=CONSENT_VERSION_A)
    with pytest.raises(ForeignConsentReuse):
        read_profile(
            session,
            profile.profile_id,
            requester_tenant_id=TENANT_A,
            consent=foreign_tenant,
        )

    foreign_org = make_consent(organization_id=ORG_B)
    with pytest.raises(ForeignConsentReuse):
        read_profile(
            session,
            profile.profile_id,
            requester_tenant_id=TENANT_A,
            consent=foreign_org,
        )

    foreign_subject = make_consent(subject_id=SUBJECT_B)
    with pytest.raises(ForeignConsentReuse):
        read_profile(
            session,
            profile.profile_id,
            requester_tenant_id=TENANT_A,
            consent=foreign_subject,
        )

    foreign_purpose = make_consent(purpose=PURPOSE_AUDIT)
    with pytest.raises(ForeignConsentReuse):
        read_profile(
            session,
            profile.profile_id,
            requester_tenant_id=TENANT_A,
            consent=foreign_purpose,
        )

    wrong_version = make_consent(consent_version=CONSENT_VERSION_B)
    with pytest.raises(ForeignConsentReuse):
        read_profile(
            session,
            profile.profile_id,
            requester_tenant_id=TENANT_A,
            consent=wrong_version,
        )


def test_revocation_stops_access_but_preserves_audit(session):
    profile = make_profile()
    commit_profile(session, profile)
    revoke_profile(session, profile.profile_id, reason="SYNTHETIC_OWNER_REVOKE")
    with pytest.raises(RevokedProfile):
        read_profile(session, profile.profile_id, requester_tenant_id=TENANT_A)
    # Audit history remains readable
    events = list_audit(session, tenant_id=TENANT_A, profile_id=profile.profile_id)
    types = [e.event_type for e in events]
    assert "profile_committed" in types
    assert "profile_revoked" in types
    # Revoked snapshot readable for audit
    revoked_view = read_profile(
        session,
        profile.profile_id,
        requester_tenant_id=TENANT_A,
        allow_revoked_audit=True,
    )
    assert revoked_view.commit_state == "REVOKED"


def test_consent_revocation_stops_use(session):
    profile = make_fully_active_synthetic_profile()
    commit_profile(session, profile)
    consent = make_consent(status="ACTIVE")
    store_consent(session, consent)
    revoked = revoke_consent(session, consent.consent_id, consent.consent_version)
    assert revoked.status == "REVOKED"
    with pytest.raises(RevokedProfile):
        read_profile(
            session,
            profile.profile_id,
            requester_tenant_id=TENANT_A,
            consent=revoked,
        )
    events = list_audit(session, tenant_id=TENANT_A)
    assert any(e.event_type == "consent_revoked" for e in events)
