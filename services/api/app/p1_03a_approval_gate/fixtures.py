"""Builders for synthetic P1-03a principals, scopes, and approval requests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.m02_test.constants import (
    COLLIDING_LOCAL_ID,
    ISSUER_A,
    ISSUER_B,
    TENANT_A as M02_TENANT_A,
    TENANT_B as M02_TENANT_B,
    USER_A_AGENT_LOCAL_ID,
    USER_A_LOCAL_ID,
    USER_A_VIEWER_LOCAL_ID,
    USER_B_AGENT_LOCAL_ID,
    USER_B_LOCAL_ID,
)
from app.m02_test.principal import SessionStore, SyntheticPrincipal
from app.m02_test.typed_ref import TypedRef
from app.p1_03_legal_profile.fixtures import (
    make_consent,
    make_fully_active_synthetic_profile,
    prepare_session as prepare_p103_session,
    scope_a as p103_scope_a,
)
from app.p1_03_legal_profile.constants import LEGAL_ENTITY_A
from app.p1_03_legal_profile.models import AuthorityRegistryRow
from app.p1_03_legal_profile.store import commit_profile, store_consent
from app.p1_03a_approval_gate.constants import (
    ACTION_GENERATE,
    ACTIVE_STATUS,
    AGENT_A,
    AGENT_B,
    APPROVAL_A_ID,
    AUTHORITY_BASIS_A,
    AUTHORITY_BASIS_A2,
    DECISION_MODE_SIMULATED,
    EVENT_A,
    EVENT_B,
    LEGAL_PROFILE_A,
    LEGAL_PROFILE_VERSION_A,
    ORG_A,
    ORG_B,
    OWNER_A,
    OWNER_B,
    REASON_OWNER_APPROVE,
    REASON_OWNER_REJECT,
    REASON_OWNER_REWORK,
    SYNTHETIC_MARKER,
    TARGET_A,
    TARGET_VERSION_A,
    TENANT_A,
    TENANT_B,
    VIEWER_A,
)
from app.p1_03a_approval_gate.cross_contour import build_server_scope_from_principal
from app.p1_03a_approval_gate.fingerprint import sha256_canonical, sha256_hex
from app.p1_03a_approval_gate.live_auth import seed_m02_gate_contour
from app.p1_03a_approval_gate.schemas import ApprovalRequest, ServerScope
from app.p1_03a_approval_gate.store import (
    build_authority_basis_binding,
    fingerprint_for_row,
    get_approval_row,
    read_only_scope,
    seed_authority_basis_bindings,
    seed_target_object_versions,
)

SYNTHETIC_ARTIFACT_BYTES = b"SYNTHETIC_TRAINING_ARTIFACT_V1"
SYNTHETIC_PAYLOAD = {
    "kind": "SYNTHETIC_TRAINING_PAYLOAD",
    "note": "SYNTHETIC_NO_PII",
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def m02_org_ref_a() -> dict[str, str]:
    return {
        "issuer": ISSUER_A,
        "entity_type": "organization_id",
        "local_id": COLLIDING_LOCAL_ID,
        "tenant_id": M02_TENANT_A,
    }


def m02_org_ref_b() -> dict[str, str]:
    return {
        "issuer": ISSUER_B,
        "entity_type": "organization_id",
        "local_id": COLLIDING_LOCAL_ID,
        "tenant_id": M02_TENANT_B,
    }


def principal_owner_a() -> SyntheticPrincipal:
    return SyntheticPrincipal(
        actor=TypedRef(
            issuer=ISSUER_A,
            entity_type="user_id",
            local_id=USER_A_LOCAL_ID,
            tenant_id=M02_TENANT_A,
        ),
        tenant_id=M02_TENANT_A,
        organization_issuer=ISSUER_A,
        organization_local_id=COLLIDING_LOCAL_ID,
    )


def principal_agent_a() -> SyntheticPrincipal:
    return SyntheticPrincipal(
        actor=TypedRef(
            issuer=ISSUER_A,
            entity_type="user_id",
            local_id=USER_A_AGENT_LOCAL_ID,
            tenant_id=M02_TENANT_A,
        ),
        tenant_id=M02_TENANT_A,
        organization_issuer=ISSUER_A,
        organization_local_id=COLLIDING_LOCAL_ID,
    )


def principal_viewer_a() -> SyntheticPrincipal:
    return SyntheticPrincipal(
        actor=TypedRef(
            issuer=ISSUER_A,
            entity_type="user_id",
            local_id=USER_A_VIEWER_LOCAL_ID,
            tenant_id=M02_TENANT_A,
        ),
        tenant_id=M02_TENANT_A,
        organization_issuer=ISSUER_A,
        organization_local_id=COLLIDING_LOCAL_ID,
    )


def principal_owner_b() -> SyntheticPrincipal:
    return SyntheticPrincipal(
        actor=TypedRef(
            issuer=ISSUER_B,
            entity_type="user_id",
            local_id=USER_B_LOCAL_ID,
            tenant_id=M02_TENANT_B,
        ),
        tenant_id=M02_TENANT_B,
        organization_issuer=ISSUER_B,
        organization_local_id=COLLIDING_LOCAL_ID,
    )


def principal_agent_b() -> SyntheticPrincipal:
    return SyntheticPrincipal(
        actor=TypedRef(
            issuer=ISSUER_B,
            entity_type="user_id",
            local_id=USER_B_AGENT_LOCAL_ID,
            tenant_id=M02_TENANT_B,
        ),
        tenant_id=M02_TENANT_B,
        organization_issuer=ISSUER_B,
        organization_local_id=COLLIDING_LOCAL_ID,
    )


def scope_owner_a(session: Session) -> ServerScope:
    return build_server_scope_from_principal(session, principal_owner_a())


def scope_agent_a(session: Session) -> ServerScope:
    return build_server_scope_from_principal(session, principal_agent_a())


def scope_viewer_a(session: Session) -> ServerScope:
    return build_server_scope_from_principal(session, principal_viewer_a())


def scope_owner_b(session: Session) -> ServerScope:
    return build_server_scope_from_principal(session, principal_owner_b())


def scope_agent_b(session: Session) -> ServerScope:
    return build_server_scope_from_principal(session, principal_agent_b())


def artifact_sha() -> str:
    return sha256_hex(SYNTHETIC_ARTIFACT_BYTES)


def payload_sha(payload: dict[str, Any] | None = None) -> str:
    return sha256_canonical(payload if payload is not None else SYNTHETIC_PAYLOAD)


def make_approval_request(**overrides: Any) -> ApprovalRequest:
    now = _utcnow()
    base: dict[str, Any] = {
        "approval_id": APPROVAL_A_ID,
        "tenant_id": TENANT_A,
        "organization_id": ORG_A,
        "event_id": EVENT_A,
        "action_type": ACTION_GENERATE,
        "target_object_ref": TARGET_A,
        "target_object_version": TARGET_VERSION_A,
        "artifact_sha256": artifact_sha(),
        "payload_sha256": payload_sha(),
        "legal_profile_id": LEGAL_PROFILE_A,
        "legal_profile_version": LEGAL_PROFILE_VERSION_A,
        "authority_basis_id": AUTHORITY_BASIS_A,
        "expires_at": now + timedelta(hours=2),
        "initiator_principal_id": AGENT_A,
        "assigned_approver_principal_id": OWNER_A,
        "status": "WAIT_OWNER",
    }
    base.update(overrides)
    return ApprovalRequest.model_validate(base)


def simulated_approve_command(
    session: Session,
    approval_id: str = APPROVAL_A_ID,
    *,
    decision: str = "APPROVED",
    reason_code: str = REASON_OWNER_APPROVE,
) -> dict[str, str]:
    with read_only_scope(session):
        fingerprint = fingerprint_for_row(get_approval_row(session, approval_id))
    return {
        "approval_id": approval_id,
        "decision": decision,
        "decision_mode": DECISION_MODE_SIMULATED,
        "reason_code": reason_code,
        "expected_fingerprint": fingerprint,
    }


def simulated_reject_command(session: Session, approval_id: str = APPROVAL_A_ID) -> dict[str, str]:
    return simulated_approve_command(
        session,
        approval_id,
        decision="REJECTED",
        reason_code=REASON_OWNER_REJECT,
    )


def simulated_rework_command(session: Session, approval_id: str = APPROVAL_A_ID) -> dict[str, str]:
    return simulated_approve_command(
        session,
        approval_id,
        decision="REWORK",
        reason_code=REASON_OWNER_REWORK,
    )


def new_session_store() -> SessionStore:
    return SessionStore()


def prepare_gate_session(session: Session) -> None:
    """Seed M02 + P1-03 + P1-03a contours on a shared memory session."""
    seed_m02_gate_contour(session)
    prepare_p103_session(session)
    seed_target_object_versions(session)
    seed_authority_basis_bindings(session)
    profile = make_fully_active_synthetic_profile()
    commit_profile(session, profile, scope=p103_scope_a())
    store_consent(session, make_consent(status="SYNTHETIC_ACTIVE"))
    session.flush()


def seed_same_contour_foreign_authority(session: Session) -> None:
    """Fully valid second signer in tenant A / org A that did NOT sign profile A."""
    now = _utcnow()
    live = AuthorityRegistryRow(
        signer_id=AUTHORITY_BASIS_A2,
        role="SYNTHETIC_LEGAL_SIGNER",
        organization_id=ORG_A,
        legal_entity_id=LEGAL_ENTITY_A,
        tenant_id=TENANT_A,
        status=ACTIVE_STATUS,
        valid_from=now - timedelta(days=30),
        valid_to=now + timedelta(days=365),
        synthetic_marker=SYNTHETIC_MARKER,
        is_synthetic=True,
    )
    session.add(live)
    session.flush()
    session.add(build_authority_basis_binding(live, action_type=ACTION_GENERATE, version=1))
    session.flush()


# Re-export IDs used by tests.
__all__ = [
    "AGENT_A",
    "AGENT_B",
    "EVENT_A",
    "EVENT_B",
    "ORG_A",
    "ORG_B",
    "OWNER_A",
    "OWNER_B",
    "TENANT_A",
    "TENANT_B",
    "VIEWER_A",
    "SYNTHETIC_ARTIFACT_BYTES",
    "SYNTHETIC_PAYLOAD",
]
