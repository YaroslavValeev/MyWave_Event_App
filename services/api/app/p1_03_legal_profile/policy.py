"""Access / release policy for P1-03 synthetic legal profiles."""

from __future__ import annotations

from datetime import datetime, timezone

from app.p1_03_legal_profile.constants import CONSENT_REQUIRED_BASES, REAL_PII_MARKERS
from app.p1_03_legal_profile.errors import (
    CrossTenantDenied,
    DisallowedRecipient,
    ExpiredAuthority,
    ExpiredProfile,
    ForeignConsentReuse,
    OfficialReleaseForbidden,
    OrgLegalEntityMismatch,
    RealPiiForbidden,
    RevokedAuthority,
    RevokedProfile,
)
from app.p1_03_legal_profile.schemas import ConsentVersion, LegalProfile


def assert_no_real_pii(*values: object) -> None:
    for value in values:
        text = str(value)
        for marker in REAL_PII_MARKERS:
            if marker in text:
                raise RealPiiForbidden(f"real PII marker {marker} forbidden")


def assert_official_release_forbidden(profile: LegalProfile) -> None:
    """Even a 100% complete 5× SYNTHETIC_ACTIVE profile never becomes official."""
    raise OfficialReleaseForbidden(
        "M02-TEST / P1-03 never transitions to official publication "
        f"(profile_id={profile.profile_id}, all statuses synthetic-only)"
    )


def try_official_release(profile: LegalProfile) -> None:
    """Explicit gate used by callers — always denies."""
    _ = profile  # completeness irrelevant
    assert_official_release_forbidden(profile)


def assert_profile_window_active(
    profile: LegalProfile,
    *,
    now: datetime | None = None,
) -> None:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    if profile.commit_state == "REVOKED":
        raise RevokedProfile("profile revoked")
    if profile.commit_state == "EXPIRED" or moment > profile.valid_to:
        raise ExpiredProfile("profile validity window expired")
    if moment < profile.valid_from:
        raise ExpiredProfile("profile not yet valid")


def assert_signer_authority_active(
    profile: LegalProfile,
    *,
    now: datetime | None = None,
) -> None:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    auth = profile.signer_authority
    if auth.status == "REVOKED":
        raise RevokedAuthority("signer_authority revoked")
    if auth.status == "EXPIRED" or moment > auth.valid_to:
        raise ExpiredAuthority("signer_authority expired")
    if moment < auth.valid_from:
        raise ExpiredAuthority("signer_authority not yet valid")
    if auth.organization_id != profile.organization_id:
        raise OrgLegalEntityMismatch("signer organization mismatch")
    if auth.legal_entity_id != profile.legal_entity_id:
        raise OrgLegalEntityMismatch("signer legal_entity mismatch")


def assert_tenant_scope(
    profile: LegalProfile,
    *,
    requester_tenant_id: str,
    requester_organization_id: str | None = None,
    requester_legal_entity_id: str | None = None,
) -> None:
    if requester_tenant_id != profile.tenant_id:
        raise CrossTenantDenied("cross-tenant profile access denied")
    if (
        requester_organization_id is not None
        and requester_organization_id != profile.organization_id
    ):
        raise OrgLegalEntityMismatch("organization mismatch")
    if (
        requester_legal_entity_id is not None
        and requester_legal_entity_id != profile.legal_entity_id
    ):
        raise OrgLegalEntityMismatch("legal_entity mismatch")


def assert_recipient_allowed(profile: LegalProfile, recipient: str) -> None:
    if recipient not in profile.allowed_recipients:
        raise DisallowedRecipient(f"recipient {recipient!r} not in allowed_recipients")


def assert_consent_binding(
    profile: LegalProfile,
    consent: ConsentVersion,
) -> None:
    """Reject foreign consent reuse across tenant/org/subject/purpose."""
    if profile.processing_basis not in CONSENT_REQUIRED_BASES:
        return
    if consent.consent_version != profile.consent_version:
        raise ForeignConsentReuse("consent_version mismatch")
    if consent.tenant_id != profile.tenant_id:
        raise ForeignConsentReuse("consent tenant mismatch")
    if consent.organization_id != profile.organization_id:
        raise ForeignConsentReuse("consent organization mismatch")
    if profile.subject_id and consent.subject_id != profile.subject_id:
        raise ForeignConsentReuse("consent subject mismatch")
    if consent.purpose != profile.purpose:
        raise ForeignConsentReuse("consent purpose mismatch")
    if consent.status == "REVOKED":
        raise RevokedProfile("consent revoked")
    if consent.status == "EXPIRED":
        raise ExpiredProfile("consent expired")
