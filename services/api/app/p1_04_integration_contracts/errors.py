"""Typed errors for the isolated P1-04 integration contracts contour."""

from __future__ import annotations


class P104Error(Exception):
    """Base error with a stable machine code."""

    code: str = "p1_04_error"

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.code)
        self.message = message or self.code


class UnsafeDatabaseUrlError(P104Error):
    code = "unsafe_database_url"


class ValidationDenied(P104Error):
    code = "validation_denied"


class ForbiddenFieldError(ValidationDenied):
    code = "forbidden_field"


class HistoricalM02Rejected(ValidationDenied):
    code = "historical_m02_rejected"


class AllowlistDenied(ValidationDenied):
    code = "allowlist_denied"


class ForeignTenantDenied(ValidationDenied):
    code = "foreign_tenant_denied"


class ForeignIssuerDenied(ValidationDenied):
    code = "foreign_issuer_denied"


class IdempotencyConflict(P104Error):
    code = "idempotency_conflict"


class StaleRevisionIgnored(P104Error):
    code = "stale_revision_ignored"


class KnowledgeTemplateRejected(ValidationDenied):
    code = "knowledge_template_rejected"


class UnknownNotVerifiedError(ValidationDenied):
    code = "unknown_not_verified"


class VerificationPromotionDenied(ValidationDenied):
    code = "verification_promotion_denied"


class CalendarMutationDenied(ValidationDenied):
    code = "calendar_mutation_denied"


class OutboxWriteAborted(P104Error):
    code = "outbox_write_aborted"


class DeliveryFailed(P104Error):
    code = "delivery_failed"


class ProcessingFailed(P104Error):
    code = "processing_failed"


class EnvelopeNotFound(P104Error):
    code = "envelope_not_found"


class ProjectionNotFound(P104Error):
    code = "projection_not_found"
