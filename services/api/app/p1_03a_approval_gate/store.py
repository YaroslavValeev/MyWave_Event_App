"""Internal create / decide / execute / replay helpers for the isolated P1-03a gate.

Public acceptance entry points live in ``live_auth`` (Bearer → live principal →
server-built ServerScope). Helpers here are private module surface: they must
not be called with a client- or test-supplied stale ServerScope as a bypass.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.p1_03_legal_profile.constants import CONSENT_REQUIRED_BASES
from app.p1_03_legal_profile.errors import (
    EntityLinkRejected,
    EvidenceRejected,
    ExpiredAuthority,
    InactiveAuthority,
    P103Error,
)
from app.p1_03_legal_profile.models import AuthorityRegistryRow
from app.p1_03_legal_profile.policy import (
    assert_authoritative_consent,
    assert_profile_window_active,
)
from app.p1_03_legal_profile.registry import assert_registry_allows_profile
from app.p1_03_legal_profile.store import get_latest_row, get_version_row, load_consent, _row_to_profile
from app.p1_03a_approval_gate.constants import (
    AUTHORITY_BASIS_A,
    AUTHORITY_BASIS_B,
    AUTHORITY_BASIS_VERSION_A,
    AUTHORITY_BASIS_VERSION_B,
    DECISION_MODE_SIMULATED,
    EVENT_A,
    EVENT_B,
    IDEMPOTENCY_KEY_PATTERN,
    ORG_A,
    ORG_B,
    REASON_EXECUTE_OK,
    STATE_APPROVED,
    STATE_WAIT_OWNER,
    SYNTHETIC_MARKER,
    TARGET_A,
    TARGET_B,
    TARGET_REF_ENTITY_TYPE,
    TARGET_REF_ISSUER_A,
    TARGET_REF_ISSUER_B,
    TARGET_REF_LOCAL_A,
    TARGET_REF_LOCAL_B,
    TARGET_VERSION_A,
    TARGET_VERSION_B,
    TENANT_A,
    TENANT_B,
)
from app.p1_03a_approval_gate.cross_contour import (
    assert_request_matches_link,
    assert_scope_matches_request,
    to_legal_scope,
)
from app.p1_03a_approval_gate.errors import (
    AlreadyExecutedUseReplay,
    ApprovalNotFound,
    ArtifactTampered,
    AuthorityBasisDenied,
    AuthorityDenied,
    ConcurrentExecutionConflict,
    ConsentDenied,
    DecisionBindingDenied,
    ExecutionAborted,
    FingerprintMismatch,
    IdempotencyConflict,
    IdempotencyKeyInvalid,
    LegalProfileDenied,
    PayloadTampered,
    ReplayNotAvailable,
    TargetBindingDenied,
    TargetVersionLiveMismatch,
    TargetVersionTampered,
)
from app.p1_03a_approval_gate.fingerprint import (
    canonical_expires_at,
    compute_decision_fingerprint,
    sha256_canonical,
    sha256_hex,
)
from app.p1_03a_approval_gate.models import (
    ApprovalRequestRow,
    AuditEventRow,
    AuthorityBasisBindingRow,
    DecisionRow,
    SyntheticArtifactRow,
    TargetObjectVersionRow,
)
from app.p1_03a_approval_gate.policy import (
    assert_approved_for_execute,
    assert_decision_mode_allowed,
    assert_executor_role,
    assert_initiator_role,
    assert_no_client_actor,
    assert_not_expired,
    assert_owner_can_decide,
    assert_profile_executable,
    assert_simulated_mode,
    assert_transition,
    profile_requires_consent,
)
from app.p1_03a_approval_gate.schemas import (
    ApprovalRequest,
    Decision,
    DecisionCommand,
    ExecutionResult,
    ServerScope,
)

# Serialize writers on StaticPool memory SQLite (single shared connection).
_WRITE_LOCK = threading.RLock()
_IDEMPOTENCY_RE = re.compile(IDEMPOTENCY_KEY_PATTERN)

ExecutionFailHook = Callable[[], None]

__all__ = [
    "assert_idempotency_key",
    "assert_session_txn_closed",
    "begin_controlled_transaction",
    "complete_controlled_transaction",
    "count_artifacts",
    "fingerprint_for_row",
    "get_approval_row",
    "get_decision_row",
    "seed_authority_basis_bindings",
    "seed_target_object_versions",
]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def assert_idempotency_key(idempotency_key: str) -> str:
    if not isinstance(idempotency_key, str) or _IDEMPOTENCY_RE.fullmatch(idempotency_key) is None:
        raise IdempotencyKeyInvalid(
            "idempotency_key must match ^p1-03a-idem-[a-z0-9-]{1,96}$"
        )
    return idempotency_key


def begin_controlled_transaction(session: Session) -> None:
    """Acquire RESERVED SQLite lock when the DBAPI connection is idle."""
    conn = session.connection()
    dbapi = getattr(conn.connection, "dbapi_connection", conn.connection)
    in_txn = bool(getattr(dbapi, "in_transaction", False))
    if not in_txn:
        conn.exec_driver_sql("BEGIN IMMEDIATE")


def complete_controlled_transaction(session: Session, *, commit: bool) -> None:
    """Always finish the controlled TX — never leave it dangling."""
    if commit:
        session.commit()
    else:
        session.rollback()


def assert_session_txn_closed(session: Session) -> None:
    """Acceptance helper: no nested TX and no pending dirty state after gate ops."""
    if session.in_nested_transaction():
        raise AssertionError("session left in nested transaction")
    if session.new or session.dirty or session.deleted:
        raise AssertionError(
            "session left with pending ORM state after controlled transaction"
        )


def authority_basis_digest(
    *,
    authority_id: int,
    signer_id: str,
    principal_id: str,
    role: str,
    tenant_id: str,
    organization_id: str,
    valid_from: datetime,
    valid_to: datetime,
    version: int,
) -> str:
    payload = "|".join(
        [
            str(authority_id),
            signer_id,
            principal_id,
            role,
            tenant_id,
            organization_id,
            canonical_expires_at(valid_from),
            canonical_expires_at(valid_to),
            str(version),
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _audit(
    session: Session,
    *,
    event_type: str,
    tenant_id: str,
    organization_id: str,
    approval_id: str | None,
    detail_code: str,
) -> None:
    session.add(
        AuditEventRow(
            event_type=event_type,
            approval_id=approval_id,
            tenant_id=tenant_id,
            organization_id=organization_id,
            detail_code=detail_code,
            synthetic_marker=SYNTHETIC_MARKER,
            is_synthetic=True,
            created_at=_now(),
        )
    )
    session.flush()


def _row_to_request(row: ApprovalRequestRow) -> ApprovalRequest:
    return ApprovalRequest(
        approval_id=row.approval_id,
        tenant_id=row.tenant_id,
        organization_id=row.organization_id,
        event_id=row.event_id,
        action_type=row.action_type,  # type: ignore[arg-type]
        target_object_ref=row.target_object_ref,
        target_object_version=row.target_object_version,
        artifact_sha256=row.artifact_sha256,
        payload_sha256=row.payload_sha256,
        legal_profile_id=row.legal_profile_id,
        legal_profile_version=row.legal_profile_version,
        authority_basis_id=row.authority_basis_id,
        expires_at=_aware(row.expires_at),
        initiator_principal_id=row.initiator_principal_id,
        assigned_approver_principal_id=row.assigned_approver_principal_id,
        status=row.status,  # type: ignore[arg-type]
        consumed=row.consumed,
        executed=row.executed,
        revoked=row.revoked,
        synthetic_marker=SYNTHETIC_MARKER,
        is_synthetic=True,
    )


def _fingerprint_record(row: ApprovalRequestRow) -> dict[str, Any]:
    return {
        "approval_id": row.approval_id,
        "tenant_id": row.tenant_id,
        "organization_id": row.organization_id,
        "event_id": row.event_id,
        "action_type": row.action_type,
        "target_object_ref": row.target_object_ref,
        "target_object_version": row.target_object_version,
        "artifact_sha256": row.artifact_sha256,
        "payload_sha256": row.payload_sha256,
        "legal_profile_id": row.legal_profile_id,
        "legal_profile_version": row.legal_profile_version,
        "authority_basis_id": row.authority_basis_id,
        "expires_at": row.expires_at,
        "initiator_principal_id": row.initiator_principal_id,
        "assigned_approver_principal_id": row.assigned_approver_principal_id,
    }


def fingerprint_for_row(row: ApprovalRequestRow) -> str:
    return compute_decision_fingerprint(_fingerprint_record(row))


def get_approval_row(session: Session, approval_id: str) -> ApprovalRequestRow:
    row = session.get(ApprovalRequestRow, approval_id)
    if row is None:
        raise ApprovalNotFound(approval_id)
    return row


def get_decision_row(session: Session, approval_id: str) -> DecisionRow | None:
    return session.scalars(
        select(DecisionRow).where(DecisionRow.approval_id == approval_id)
    ).first()


def lookup_target_object_version(
    session: Session,
    *,
    tenant_id: str,
    organization_id: str,
    event_id: str,
    target_object_ref: str,
) -> TargetObjectVersionRow:
    """Resolve live target by contour + ref — never by object_id alone."""
    row = session.scalars(
        select(TargetObjectVersionRow).where(
            TargetObjectVersionRow.tenant_id == tenant_id,
            TargetObjectVersionRow.organization_id == organization_id,
            TargetObjectVersionRow.event_id == event_id,
            TargetObjectVersionRow.target_object_ref == target_object_ref,
        )
    ).first()
    if row is None:
        raise TargetBindingDenied(
            "target object is not bound to this tenant/organization/event"
        )
    return row


def assert_target_object_bound(
    session: Session,
    *,
    tenant_id: str,
    organization_id: str,
    event_id: str,
    target_object_ref: str,
    target_object_version: str,
) -> TargetObjectVersionRow:
    row = lookup_target_object_version(
        session,
        tenant_id=tenant_id,
        organization_id=organization_id,
        event_id=event_id,
        target_object_ref=target_object_ref,
    )
    if row.target_object_version != target_object_version:
        raise TargetVersionLiveMismatch(
            "live target_object_version differs from approved record"
        )
    return row


def assert_authority_basis_bound(
    session: Session,
    *,
    authority_basis_id: str,
    tenant_id: str,
    organization_id: str,
    now: datetime | None = None,
) -> AuthorityBasisBindingRow:
    """Bind authority_basis_id to the exact active AuthorityRegistryRow snapshot."""
    moment = _aware(now or _now())
    binding = session.get(AuthorityBasisBindingRow, authority_basis_id)
    if binding is None:
        raise AuthorityBasisDenied(f"unknown authority_basis_id={authority_basis_id!r}")
    if binding.tenant_id != tenant_id or binding.organization_id != organization_id:
        raise AuthorityBasisDenied(
            "authority_basis_id is not bound to this tenant/organization"
        )

    live = session.get(AuthorityRegistryRow, binding.authority_id)
    if live is None:
        raise AuthorityBasisDenied("authority registry row missing for authority_basis_id")
    if live.signer_id != binding.signer_id or live.signer_id != authority_basis_id:
        raise AuthorityBasisDenied("authority_basis_id signer mismatch vs registry")
    if live.role != binding.role:
        raise AuthorityBasisDenied("authority_basis role mismatch vs binding")
    if live.tenant_id != binding.tenant_id or live.organization_id != binding.organization_id:
        raise AuthorityBasisDenied("authority_basis tenant/org mismatch vs binding")
    if live.tenant_id != tenant_id or live.organization_id != organization_id:
        raise AuthorityBasisDenied("authority_basis does not match request contour")
    if live.status != "SYNTHETIC_ACTIVE":
        raise AuthorityBasisDenied(
            f"authority_basis live status={live.status!r} is not active"
        )
    if _aware(live.valid_from) != _aware(binding.valid_from) or _aware(
        live.valid_to
    ) != _aware(binding.valid_to):
        raise AuthorityBasisDenied("authority_basis validity window mismatch vs binding")
    if moment < _aware(live.valid_from) or moment >= _aware(live.valid_to):
        raise AuthorityBasisDenied("authority_basis validity window expired or not yet valid")

    live_digest = authority_basis_digest(
        authority_id=live.id,
        signer_id=live.signer_id,
        principal_id=binding.principal_id,
        role=live.role,
        tenant_id=live.tenant_id,
        organization_id=live.organization_id,
        valid_from=_aware(live.valid_from),
        valid_to=_aware(live.valid_to),
        version=binding.version,
    )
    if live_digest != binding.digest:
        raise AuthorityBasisDenied("authority_basis digest mismatch vs binding")
    return binding


def seed_target_object_versions(session: Session) -> None:
    fixtures = (
        (
            TENANT_A,
            ORG_A,
            EVENT_A,
            TARGET_A,
            TARGET_REF_ISSUER_A,
            TARGET_REF_ENTITY_TYPE,
            TARGET_REF_LOCAL_A,
            TARGET_VERSION_A,
        ),
        (
            TENANT_B,
            ORG_B,
            EVENT_B,
            TARGET_B,
            TARGET_REF_ISSUER_B,
            TARGET_REF_ENTITY_TYPE,
            TARGET_REF_LOCAL_B,
            TARGET_VERSION_B,
        ),
    )
    for (
        tenant_id,
        organization_id,
        event_id,
        ref,
        issuer,
        entity_type,
        local_id,
        version,
    ) in fixtures:
        existing = session.scalars(
            select(TargetObjectVersionRow).where(
                TargetObjectVersionRow.tenant_id == tenant_id,
                TargetObjectVersionRow.organization_id == organization_id,
                TargetObjectVersionRow.event_id == event_id,
                TargetObjectVersionRow.target_object_ref == ref,
            )
        ).first()
        if existing is None:
            session.add(
                TargetObjectVersionRow(
                    tenant_id=tenant_id,
                    organization_id=organization_id,
                    event_id=event_id,
                    target_object_ref=ref,
                    ref_issuer=issuer,
                    ref_entity_type=entity_type,
                    ref_local_id=local_id,
                    target_object_version=version,
                    synthetic_marker=SYNTHETIC_MARKER,
                    is_synthetic=True,
                )
            )
    session.flush()


def seed_authority_basis_bindings(session: Session) -> None:
    """Freeze exact AuthorityRegistryRow snapshots for A/B authority_basis_id."""
    specs = (
        (AUTHORITY_BASIS_A, TENANT_A, ORG_A, AUTHORITY_BASIS_VERSION_A),
        (AUTHORITY_BASIS_B, TENANT_B, ORG_B, AUTHORITY_BASIS_VERSION_B),
    )
    for basis_id, tenant_id, organization_id, version in specs:
        live = session.scalars(
            select(AuthorityRegistryRow).where(
                AuthorityRegistryRow.signer_id == basis_id,
                AuthorityRegistryRow.tenant_id == tenant_id,
                AuthorityRegistryRow.organization_id == organization_id,
            )
        ).first()
        if live is None:
            continue
        digest = authority_basis_digest(
            authority_id=live.id,
            signer_id=live.signer_id,
            principal_id=live.signer_id,
            role=live.role,
            tenant_id=live.tenant_id,
            organization_id=live.organization_id,
            valid_from=_aware(live.valid_from),
            valid_to=_aware(live.valid_to),
            version=version,
        )
        existing = session.get(AuthorityBasisBindingRow, basis_id)
        if existing is None:
            session.add(
                AuthorityBasisBindingRow(
                    authority_basis_id=basis_id,
                    authority_id=live.id,
                    signer_id=live.signer_id,
                    principal_id=live.signer_id,
                    role=live.role,
                    tenant_id=live.tenant_id,
                    organization_id=live.organization_id,
                    valid_from=_aware(live.valid_from),
                    valid_to=_aware(live.valid_to),
                    version=version,
                    digest=digest,
                    synthetic_marker=SYNTHETIC_MARKER,
                    is_synthetic=True,
                )
            )
    session.flush()


def _create_approval_request(
    session: Session,
    request: ApprovalRequest,
    *,
    scope: ServerScope,
    m02_org_ref: dict[str, str],
    now: datetime | None = None,
) -> ApprovalRequest:
    """Create a WAIT_OWNER request. Initiator is taken from ServerScope."""
    moment = now or _now()
    assert_initiator_role(scope)
    assert_scope_matches_request(
        scope,
        tenant_id=request.tenant_id,
        organization_id=request.organization_id,
        event_id=request.event_id,
    )
    assert_request_matches_link(
        session,
        tenant_id=request.tenant_id,
        organization_id=request.organization_id,
        event_id=request.event_id,
        m02_org_ref=m02_org_ref,
    )
    assert_target_object_bound(
        session,
        tenant_id=request.tenant_id,
        organization_id=request.organization_id,
        event_id=request.event_id,
        target_object_ref=request.target_object_ref,
        target_object_version=request.target_object_version,
    )
    assert_authority_basis_bound(
        session,
        authority_basis_id=request.authority_basis_id,
        tenant_id=request.tenant_id,
        organization_id=request.organization_id,
        now=moment,
    )
    if request.initiator_principal_id != scope.principal_id:
        from app.p1_03a_approval_gate.errors import SpoofedActorDenied

        raise SpoofedActorDenied("initiator_principal_id must match ServerScope")
    if request.status != STATE_WAIT_OWNER:
        from app.p1_03a_approval_gate.errors import InvalidStateTransition

        raise InvalidStateTransition("new requests must start in WAIT_OWNER")
    assert_not_expired(request.expires_at, now=moment)

    row = ApprovalRequestRow(
        approval_id=request.approval_id,
        tenant_id=request.tenant_id,
        organization_id=request.organization_id,
        event_id=request.event_id,
        action_type=request.action_type,
        target_object_ref=request.target_object_ref,
        target_object_version=request.target_object_version,
        artifact_sha256=request.artifact_sha256,
        payload_sha256=request.payload_sha256,
        legal_profile_id=request.legal_profile_id,
        legal_profile_version=request.legal_profile_version,
        authority_basis_id=request.authority_basis_id,
        expires_at=request.expires_at,
        initiator_principal_id=scope.principal_id,
        assigned_approver_principal_id=request.assigned_approver_principal_id,
        status=STATE_WAIT_OWNER,
        consumed=False,
        executed=False,
        revoked=False,
        synthetic_marker=SYNTHETIC_MARKER,
        is_synthetic=True,
        created_at=moment,
    )
    session.add(row)
    _audit(
        session,
        event_type="approval_created",
        tenant_id=row.tenant_id,
        organization_id=row.organization_id,
        approval_id=row.approval_id,
        detail_code="SYNTHETIC_EXECUTE_OK",
    )
    session.flush()
    return _row_to_request(row)


def _decide(
    session: Session,
    command: DecisionCommand | dict[str, Any],
    *,
    scope: ServerScope,
    client_actor_id: str | None = None,
    now: datetime | None = None,
) -> Decision:
    """Record a SIMULATED Owner decision. Actor comes only from ServerScope."""
    moment = now or _now()
    cmd = (
        command
        if isinstance(command, DecisionCommand)
        else DecisionCommand.model_validate(command)
    )
    assert_no_client_actor(client_actor_id)
    assert_simulated_mode(cmd.decision_mode)
    assert_decision_mode_allowed(cmd.decision_mode)

    row = get_approval_row(session, cmd.approval_id)
    assert_scope_matches_request(
        scope,
        tenant_id=row.tenant_id,
        organization_id=row.organization_id,
        event_id=row.event_id,
    )
    assert_not_expired(row.expires_at, now=moment)
    if row.revoked:
        from app.p1_03a_approval_gate.errors import ApprovalRevoked

        raise ApprovalRevoked("approval revoked")
    assert_transition(row.status, cmd.decision)
    assert_owner_can_decide(
        scope,
        initiator_principal_id=row.initiator_principal_id,
        assigned_approver_principal_id=row.assigned_approver_principal_id,
    )

    fingerprint = fingerprint_for_row(row)
    if cmd.expected_fingerprint != fingerprint:
        raise FingerprintMismatch("expected_fingerprint does not match live approval")
    decision = Decision(
        approval_id=row.approval_id,
        decision=cmd.decision,  # type: ignore[arg-type]
        decision_actor_id=scope.principal_id,
        decided_at=moment,
        expires_at=_aware(row.expires_at),
        decision_fingerprint=fingerprint,
        decision_mode=DECISION_MODE_SIMULATED,
        reason_code=cmd.reason_code,
    )
    session.add(
        DecisionRow(
            approval_id=decision.approval_id,
            decision=decision.decision,
            decision_actor_id=decision.decision_actor_id,
            decided_at=decision.decided_at,
            expires_at=decision.expires_at,
            decision_fingerprint=decision.decision_fingerprint,
            decision_mode=decision.decision_mode,
            reason_code=decision.reason_code,
            synthetic_marker=SYNTHETIC_MARKER,
            is_synthetic=True,
        )
    )
    session.flush()
    row.status = cmd.decision
    row.decision_fingerprint = fingerprint
    _audit(
        session,
        event_type="approval_decided",
        tenant_id=row.tenant_id,
        organization_id=row.organization_id,
        approval_id=row.approval_id,
        detail_code=cmd.reason_code,
    )
    session.flush()
    return decision


def _assert_decision_binding(
    session: Session,
    row: ApprovalRequestRow,
    *,
    recomputed_fingerprint: str,
) -> DecisionRow:
    decision = get_decision_row(session, row.approval_id)
    if decision is None:
        raise DecisionBindingDenied("immutable DecisionRow missing")
    if decision.decision != STATE_APPROVED:
        raise DecisionBindingDenied("DecisionRow is not APPROVED")
    if decision.decision_mode != DECISION_MODE_SIMULATED:
        raise DecisionBindingDenied("DecisionRow decision_mode is not SIMULATED")
    if decision.decision_actor_id != row.assigned_approver_principal_id:
        raise DecisionBindingDenied("DecisionRow actor does not match assigned approver")
    if decision.decision_fingerprint != recomputed_fingerprint:
        raise FingerprintMismatch("DecisionRow fingerprint mismatch")
    if canonical_expires_at(decision.expires_at) != canonical_expires_at(row.expires_at):
        raise DecisionBindingDenied("DecisionRow expires_at snapshot mismatch")
    if row.decision_fingerprint != decision.decision_fingerprint:
        raise FingerprintMismatch("approval fingerprint does not match DecisionRow")
    return decision


def _reverify_before_execute(
    session: Session,
    row: ApprovalRequestRow,
    *,
    scope: ServerScope,
    artifact_bytes: bytes | str,
    payload: Any,
    target_object_version: str,
    m02_org_ref: dict[str, str],
    now: datetime | None = None,
) -> str:
    """Re-verify principal, approval, consent, full legal registry, hashes, bindings."""
    moment = _aware(now or _now())

    assert_executor_role(scope)
    assert_scope_matches_request(
        scope,
        tenant_id=row.tenant_id,
        organization_id=row.organization_id,
        event_id=row.event_id,
    )
    assert_request_matches_link(
        session,
        tenant_id=row.tenant_id,
        organization_id=row.organization_id,
        event_id=row.event_id,
        m02_org_ref=m02_org_ref,
    )

    assert_approved_for_execute(
        status=row.status,
        consumed=row.consumed,
        revoked=row.revoked,
        expires_at=row.expires_at,
        now=moment,
    )

    assert_authority_basis_bound(
        session,
        authority_basis_id=row.authority_basis_id,
        tenant_id=row.tenant_id,
        organization_id=row.organization_id,
        now=moment,
    )

    profile_row = get_version_row(
        session, row.legal_profile_id, row.legal_profile_version
    )
    if profile_row is None:
        raise LegalProfileDenied("approved legal profile version not found")
    latest = get_latest_row(session, row.legal_profile_id)
    if latest is None:
        raise LegalProfileDenied("legal profile missing")
    if latest.version != row.legal_profile_version:
        raise LegalProfileDenied("legal profile version is no longer current")
    profile = _row_to_profile(latest)
    try:
        assert_profile_window_active(profile, now=moment)
    except P103Error as exc:
        raise LegalProfileDenied(str(exc)) from exc
    assert_profile_executable(profile, expected_version=row.legal_profile_version)
    legal_scope = to_legal_scope(scope)
    if profile.tenant_id != legal_scope.tenant_id or profile.organization_id != legal_scope.organization_id:
        raise LegalProfileDenied("legal profile scope mismatch")

    if profile_requires_consent(profile) or profile.processing_basis in CONSENT_REQUIRED_BASES:
        if not profile.consent_id or not profile.consent_version:
            raise ConsentDenied("consent required but missing on profile")
        try:
            consent = load_consent(
                session,
                consent_id=profile.consent_id,
                consent_version=profile.consent_version,
            )
            assert_authoritative_consent(profile, consent, now=moment)
        except P103Error as exc:
            raise ConsentDenied(str(exc)) from exc

    try:
        assert_registry_allows_profile(session, profile, now=moment)
    except (ExpiredAuthority, InactiveAuthority) as exc:
        raise AuthorityDenied(str(exc)) from exc
    except EntityLinkRejected as exc:
        message = str(exc)
        if "authority" in message or "signer" in message:
            raise AuthorityDenied(message) from exc
        raise LegalProfileDenied(message) from exc
    except EvidenceRejected as exc:
        raise LegalProfileDenied(str(exc)) from exc
    except P103Error as exc:
        raise LegalProfileDenied(str(exc)) from exc

    live_target = assert_target_object_bound(
        session,
        tenant_id=row.tenant_id,
        organization_id=row.organization_id,
        event_id=row.event_id,
        target_object_ref=row.target_object_ref,
        target_object_version=row.target_object_version,
    )
    if target_object_version != row.target_object_version or (
        target_object_version != live_target.target_object_version
    ):
        raise TargetVersionTampered(
            "target_object_version does not match approved/live record"
        )

    artifact_sha = sha256_hex(artifact_bytes)
    payload_sha = sha256_canonical(payload)
    if artifact_sha != row.artifact_sha256:
        raise ArtifactTampered("artifact_sha256 does not match approved record")
    if payload_sha != row.payload_sha256:
        raise PayloadTampered("payload_sha256 does not match approved record")

    recomputed = compute_decision_fingerprint(
        {
            **_fingerprint_record(row),
            "artifact_sha256": artifact_sha,
            "payload_sha256": payload_sha,
            "target_object_version": target_object_version,
        }
    )
    if not row.decision_fingerprint or recomputed != row.decision_fingerprint:
        raise FingerprintMismatch("decision_fingerprint mismatch")
    _assert_decision_binding(session, row, recomputed_fingerprint=recomputed)
    return recomputed


def _artifact_to_result(artifact: SyntheticArtifactRow, *, replayed: bool) -> ExecutionResult:
    return ExecutionResult(
        artifact_id=artifact.artifact_id,
        approval_id=artifact.approval_id,
        idempotency_key=artifact.idempotency_key,
        decision_fingerprint=artifact.decision_fingerprint,
        artifact_sha256=artifact.artifact_sha256,
        payload_sha256=artifact.payload_sha256,
        replayed=replayed,
    )


def _execute_approved_action(
    session: Session,
    approval_id: str,
    *,
    scope: ServerScope,
    idempotency_key: str,
    artifact_bytes: bytes | str,
    payload: Any,
    target_object_version: str,
    m02_org_ref: dict[str, str],
    fail_mid_execution: ExecutionFailHook | None = None,
    now: datetime | None = None,
) -> ExecutionResult:
    """First-time execute only. Never returns a stored artifact as a replay."""
    moment = now or _now()
    assert_idempotency_key(idempotency_key)

    row = get_approval_row(session, approval_id)
    fingerprint = _reverify_before_execute(
        session,
        row,
        scope=scope,
        artifact_bytes=artifact_bytes,
        payload=payload,
        target_object_version=target_object_version,
        m02_org_ref=m02_org_ref,
        now=moment,
    )

    existing_by_key = session.scalars(
        select(SyntheticArtifactRow).where(
            SyntheticArtifactRow.idempotency_key == idempotency_key
        )
    ).first()
    existing_by_approval = session.scalars(
        select(SyntheticArtifactRow).where(
            SyntheticArtifactRow.approval_id == approval_id
        )
    ).first()

    if existing_by_key is not None or existing_by_approval is not None or row.consumed:
        prior = existing_by_key or existing_by_approval
        if (
            prior is not None
            and prior.idempotency_key == idempotency_key
            and prior.decision_fingerprint == fingerprint
            and prior.approval_id == approval_id
        ):
            raise AlreadyExecutedUseReplay(
                "artifact already exists; use replay_live / read_execution_result"
            )
        raise IdempotencyConflict(
            "idempotency_key reuse with different payload/artifact or approval"
        )

    if row.executed:
        raise ConcurrentExecutionConflict("approval already consumed")

    artifact_id = f"p1-03a-artifact-{approval_id}"
    result_payload = {
        "kind": "SYNTHETIC_TRAINING_ARTIFACT",
        "approval_id": approval_id,
        "action_type": row.action_type,
        "target_object_ref": row.target_object_ref,
        "target_object_version": row.target_object_version,
        "synthetic_marker": SYNTHETIC_MARKER,
    }

    try:
        with session.begin_nested():
            artifact = SyntheticArtifactRow(
                artifact_id=artifact_id,
                approval_id=approval_id,
                idempotency_key=idempotency_key,
                tenant_id=row.tenant_id,
                organization_id=row.organization_id,
                event_id=row.event_id,
                action_type=row.action_type,
                target_object_ref=row.target_object_ref,
                target_object_version=row.target_object_version,
                artifact_sha256=row.artifact_sha256,
                payload_sha256=row.payload_sha256,
                decision_fingerprint=fingerprint,
                result_payload_json=json.dumps(result_payload, sort_keys=True),
                synthetic_marker=SYNTHETIC_MARKER,
                is_synthetic=True,
                created_at=moment,
            )
            session.add(artifact)
            session.flush()

            if fail_mid_execution is not None:
                fail_mid_execution()

            row.consumed = True
            row.executed = True
            row.idempotency_key = idempotency_key
            _audit(
                session,
                event_type="approval_executed",
                tenant_id=row.tenant_id,
                organization_id=row.organization_id,
                approval_id=row.approval_id,
                detail_code=REASON_EXECUTE_OK,
            )
            session.flush()
    except ExecutionAborted:
        raise
    except IntegrityError as exc:
        raise ConcurrentExecutionConflict(
            "concurrent execute on the same approval_id"
        ) from exc
    except OperationalError as exc:
        raise ConcurrentExecutionConflict(
            "concurrent execute serialization conflict"
        ) from exc

    stored = session.scalars(
        select(SyntheticArtifactRow).where(
            SyntheticArtifactRow.approval_id == approval_id
        )
    ).first()
    if stored is None:
        raise ExecutionAborted("execution produced no artifact")
    return _artifact_to_result(stored, replayed=False)


def _replay_execution_result(
    session: Session,
    approval_id: str,
    *,
    scope: ServerScope,
    idempotency_key: str,
    artifact_bytes: bytes | str,
    payload: Any,
    target_object_version: str,
    m02_org_ref: dict[str, str],
    now: datetime | None = None,
) -> ExecutionResult:
    """Read a previously stored execution result. Never creates artifacts."""
    moment = now or _now()
    assert_idempotency_key(idempotency_key)

    row = get_approval_row(session, approval_id)
    fingerprint = _reverify_before_execute(
        session,
        row,
        scope=scope,
        artifact_bytes=artifact_bytes,
        payload=payload,
        target_object_version=target_object_version,
        m02_org_ref=m02_org_ref,
        now=moment,
    )

    prior = session.scalars(
        select(SyntheticArtifactRow).where(
            SyntheticArtifactRow.idempotency_key == idempotency_key,
            SyntheticArtifactRow.approval_id == approval_id,
        )
    ).first()
    if prior is None:
        raise ReplayNotAvailable("no stored execution result for replay")
    if (
        prior.decision_fingerprint != fingerprint
        or prior.artifact_sha256 != sha256_hex(artifact_bytes)
        or prior.payload_sha256 != sha256_canonical(payload)
    ):
        raise IdempotencyConflict(
            "replay payload/artifact or fingerprint does not match stored result"
        )
    return _artifact_to_result(prior, replayed=True)


def _revoke_approval(session: Session, approval_id: str, *, scope: ServerScope) -> None:
    row = get_approval_row(session, approval_id)
    assert_scope_matches_request(
        scope,
        tenant_id=row.tenant_id,
        organization_id=row.organization_id,
        event_id=row.event_id,
    )
    row.revoked = True
    session.flush()


def count_artifacts(session: Session, approval_id: str | None = None) -> int:
    stmt = select(SyntheticArtifactRow)
    if approval_id is not None:
        stmt = stmt.where(SyntheticArtifactRow.approval_id == approval_id)
    return len(list(session.scalars(stmt).all()))
