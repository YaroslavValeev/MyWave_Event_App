"""State transitions, self-approval guards, and execute_synthetic_action matrix."""

from __future__ import annotations

from datetime import datetime, timezone

from app.p1_03_legal_profile.constants import CONSENT_REQUIRED_BASES, INDEPENDENT_STATUSES
from app.p1_03_legal_profile.schemas import LegalProfile
from app.p1_03a_approval_gate.constants import (
    ACTIVE_STATUS,
    ALLOWED_APPROVER_ROLES,
    ALLOWED_EXECUTOR_ROLES,
    ALLOWED_INITIATOR_ROLES,
    DECISION_MODE_SIMULATED,
    STATE_APPROVED,
    STATE_EXPIRED,
    STATE_REJECTED,
    STATE_REWORK,
    STATE_WAIT_OWNER,
)
from app.p1_03a_approval_gate.errors import (
    ApprovalExpired,
    ApprovalNotApproved,
    ApprovalRevoked,
    ApproverRoleDenied,
    DecisionModeDenied,
    InvalidStateTransition,
    LegalProfileDenied,
    SelfApprovalDenied,
    SimulatedModeRequired,
    SpoofedActorDenied,
    StatusMatrixDenied,
)
from app.p1_03a_approval_gate.schemas import ServerScope

ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    STATE_WAIT_OWNER: frozenset(
        {STATE_APPROVED, STATE_REWORK, STATE_REJECTED, STATE_EXPIRED}
    ),
    STATE_APPROVED: frozenset(),
    STATE_REWORK: frozenset(),
    STATE_REJECTED: frozenset(),
    STATE_EXPIRED: frozenset(),
}


def _aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def assert_simulated_mode(decision_mode: str) -> None:
    """Automated Owner actions in this contour are SIMULATED only."""
    if decision_mode != DECISION_MODE_SIMULATED:
        raise SimulatedModeRequired(
            "automated Owner approval requires decision_mode=SIMULATED"
        )


def assert_no_client_actor(client_actor_id: str | None) -> None:
    if client_actor_id is not None:
        raise SpoofedActorDenied(
            "decision_actor_id is server-derived; client-supplied actor rejected"
        )


def assert_transition(current: str, target: str) -> None:
    allowed = ALLOWED_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise InvalidStateTransition(f"cannot transition {current} → {target}")


def assert_not_expired(expires_at: datetime, *, now: datetime | None = None) -> None:
    moment = _aware(now or datetime.now(timezone.utc))
    if moment >= _aware(expires_at):
        raise ApprovalExpired("approval expired")


def assert_initiator_role(scope: ServerScope) -> None:
    if scope.role not in ALLOWED_INITIATOR_ROLES:
        raise ApproverRoleDenied(f"role {scope.role!r} cannot initiate approval")


def assert_owner_can_decide(
    scope: ServerScope,
    *,
    initiator_principal_id: str,
    assigned_approver_principal_id: str,
) -> None:
    if scope.role not in ALLOWED_APPROVER_ROLES:
        raise ApproverRoleDenied(
            f"role {scope.role!r} cannot approve; Owner required"
        )
    if scope.principal_id != assigned_approver_principal_id:
        raise ApproverRoleDenied("principal is not the assigned approver")
    if scope.principal_id == initiator_principal_id:
        raise SelfApprovalDenied("initiator cannot approve own request")


def assert_executor_role(scope: ServerScope) -> None:
    if scope.role not in ALLOWED_EXECUTOR_ROLES:
        raise ApproverRoleDenied(f"role {scope.role!r} cannot execute")


def assert_approved_for_execute(
    *,
    status: str,
    consumed: bool,
    revoked: bool,
    expires_at: datetime,
    now: datetime | None = None,
) -> None:
    if revoked:
        raise ApprovalRevoked("approval revoked")
    assert_not_expired(expires_at, now=now)
    if status != STATE_APPROVED:
        raise ApprovalNotApproved(f"execute requires APPROVED, got {status}")
    # consumed is checked by the store for idempotent replay vs conflict.


def assert_five_status_matrix(profile: LegalProfile) -> None:
    """execute_synthetic_action requires all five independent statuses SYNTHETIC_ACTIVE."""
    for name in INDEPENDENT_STATUSES:
        value = getattr(profile, name)
        if value != ACTIVE_STATUS:
            raise StatusMatrixDenied(
                f"execute_synthetic_action requires {name}={ACTIVE_STATUS}, got {value!r}"
            )


def assert_profile_executable(profile: LegalProfile, *, expected_version: int) -> None:
    if profile.version != expected_version:
        raise LegalProfileDenied(
            f"legal profile version {profile.version} is not the approved version {expected_version}"
        )
    if profile.commit_state == "REVOKED":
        raise LegalProfileDenied("legal profile revoked")
    if profile.commit_state != "COMMITTED":
        raise LegalProfileDenied(f"legal profile commit_state={profile.commit_state!r}")
    assert_five_status_matrix(profile)


def profile_requires_consent(profile: LegalProfile) -> bool:
    return profile.processing_basis in CONSENT_REQUIRED_BASES


def assert_decision_mode_allowed(decision_mode: str) -> None:
    if decision_mode != DECISION_MODE_SIMULATED:
        raise DecisionModeDenied("only SIMULATED decisions are accepted in P1-03a")
