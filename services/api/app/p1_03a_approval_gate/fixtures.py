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
    USER_A_LOCAL_ID,
    USER_B_LOCAL_ID,
)
from app.m02_test.principal import SyntheticPrincipal
from app.m02_test.typed_ref import TypedRef
from app.p1_03_legal_profile.fixtures import (
    make_consent,
    make_fully_active_synthetic_profile,
    prepare_session as prepare_p103_session,
    scope_a as p103_scope_a,
)
from app.p1_03_legal_profile.store import commit_profile, store_consent
from app.p1_03a_approval_gate.constants import (
    ACTION_GENERATE,
    AGENT_A,
    AGENT_B,
    APPROVAL_A_ID,
    AUTHORITY_BASIS_A,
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
    TARGET_A,
    TARGET_VERSION_A,
    TENANT_A,
    TENANT_B,
    VIEWER_A,
)
from app.p1_03a_approval_gate.cross_contour import (
    build_server_scope_from_principal,
    seed_cross_contour_links,
)
from app.p1_03a_approval_gate.fingerprint import sha256_canonical, sha256_hex
from app.p1_03a_approval_gate.schemas import ApprovalRequest, ServerScope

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
            local_id="u-a-agent-0001",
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
            local_id="u-a-viewer-0001",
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
            local_id="u-b-agent-0001",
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


def simulated_approve_command(approval_id: str = APPROVAL_A_ID) -> dict[str, str]:
    return {
        "approval_id": approval_id,
        "decision": "APPROVED",
        "decision_mode": DECISION_MODE_SIMULATED,
        "reason_code": REASON_OWNER_APPROVE,
    }


def prepare_gate_session(session: Session) -> None:
    """Seed cross-contour links + P1-03 registry/profile/consent on a shared session."""
    seed_cross_contour_links(session)
    prepare_p103_session(session)
    profile = make_fully_active_synthetic_profile()
    # Dot P1-03: commit boundary requires verified ServerScope.
    commit_profile(session, profile, scope=p103_scope_a())
    store_consent(session, make_consent(status="SYNTHETIC_ACTIVE"))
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
