"""Typed errors for the isolated P1-03a synthetic approval gate."""

from __future__ import annotations


class P103AError(Exception):
    """Base error with a stable machine code."""

    code: str = "p1_03a_error"

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.code)
        self.message = message or self.code


class UnsafeDatabaseUrlError(P103AError):
    code = "unsafe_database_url"


class ValidationDenied(P103AError):
    code = "validation_denied"


# Canonical alias for gate deny paths (acceptance / race tests).
GateDeniedError = ValidationDenied


class AllowlistDenied(ValidationDenied):
    code = "allowlist_denied"


class RealPiiForbidden(ValidationDenied):
    code = "real_pii_forbidden"


class SpoofedActorDenied(ValidationDenied):
    code = "spoofed_actor_denied"


class SelfApprovalDenied(ValidationDenied):
    code = "self_approval_denied"


class ApproverRoleDenied(ValidationDenied):
    code = "approver_role_denied"


class CrossTenantDenied(ValidationDenied):
    code = "cross_tenant_denied"


class CrossOrgDenied(ValidationDenied):
    code = "cross_org_denied"


class CrossContourLinkDenied(ValidationDenied):
    code = "cross_contour_link_denied"


class InvalidStateTransition(ValidationDenied):
    code = "invalid_state_transition"


class ApprovalNotFound(P103AError):
    code = "approval_not_found"


class ApprovalExpired(ValidationDenied):
    code = "approval_expired"


class ApprovalRevoked(ValidationDenied):
    code = "approval_revoked"


class ApprovalNotApproved(ValidationDenied):
    code = "approval_not_approved"


class FingerprintMismatch(ValidationDenied):
    code = "fingerprint_mismatch"


class ArtifactTampered(ValidationDenied):
    code = "artifact_tampered"


class PayloadTampered(ValidationDenied):
    code = "payload_tampered"


class TargetVersionTampered(ValidationDenied):
    code = "target_version_tampered"


class DecisionModeDenied(ValidationDenied):
    code = "decision_mode_denied"


class IdempotencyConflict(P103AError):
    code = "idempotency_conflict"


class ConcurrentExecutionConflict(IdempotencyConflict):
    code = "concurrent_execution_conflict"


class AuthorityDenied(ValidationDenied):
    code = "authority_denied"


class ConsentDenied(ValidationDenied):
    code = "consent_denied"


class LegalProfileDenied(ValidationDenied):
    code = "legal_profile_denied"


class StatusMatrixDenied(ValidationDenied):
    code = "status_matrix_denied"


class ImmutabilityError(P103AError):
    code = "immutability_violation"


class ExecutionAborted(P103AError):
    code = "execution_aborted"


class SimulatedModeRequired(DecisionModeDenied):
    code = "simulated_mode_required"


class LiveAuthDenied(ValidationDenied):
    code = "live_auth_denied"


class IdempotencyKeyInvalid(ValidationDenied):
    code = "idempotency_key_invalid"


class DecisionBindingDenied(ValidationDenied):
    code = "decision_binding_denied"


class TargetVersionLiveMismatch(TargetVersionTampered):
    code = "target_version_live_mismatch"


class TargetBindingDenied(ValidationDenied):
    code = "target_binding_denied"


class OpenTransactionDenied(ValidationDenied):
    """Caller handed over a session/connection with a transaction already open."""

    code = "open_transaction_denied"


class TargetGuardDenied(TargetBindingDenied):
    """A guarded target is not eligible (or has no registered guard)."""

    code = "target_guard_denied"


class AuthorityBasisDenied(AuthorityDenied):
    code = "authority_basis_denied"


class AlreadyExecutedUseReplay(ValidationDenied):
    """First-time execute found a stored artifact — caller must use replay_live."""

    code = "already_executed_use_replay"


class ReplayNotAvailable(ValidationDenied):
    """replay_live found no stored artifact for the approval/idempotency key."""

    code = "replay_not_available"
