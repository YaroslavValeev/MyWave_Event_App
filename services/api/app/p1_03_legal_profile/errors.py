"""Typed errors for the isolated P1-03 legal profile contour."""

from __future__ import annotations


class P103Error(Exception):
    """Base error with a stable machine code."""

    code: str = "p1_03_error"

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.code)
        self.message = message or self.code


class UnsafeDatabaseUrlError(P103Error):
    code = "unsafe_database_url"


class ValidationDenied(P103Error):
    code = "validation_denied"


class RealPiiForbidden(ValidationDenied):
    code = "real_pii_forbidden"


class AllowlistDenied(ValidationDenied):
    code = "allowlist_denied"


class MissingProcessingBasis(ValidationDenied):
    code = "missing_processing_basis"


class InvalidProcessingBasis(ValidationDenied):
    code = "invalid_processing_basis"


class ConsentRequired(ValidationDenied):
    code = "consent_version_required"


class ConsentInactive(ValidationDenied):
    code = "consent_inactive"


class ConsentNotFound(ValidationDenied):
    code = "consent_not_found"


class ForeignConsentReuse(ValidationDenied):
    code = "foreign_consent_reuse"


class ExpiredAuthority(ValidationDenied):
    code = "expired_authority"


class InactiveAuthority(ValidationDenied):
    code = "inactive_authority"


class ExpiredProfile(ValidationDenied):
    code = "expired_profile"


class RevokedAuthority(ValidationDenied):
    code = "revoked_authority"


class RevokedProfile(ValidationDenied):
    code = "revoked_profile"


class CrossTenantDenied(ValidationDenied):
    code = "cross_tenant_denied"


class OrgLegalEntityMismatch(ValidationDenied):
    code = "org_legal_entity_mismatch"


class DisallowedRecipient(ValidationDenied):
    code = "disallowed_recipient"


class OfficialReleaseForbidden(ValidationDenied):
    code = "official_release_forbidden"


class RegistryDenied(ValidationDenied):
    code = "registry_denied"


class EvidenceRejected(RegistryDenied):
    code = "evidence_rejected"


class EntityLinkRejected(RegistryDenied):
    code = "entity_link_rejected"


class StatusMatrixDenied(ValidationDenied):
    code = "status_matrix_denied"


class CrossContourLinkRejected(ValidationDenied):
    code = "cross_contour_link_rejected"


class ZeroRetentionForbidden(ValidationDenied):
    code = "zero_retention_forbidden"


class ImmutabilityError(P103Error):
    code = "immutability_violation"


class ScopeIdentityFrozen(ImmutabilityError):
    code = "scope_identity_frozen"


class ProfileNotFound(P103Error):
    code = "profile_not_found"
