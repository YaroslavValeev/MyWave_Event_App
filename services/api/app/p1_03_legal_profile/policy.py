"""Access / release policy for P1-03 synthetic legal profiles."""

from __future__ import annotations

from datetime import datetime, timezone

from app.p1_03_legal_profile.constants import (
    ACTIVE_STATUS,
    AUTHORIZED_SIGNER_ROLES,
    CONSENT_REQUIRED_BASES,
    INDEPENDENT_STATUSES,
    REAL_PII_MARKERS,
)
from app.p1_03_legal_profile.errors import (
    AllowlistDenied,
    ConsentInactive,
    ConsentRequired,
    CrossTenantDenied,
    DisallowedRecipient,
    ExpiredAuthority,
    ExpiredProfile,
    ForeignConsentReuse,
    InactiveAuthority,
    OfficialReleaseForbidden,
    OrgLegalEntityMismatch,
    RealPiiForbidden,
    RevokedAuthority,
    RevokedProfile,
    StatusMatrixDenied,
)

# Explicit required-status matrix per action. Empty mapping = no five-status
# confirmation requirement (metadata read still blocks REVOKED commit_state).
_FIVE_ACTIVE = {
    "registration_status": frozenset({ACTIVE_STATUS}),
    "accreditation_status": frozenset({ACTIVE_STATUS}),
    "authority_status": frozenset({ACTIVE_STATUS}),
    "pd_operator_status": frozenset({ACTIVE_STATUS}),
    "technical_activation_status": frozenset({ACTIVE_STATUS}),
}

ACTION_STATUS_MATRIX: dict[str, dict[str, frozenset[str]]] = {
    "read_profile_metadata": {},
    "authorize_processing": dict(_FIVE_ACTIVE),
    "transfer_or_disclose": dict(_FIVE_ACTIVE),
    "execute_synthetic_action": dict(_FIVE_ACTIVE),
}


def assert_action_status_matrix(profile: LegalProfile, action: str) -> None:
    """Enforce independent five-status confirmation for the given action.

    UNKNOWN / DRAFT / REVOKED (and any non-allowed value) are blocked wherever
    the matrix requires confirmation. Statuses never collapse into each other.
    """
    if action not in ACTION_STATUS_MATRIX:
        raise AllowlistDenied(f"unknown action for status matrix: {action!r}")
    required = ACTION_STATUS_MATRIX[action]
    if not required:
        return
    for field in INDEPENDENT_STATUSES:
        allowed = required.get(field)
        if allowed is None:
            continue
        actual = getattr(profile, field)
        if actual not in allowed:
            raise StatusMatrixDenied(
                f"{action} requires {field} in {sorted(allowed)}, got {actual!r}"
            )
from app.p1_03_legal_profile.schemas import ConsentVersion, LegalProfile, ServerScope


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
        f"(profile_id={profile.profile_id})"
    )


def try_official_release(profile: LegalProfile) -> None:
    _ = profile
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
    """Authorize processing/transfer: status must be SYNTHETIC_ACTIVE (not UNKNOWN/DRAFT)."""
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    auth = profile.signer_authority

    if auth.status in {"UNKNOWN", "DRAFT"}:
        raise InactiveAuthority(
            f"signer_authority.status={auth.status!r} cannot authorize processing"
        )
    if auth.status == "REVOKED":
        raise RevokedAuthority("signer_authority revoked")
    if auth.status == "EXPIRED" or moment > auth.valid_to:
        raise ExpiredAuthority("signer_authority expired")
    if moment < auth.valid_from:
        raise ExpiredAuthority("signer_authority not yet valid")
    if auth.status != ACTIVE_STATUS:
        raise InactiveAuthority(
            f"signer_authority.status must be {ACTIVE_STATUS}, got {auth.status!r}"
        )
    if auth.role not in AUTHORIZED_SIGNER_ROLES:
        raise InactiveAuthority(f"unauthorized signer role: {auth.role!r}")
    if auth.organization_id != profile.organization_id:
        raise OrgLegalEntityMismatch("signer organization mismatch")
    if auth.legal_entity_id != profile.legal_entity_id:
        raise OrgLegalEntityMismatch("signer legal_entity mismatch")
    if profile.processing_basis not in CONSENT_REQUIRED_BASES | {
        "SYNTHETIC_CONTRACT",
        "SYNTHETIC_LEGAL_OBLIGATION",
        "SYNTHETIC_LEGITIMATE_INTEREST",
        "SYNTHETIC_PUBLIC_TASK",
    }:
        raise InactiveAuthority("processing_basis not confirmed")


def assert_server_scope(profile: LegalProfile, scope: ServerScope) -> None:
    if scope.tenant_id != profile.tenant_id:
        raise CrossTenantDenied("cross-tenant profile access denied")
    if scope.organization_id != profile.organization_id:
        raise OrgLegalEntityMismatch("organization mismatch")


def assert_recipient_allowed(profile: LegalProfile, recipient: str) -> None:
    if recipient not in profile.allowed_recipients:
        raise DisallowedRecipient(f"recipient {recipient!r} not in allowed_recipients")


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def assert_authoritative_consent(
    profile: LegalProfile,
    consent: ConsentVersion,
    *,
    now: datetime | None = None,
) -> None:
    """Validate store-loaded consent for processing (never trust client objects)."""
    moment = _aware(now or datetime.now(timezone.utc))
    assert moment is not None

    if profile.processing_basis not in CONSENT_REQUIRED_BASES:
        return

    if consent.status in {"DRAFT", "UNKNOWN"}:
        raise ConsentInactive(f"consent status {consent.status!r} cannot authorize")
    if consent.status == "REVOKED":
        raise RevokedProfile("consent revoked")
    if consent.status == "EXPIRED":
        raise ExpiredProfile("consent expired")
    if consent.status != ACTIVE_STATUS:
        raise ConsentInactive(f"consent status must be {ACTIVE_STATUS}")

    issued_at = _aware(consent.issued_at)
    expires_at = _aware(consent.expires_at)
    revoked_at = _aware(consent.revoked_at)
    assert issued_at is not None

    if issued_at > moment:
        raise ConsentInactive("consent issued_at must be <= now")
    if expires_at is None or expires_at <= moment:
        raise ConsentInactive("consent expires_at must be > now")
    if revoked_at is not None:
        raise RevokedProfile("consent revoked_at set")

    if not profile.subject_id:
        raise ConsentRequired("profile subject_id mandatory for consent basis")
    if consent.subject_id != profile.subject_id:
        raise ForeignConsentReuse("consent subject mismatch")
    if consent.consent_version != profile.consent_version:
        raise ForeignConsentReuse("consent_version mismatch")
    if profile.consent_id and consent.consent_id != profile.consent_id:
        raise ForeignConsentReuse("consent_id mismatch")
    if consent.tenant_id != profile.tenant_id:
        raise ForeignConsentReuse("consent tenant mismatch")
    if consent.organization_id != profile.organization_id:
        raise ForeignConsentReuse("consent organization mismatch")
    if consent.purpose != profile.purpose:
        raise ForeignConsentReuse("consent purpose mismatch")
