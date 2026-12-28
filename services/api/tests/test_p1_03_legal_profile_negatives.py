"""P1-03: mandatory negative tests (Dot APPROVE WITH CHANGES deltas)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from sqlalchemy import select

from app.p1_03_legal_profile.constants import (
    CONSENT_ID_A,
    CONSENT_VERSION_A,
    CONSENT_VERSION_B,
    EVIDENCE_CHARTER_A,
    LEGAL_ENTITY_A,
    LEGAL_ENTITY_B,
    ORG_A,
    ORG_B,
    PD_OPERATOR_A,
    PURPOSE_AUDIT,
    PURPOSE_EVENT_OPS,
    RECIPIENT_ORG_A,
    RECIPIENT_ORG_B,
    SIGNER_A,
    SUBJECT_A,
    SUBJECT_B,
    TENANT_A,
    TENANT_B,
)
from app.p1_03_legal_profile.db import create_p1_03_engine, init_p1_03_db, make_session_factory
from app.p1_03_legal_profile.errors import (
    ConsentInactive,
    ConsentNotFound,
    ConsentRequired,
    CrossTenantDenied,
    DisallowedRecipient,
    EntityLinkRejected,
    EvidenceRejected,
    ExpiredAuthority,
    ExpiredProfile,
    ForeignConsentReuse,
    InactiveAuthority,
    OfficialReleaseForbidden,
    OrgLegalEntityMismatch,
    RevokedAuthority,
    RevokedProfile,
    StatusMatrixDenied,
)
from app.p1_03_legal_profile.fixtures import (
    make_consent,
    make_evidence,
    make_fully_active_contract_profile,
    make_fully_active_synthetic_profile,
    make_profile,
    make_signer,
    prepare_session,
    scope_a,
)
from app.p1_03_legal_profile.models import AuthorityRegistryRow
from app.p1_03_legal_profile.registry import break_entity_link, revoke_evidence
from app.p1_03_legal_profile.schemas import EvidenceRef, ServerScope
from app.p1_03_legal_profile.store import (
    authorize_processing,
    commit_profile,
    list_audit,
    read_profile_metadata,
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
    prepare_session(sess)
    try:
        yield sess
        sess.commit()
    finally:
        sess.close()
        engine.dispose()


# --- Official release / PII / basis -------------------------------------------------

def test_official_release_forbidden_even_when_fully_active(session):
    profile = make_fully_active_synthetic_profile()
    commit_profile(session, profile, scope=scope_a())
    with pytest.raises(OfficialReleaseForbidden):
        request_official_release(session, profile.profile_id)


def test_real_pii_marker_rejected():
    with pytest.raises(ValidationError):
        make_profile(data_category="REAL_EMAIL")


def test_missing_processing_basis_rejected():
    with pytest.raises(ValidationError):
        make_profile(processing_basis=None)


# --- Consent gates ------------------------------------------------------------------

def test_consent_required_when_basis_is_consent():
    with pytest.raises(ValidationError):
        make_profile(processing_basis="SYNTHETIC_CONSENT", consent_version=None, consent_id=None)


def test_transfer_without_consent_on_consent_basis_denied(session):
    profile = make_fully_active_synthetic_profile()
    commit_profile(session, profile, scope=scope_a())
    with pytest.raises(ConsentRequired):
        transfer_or_disclose(
            session,
            profile.profile_id,
            scope=scope_a(),
            recipient=RECIPIENT_ORG_A,
        )


def test_client_spoofed_consent_object_ignored_missing_store(session):
    """Never trust client consent — missing store row → ConsentNotFound."""
    profile = make_fully_active_synthetic_profile()
    commit_profile(session, profile, scope=scope_a())
    with pytest.raises(ConsentNotFound):
        authorize_processing(
            session,
            profile.profile_id,
            scope=scope_a(),
            consent_id=CONSENT_ID_A,
            consent_version=CONSENT_VERSION_A,
        )


@pytest.mark.parametrize("status", ["DRAFT", "UNKNOWN", "EXPIRED", "REVOKED"])
def test_inactive_consent_statuses_rejected(session, status):
    profile = make_fully_active_synthetic_profile()
    commit_profile(session, profile, scope=scope_a())
    now = datetime.now(timezone.utc)
    consent = make_consent(status=status)
    if status == "EXPIRED":
        consent = make_consent(
            status="EXPIRED",
            expires_at=now - timedelta(hours=1),
        )
    elif status == "REVOKED":
        consent = make_consent(status="REVOKED")
        # also set revoked_at via store revoke path below
    store_consent(session, consent)
    if status == "REVOKED":
        revoke_consent(
            session,
            CONSENT_ID_A,
            CONSENT_VERSION_A,
            scope=scope_a(),
        )
    with pytest.raises((ConsentInactive, RevokedProfile, ExpiredProfile)):
        authorize_processing(
            session,
            profile.profile_id,
            scope=scope_a(),
            consent_id=CONSENT_ID_A,
            consent_version=CONSENT_VERSION_A,
        )


def test_expired_consent_expires_at_denied(session):
    profile = make_fully_active_synthetic_profile()
    commit_profile(session, profile, scope=scope_a())
    now = datetime.now(timezone.utc)
    store_consent(
        session,
        make_consent(
            status="SYNTHETIC_ACTIVE",
            expires_at=now - timedelta(minutes=1),
        ),
    )
    with pytest.raises(ConsentInactive):
        authorize_processing(
            session,
            profile.profile_id,
            scope=scope_a(),
            consent_id=CONSENT_ID_A,
            consent_version=CONSENT_VERSION_A,
            now=now,
        )


def test_foreign_consent_reuse_denied(session):
    profile = make_fully_active_synthetic_profile()
    commit_profile(session, profile, scope=scope_a())
    # Store a consent bound to wrong tenant
    store_consent(session, make_consent(tenant_id=TENANT_B, organization_id=ORG_B))
    with pytest.raises(ForeignConsentReuse):
        authorize_processing(
            session,
            profile.profile_id,
            scope=scope_a(),
            consent_id=CONSENT_ID_A,
            consent_version=CONSENT_VERSION_A,
        )


def test_foreign_consent_purpose_and_subject(session):
    profile = make_fully_active_synthetic_profile()
    commit_profile(session, profile, scope=scope_a())
    store_consent(session, make_consent(purpose=PURPOSE_AUDIT))
    with pytest.raises(ForeignConsentReuse):
        authorize_processing(
            session,
            profile.profile_id,
            scope=scope_a(),
            consent_id=CONSENT_ID_A,
            consent_version=CONSENT_VERSION_A,
        )


# --- Authority ----------------------------------------------------------------------

@pytest.mark.parametrize("status", ["UNKNOWN", "DRAFT"])
def test_unknown_and_draft_authority_rejected_for_processing(session, status):
    profile = make_profile(signer_authority=make_signer(status=status))
    commit_profile(session, profile, scope=scope_a())
    with pytest.raises(InactiveAuthority):
        authorize_processing(session, profile.profile_id, scope=scope_a())


def test_expired_signer_authority_denied(session):
    now = datetime.now(timezone.utc)
    profile = make_profile(
        signer_authority=make_signer(
            status="EXPIRED",
            valid_from=now - timedelta(days=30),
            valid_to=now - timedelta(days=1),
        )
    )
    commit_profile(session, profile, scope=scope_a())
    with pytest.raises((ExpiredAuthority, InactiveAuthority)):
        authorize_processing(session, profile.profile_id, scope=scope_a(), now=now)


def test_revoked_signer_authority_denied(session):
    profile = make_profile(signer_authority=make_signer(status="REVOKED"))
    commit_profile(session, profile, scope=scope_a())
    with pytest.raises(RevokedAuthority):
        authorize_processing(session, profile.profile_id, scope=scope_a())


def test_metadata_read_allowed_with_draft_authority(session):
    profile = make_profile(signer_authority=make_signer(status="DRAFT"))
    commit_profile(session, profile, scope=scope_a())
    meta = read_profile_metadata(session, profile.profile_id, scope=scope_a())
    assert meta.signer_authority.status == "DRAFT"


# --- Registry -----------------------------------------------------------------------

def test_invented_charter_evidence_rejected():
    with pytest.raises(ValidationError):
        make_profile(
            evidence_refs=[
                EvidenceRef(
                    evidence_id="p1-03-evidence-invented-999",
                    kind="SYNTHETIC_CHARTER",
                    issued_at=datetime.now(timezone.utc) - timedelta(hours=1),
                    synthetic_marker="SYNTHETIC",
                    is_synthetic=True,
                )
            ]
        )


def test_unknown_legal_entity_rejected_at_schema():
    with pytest.raises(ValidationError):
        make_profile(legal_entity_id="p1-03-legal-entity-unknown")


def test_revoked_evidence_cannot_activate(session):
    revoke_evidence(session, EVIDENCE_CHARTER_A)
    with pytest.raises(EvidenceRejected):
        commit_profile(session, make_profile(), scope=scope_a())


def test_broken_entity_link_rejected(session):
    break_entity_link(
        session,
        legal_entity_id=LEGAL_ENTITY_A,
        organization_id=ORG_A,
        pd_operator_id=PD_OPERATOR_A,
        tenant_id=TENANT_A,
    )
    with pytest.raises(EntityLinkRejected):
        commit_profile(session, make_profile(), scope=scope_a())


# --- Scope / recipients / lifecycle -------------------------------------------------

def test_expired_profile_window_denied(session):
    now = datetime.now(timezone.utc)
    profile = make_profile(
        valid_from=now - timedelta(days=10),
        valid_to=now - timedelta(days=1),
    )
    commit_profile(session, profile, scope=scope_a())
    with pytest.raises(ExpiredProfile):
        authorize_processing(session, profile.profile_id, scope=scope_a(), now=now)


def test_cross_tenant_denied(session):
    profile = make_profile()
    commit_profile(session, profile, scope=scope_a())
    foreign = ServerScope(tenant_id=TENANT_B, organization_id=ORG_B)
    with pytest.raises(CrossTenantDenied):
        read_profile_metadata(session, profile.profile_id, scope=foreign)


def test_org_mismatch_denied(session):
    profile = make_profile()
    commit_profile(session, profile, scope=scope_a())
    # Same tenant allowlist but wrong org — ServerScope forbids ORG_B with TENANT_A
    # Use scope with TENANT_A + ORG_A but pass mismatched via authorize after...
    with pytest.raises(OrgLegalEntityMismatch):
        # Construct scope with org B is tenant B only — cross tenant instead.
        # Force org mismatch: scope tenant A + we need org B which fails ServerScope allowlist pairing?
        # ServerScope only checks allowlists separately. TENANT_A + ORG_B is constructible.
        bad_scope = ServerScope(tenant_id=TENANT_A, organization_id=ORG_B)
        read_profile_metadata(session, profile.profile_id, scope=bad_scope)


def test_disallowed_recipient_denied(session):
    profile = make_fully_active_contract_profile(allowed_recipients=[RECIPIENT_ORG_A])
    commit_profile(session, profile, scope=scope_a())
    with pytest.raises(DisallowedRecipient):
        transfer_or_disclose(
            session,
            profile.profile_id,
            scope=scope_a(),
            recipient=RECIPIENT_ORG_B,
        )


def test_revocation_stops_access_but_preserves_audit(session):
    profile = make_profile()
    commit_profile(session, profile, scope=scope_a())
    revoke_profile(
        session,
        profile.profile_id,
        scope=scope_a(),
        reason="SYNTHETIC_OWNER_REVOKE",
    )
    with pytest.raises(RevokedProfile):
        read_profile_metadata(session, profile.profile_id, scope=scope_a())
    events = list_audit(session, scope=scope_a(), profile_id=profile.profile_id)
    types = [e.event_type for e in events]
    assert "profile_committed" in types
    assert "profile_revoked" in types
    revoked_view = read_profile_metadata(
        session,
        profile.profile_id,
        scope=scope_a(),
        allow_revoked_audit=True,
    )
    assert revoked_view.commit_state == "REVOKED"


def test_consent_revocation_stops_use(session):
    profile = make_fully_active_synthetic_profile()
    commit_profile(session, profile, scope=scope_a())
    store_consent(session, make_consent(status="SYNTHETIC_ACTIVE"))
    revoke_consent(session, CONSENT_ID_A, CONSENT_VERSION_A, scope=scope_a())
    with pytest.raises((RevokedProfile, ConsentInactive)):
        authorize_processing(
            session,
            profile.profile_id,
            scope=scope_a(),
            consent_id=CONSENT_ID_A,
            consent_version=CONSENT_VERSION_A,
        )


def _authority_a(session):
    row = session.scalars(
        select(AuthorityRegistryRow).where(
            AuthorityRegistryRow.signer_id == SIGNER_A,
            AuthorityRegistryRow.organization_id == ORG_A,
        )
    ).first()
    assert row is not None
    return row


def test_expired_live_registry_window_denied_at_authorize(session):
    profile = make_fully_active_contract_profile()
    commit_profile(session, profile, scope=scope_a())
    now = datetime.now(timezone.utc)
    auth = _authority_a(session)
    auth.valid_to = now - timedelta(minutes=1)
    session.flush()
    with pytest.raises(ExpiredAuthority):
        authorize_processing(session, profile.profile_id, scope=scope_a(), now=now)


def test_live_registry_role_mismatch_denied_at_authorize(session):
    profile = make_fully_active_contract_profile()
    commit_profile(session, profile, scope=scope_a())
    auth = _authority_a(session)
    auth.role = "SYNTHETIC_PD_OFFICER"
    session.flush()
    with pytest.raises(InactiveAuthority):
        authorize_processing(session, profile.profile_id, scope=scope_a())


def test_live_registry_tenant_mismatch_denied_at_authorize(session):
    profile = make_fully_active_contract_profile()
    commit_profile(session, profile, scope=scope_a())
    auth = _authority_a(session)
    auth.tenant_id = TENANT_B
    session.flush()
    with pytest.raises(EntityLinkRejected):
        authorize_processing(session, profile.profile_id, scope=scope_a())


def test_revoked_live_registry_authority_denied_at_authorize(session):
    profile = make_fully_active_contract_profile()
    commit_profile(session, profile, scope=scope_a())
    auth = _authority_a(session)
    auth.status = "REVOKED"
    session.flush()
    with pytest.raises(EntityLinkRejected):
        authorize_processing(session, profile.profile_id, scope=scope_a())


def test_five_unknown_statuses_cannot_authorize_or_disclose(session):
    profile = make_profile()  # 5× UNKNOWN, CONTRACT
    commit_profile(session, profile, scope=scope_a())
    with pytest.raises(StatusMatrixDenied):
        authorize_processing(session, profile.profile_id, scope=scope_a())
    with pytest.raises(StatusMatrixDenied):
        transfer_or_disclose(
            session,
            profile.profile_id,
            scope=scope_a(),
            recipient=RECIPIENT_ORG_A,
        )


def test_commit_rejects_cross_tenant_scope(session):
    profile = make_profile()
    foreign = ServerScope(tenant_id=TENANT_B, organization_id=ORG_B)
    with pytest.raises(CrossTenantDenied):
        commit_profile(session, profile, scope=foreign)
