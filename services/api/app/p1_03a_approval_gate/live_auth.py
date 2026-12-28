"""Live M02 Bearer → Principal → ServerScope for the isolated P1-03a gate.

Public acceptance boundary for create / decide / execute / replay / revoke.
Every call resolves a real M02 session, re-checks live membership / event_role /
authority, builds ServerScope from the authoritative TypedRef link registry, and
runs legal + state mutation inside ONE controlled ``BEGIN IMMEDIATE`` transaction.
Client-supplied ServerScope and client ``replay`` flags are never accepted.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.m02_test.authz import (
    AuthzDenied,
    find_active_membership,
    find_authority,
    find_event_role,
)
from app.m02_test.constants import (
    COLLIDING_LOCAL_ID,
    CREDENTIAL_A,
    CREDENTIAL_A_AGENT,
    CREDENTIAL_A_VIEWER,
    CREDENTIAL_B,
    CREDENTIAL_B_AGENT,
    CREDENTIAL_B_VIEWER,
    EVENT_ID as M02_EVENT_A,
    ISSUER_A,
    ISSUER_B,
    OTHER_EVENT_ID as M02_EVENT_B,
    TENANT_A as M02_TENANT_A,
    TENANT_B as M02_TENANT_B,
    USER_A_AGENT_LOCAL_ID,
    USER_A_LOCAL_ID,
    USER_A_VIEWER_LOCAL_ID,
    USER_B_AGENT_LOCAL_ID,
    USER_B_LOCAL_ID,
    USER_B_VIEWER_LOCAL_ID,
)
from app.m02_test.models import (
    AuthorityRow,
    EventRoleRow,
    MembershipRow,
    SyntheticAccountRow,
    TenantRow,
)
from app.m02_test.principal import (
    SessionStore,
    SyntheticPrincipal,
    issue_principal_session,
)
from app.m02_test.seed import seed_m02_test_contour, user_ref
from app.p1_03a_approval_gate.constants import (
    GATE_ACTION_CREATE,
    GATE_ACTION_DECIDE,
    GATE_ACTION_EXECUTE,
    GATE_ACTION_REPLAY,
    GATE_ACTION_REVOKE,
    M02_ROLE_AGENT,
    M02_ROLE_OWNER,
    M02_ROLE_VIEWER,
)
from app.p1_03a_approval_gate.cross_contour import (
    build_server_scope_from_principal,
    lookup_event_link_for_scope,
)
from app.p1_03a_approval_gate.errors import LiveAuthDenied
from app.p1_03a_approval_gate.schemas import ServerScope
from app.p1_03a_approval_gate.store import (
    _WRITE_LOCK,
    _create_approval_request,
    _decide,
    _execute_approved_action,
    _replay_execution_result,
    _revoke_approval,
    begin_controlled_transaction,
    complete_controlled_transaction,
)

GATE_M02_ACTORS: tuple[dict[str, str], ...] = (
    {
        "issuer": ISSUER_A,
        "tenant_id": M02_TENANT_A,
        "local_id": USER_A_LOCAL_ID,
        "credential": CREDENTIAL_A,
        "role": M02_ROLE_OWNER,
        "event_id": M02_EVENT_A,
        "org_local_id": str(COLLIDING_LOCAL_ID),
    },
    {
        "issuer": ISSUER_A,
        "tenant_id": M02_TENANT_A,
        "local_id": USER_A_AGENT_LOCAL_ID,
        "credential": CREDENTIAL_A_AGENT,
        "role": M02_ROLE_AGENT,
        "event_id": M02_EVENT_A,
        "org_local_id": str(COLLIDING_LOCAL_ID),
    },
    {
        "issuer": ISSUER_A,
        "tenant_id": M02_TENANT_A,
        "local_id": USER_A_VIEWER_LOCAL_ID,
        "credential": CREDENTIAL_A_VIEWER,
        "role": M02_ROLE_VIEWER,
        "event_id": M02_EVENT_A,
        "org_local_id": str(COLLIDING_LOCAL_ID),
    },
    {
        "issuer": ISSUER_B,
        "tenant_id": M02_TENANT_B,
        "local_id": USER_B_LOCAL_ID,
        "credential": CREDENTIAL_B,
        "role": M02_ROLE_OWNER,
        "event_id": M02_EVENT_B,
        "org_local_id": str(COLLIDING_LOCAL_ID),
    },
    {
        "issuer": ISSUER_B,
        "tenant_id": M02_TENANT_B,
        "local_id": USER_B_AGENT_LOCAL_ID,
        "credential": CREDENTIAL_B_AGENT,
        "role": M02_ROLE_AGENT,
        "event_id": M02_EVENT_B,
        "org_local_id": str(COLLIDING_LOCAL_ID),
    },
    {
        "issuer": ISSUER_B,
        "tenant_id": M02_TENANT_B,
        "local_id": USER_B_VIEWER_LOCAL_ID,
        "credential": CREDENTIAL_B_VIEWER,
        "role": M02_ROLE_VIEWER,
        "event_id": M02_EVENT_B,
        "org_local_id": str(COLLIDING_LOCAL_ID),
    },
)

_GATE_ACTIONS_BY_ROLE = {
    M02_ROLE_OWNER: (
        GATE_ACTION_CREATE,
        GATE_ACTION_DECIDE,
        GATE_ACTION_EXECUTE,
        GATE_ACTION_REPLAY,
        GATE_ACTION_REVOKE,
    ),
    M02_ROLE_AGENT: (
        GATE_ACTION_CREATE,
        GATE_ACTION_EXECUTE,
        GATE_ACTION_REPLAY,
    ),
    M02_ROLE_VIEWER: (),
}

__all__ = [
    "actor_payload_for",
    "create_approval_live",
    "credential_for",
    "decide_live",
    "execute_live",
    "issue_gate_bearer",
    "replay_live",
    "resolve_live_principal",
    "resolve_live_scope",
    "revoke_live",
    "revoke_m02_authority",
    "revoke_m02_event_role",
    "revoke_m02_membership",
    "seed_m02_gate_contour",
]


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def seed_m02_gate_contour(session: Session, *, now: datetime | None = None) -> None:
    """Seed base M02 contour plus P1-03a owner/agent/viewer actors for A and B."""
    moment = now or _utcnow()
    if session.get(TenantRow, M02_TENANT_A) is None:
        seed_m02_test_contour(session, now=moment)
    past = moment - timedelta(days=30)
    future = moment + timedelta(days=365)

    for item in GATE_M02_ACTORS:
        actor = user_ref(item["issuer"], item["tenant_id"], item["local_id"])
        account = (
            session.query(SyntheticAccountRow)
            .filter(
                SyntheticAccountRow.actor_issuer == actor.issuer,
                SyntheticAccountRow.actor_entity_type == actor.entity_type,
                SyntheticAccountRow.actor_local_id == actor.normalized_local_id(),
                SyntheticAccountRow.actor_tenant_id == actor.tenant_id,
            )
            .one_or_none()
        )
        if account is None:
            session.add(
                SyntheticAccountRow(
                    actor_issuer=actor.issuer,
                    actor_entity_type=actor.entity_type,
                    actor_local_id=actor.normalized_local_id(),
                    actor_tenant_id=actor.tenant_id,
                    credential=item["credential"],
                )
            )
        membership = (
            session.query(MembershipRow)
            .filter(
                MembershipRow.actor_issuer == actor.issuer,
                MembershipRow.actor_local_id == actor.normalized_local_id(),
                MembershipRow.actor_tenant_id == actor.tenant_id,
                MembershipRow.organization_local_id == item["org_local_id"],
                MembershipRow.status == "active",
            )
            .first()
        )
        if membership is None:
            session.add(
                MembershipRow(
                    actor_issuer=actor.issuer,
                    actor_entity_type=actor.entity_type,
                    actor_local_id=actor.normalized_local_id(),
                    actor_tenant_id=actor.tenant_id,
                    organization_issuer=item["issuer"],
                    organization_local_id=item["org_local_id"],
                    organization_tenant_id=item["tenant_id"],
                    tenant_id=item["tenant_id"],
                    status="active",
                    valid_from=past,
                    valid_to=future,
                )
            )
        role_row = (
            session.query(EventRoleRow)
            .filter(
                EventRoleRow.actor_issuer == actor.issuer,
                EventRoleRow.actor_local_id == actor.normalized_local_id(),
                EventRoleRow.actor_tenant_id == actor.tenant_id,
                EventRoleRow.event_id == item["event_id"],
                EventRoleRow.role == item["role"],
            )
            .first()
        )
        if role_row is None:
            session.add(
                EventRoleRow(
                    actor_issuer=actor.issuer,
                    actor_entity_type=actor.entity_type,
                    actor_local_id=actor.normalized_local_id(),
                    actor_tenant_id=actor.tenant_id,
                    event_id=item["event_id"],
                    role=item["role"],
                    tenant_id=item["tenant_id"],
                    valid_from=past,
                    valid_to=future,
                )
            )
        for action in _GATE_ACTIONS_BY_ROLE[item["role"]]:
            existing_auth = (
                session.query(AuthorityRow)
                .filter(
                    AuthorityRow.actor_issuer == actor.issuer,
                    AuthorityRow.actor_local_id == actor.normalized_local_id(),
                    AuthorityRow.actor_tenant_id == actor.tenant_id,
                    AuthorityRow.action == action,
                    AuthorityRow.tenant_id == item["tenant_id"],
                )
                .first()
            )
            if existing_auth is None:
                session.add(
                    AuthorityRow(
                        actor_issuer=actor.issuer,
                        actor_entity_type=actor.entity_type,
                        actor_local_id=actor.normalized_local_id(),
                        actor_tenant_id=actor.tenant_id,
                        action=action,
                        basis="p1-03a-policy:gate-action",
                        tenant_id=item["tenant_id"],
                        resource_issuer=None,
                        resource_entity_type=None,
                        resource_local_id=None,
                        resource_tenant_id=None,
                        valid_from=past,
                        valid_to=future,
                    )
                )
    session.flush()


def actor_payload_for(*, tenant: str, role: str) -> dict[str, str]:
    mapping = {
        ("A", "owner"): (ISSUER_A, M02_TENANT_A, USER_A_LOCAL_ID),
        ("A", "agent"): (ISSUER_A, M02_TENANT_A, USER_A_AGENT_LOCAL_ID),
        ("A", "viewer"): (ISSUER_A, M02_TENANT_A, USER_A_VIEWER_LOCAL_ID),
        ("B", "owner"): (ISSUER_B, M02_TENANT_B, USER_B_LOCAL_ID),
        ("B", "agent"): (ISSUER_B, M02_TENANT_B, USER_B_AGENT_LOCAL_ID),
        ("B", "viewer"): (ISSUER_B, M02_TENANT_B, USER_B_VIEWER_LOCAL_ID),
    }
    issuer, tenant_id, local_id = mapping[(tenant, role)]
    return user_ref(issuer, tenant_id, local_id).as_dict()


def credential_for(*, tenant: str, role: str) -> str:
    mapping = {
        ("A", "owner"): CREDENTIAL_A,
        ("A", "agent"): CREDENTIAL_A_AGENT,
        ("A", "viewer"): CREDENTIAL_A_VIEWER,
        ("B", "owner"): CREDENTIAL_B,
        ("B", "agent"): CREDENTIAL_B_AGENT,
        ("B", "viewer"): CREDENTIAL_B_VIEWER,
    }
    return mapping[(tenant, role)]


def issue_gate_bearer(
    session: Session,
    store: SessionStore,
    *,
    tenant: str,
    role: str,
) -> str:
    token, _principal = issue_principal_session(
        session,
        store,
        actor_payload=actor_payload_for(tenant=tenant, role=role),
        credential=credential_for(tenant=tenant, role=role),
    )
    return token


def resolve_live_principal(store: SessionStore, bearer: str) -> SyntheticPrincipal:
    if not bearer:
        raise LiveAuthDenied("Bearer token required")
    principal = store.get(bearer)
    if principal is None:
        raise LiveAuthDenied("unknown, expired, or revoked M02 session")
    return principal


def _m02_event_id_for_principal(principal: SyntheticPrincipal) -> str:
    if principal.tenant_id == M02_TENANT_A:
        return M02_EVENT_A
    if principal.tenant_id == M02_TENANT_B:
        return M02_EVENT_B
    raise LiveAuthDenied("principal tenant is not an allowlisted M02 tenant")


def resolve_live_scope(
    session: Session,
    store: SessionStore,
    bearer: str,
    *,
    action: str,
    now: datetime | None = None,
) -> ServerScope:
    """Bearer → live M02 principal → membership/role/authority → ServerScope."""
    principal = resolve_live_principal(store, bearer)
    try:
        find_active_membership(
            session,
            principal.actor,
            organization_tenant_id=principal.tenant_id,
            organization_issuer=principal.organization_issuer,
            organization_local_id=principal.organization_local_id,
            at=now,
        )
        m02_event_id = _m02_event_id_for_principal(principal)
        find_event_role(
            session,
            principal.actor,
            event_id=m02_event_id,
            tenant_id=principal.tenant_id,
            action=action,
            at=now,
        )
        find_authority(
            session,
            principal.actor,
            action=action,
            tenant_id=principal.tenant_id,
            resource=None,
            require_basis=True,
            at=now,
        )
    except AuthzDenied as exc:
        raise LiveAuthDenied(exc.message) from exc

    scope = build_server_scope_from_principal(session, principal)
    lookup_event_link_for_scope(
        session,
        m02_issuer=principal.actor.issuer,
        m02_tenant_id=principal.tenant_id,
        p1_03_event_id=scope.event_id,
        m02_event_local_id=m02_event_id,
    )
    if scope.m02_actor_local_id != principal.actor.normalized_local_id():
        raise LiveAuthDenied("live principal actor does not match TypedRef link")
    return scope


def _run_in_controlled_tx(session: Session, fn):
    """live_auth + legal + mutation in one BEGIN IMMEDIATE; always commit/rollback."""
    with _WRITE_LOCK:
        begin_controlled_transaction(session)
        try:
            result = fn()
            complete_controlled_transaction(session, commit=True)
            return result
        except Exception:
            complete_controlled_transaction(session, commit=False)
            raise


def create_approval_live(
    session: Session,
    store: SessionStore,
    bearer: str,
    request: Any,
    *,
    m02_org_ref: dict[str, str],
    now: datetime | None = None,
):
    def _body():
        scope = resolve_live_scope(
            session, store, bearer, action=GATE_ACTION_CREATE, now=now
        )
        return _create_approval_request(
            session, request, scope=scope, m02_org_ref=m02_org_ref, now=now
        )

    return _run_in_controlled_tx(session, _body)


def decide_live(
    session: Session,
    store: SessionStore,
    bearer: str,
    command: Any,
    *,
    client_actor_id: str | None = None,
    now: datetime | None = None,
):
    def _body():
        scope = resolve_live_scope(
            session, store, bearer, action=GATE_ACTION_DECIDE, now=now
        )
        return _decide(
            session, command, scope=scope, client_actor_id=client_actor_id, now=now
        )

    return _run_in_controlled_tx(session, _body)


def execute_live(
    session: Session,
    store: SessionStore,
    bearer: str,
    approval_id: str,
    *,
    idempotency_key: str,
    artifact_bytes: bytes | str,
    payload: Any,
    target_object_version: str,
    m02_org_ref: dict[str, str],
    fail_mid_execution=None,
    now: datetime | None = None,
):
    """First-time execute. Requires GATE_ACTION_EXECUTE. No client replay flag."""

    def _body():
        scope = resolve_live_scope(
            session, store, bearer, action=GATE_ACTION_EXECUTE, now=now
        )
        return _execute_approved_action(
            session,
            approval_id,
            scope=scope,
            idempotency_key=idempotency_key,
            artifact_bytes=artifact_bytes,
            payload=payload,
            target_object_version=target_object_version,
            m02_org_ref=m02_org_ref,
            fail_mid_execution=fail_mid_execution,
            now=now,
        )

    return _run_in_controlled_tx(session, _body)


def replay_live(
    session: Session,
    store: SessionStore,
    bearer: str,
    approval_id: str,
    *,
    idempotency_key: str,
    artifact_bytes: bytes | str,
    payload: Any,
    target_object_version: str,
    m02_org_ref: dict[str, str],
    now: datetime | None = None,
):
    """Read stored execution result. Requires GATE_ACTION_REPLAY independently."""

    def _body():
        scope = resolve_live_scope(
            session, store, bearer, action=GATE_ACTION_REPLAY, now=now
        )
        return _replay_execution_result(
            session,
            approval_id,
            scope=scope,
            idempotency_key=idempotency_key,
            artifact_bytes=artifact_bytes,
            payload=payload,
            target_object_version=target_object_version,
            m02_org_ref=m02_org_ref,
            now=now,
        )

    return _run_in_controlled_tx(session, _body)


def revoke_live(
    session: Session,
    store: SessionStore,
    bearer: str,
    approval_id: str,
    *,
    now: datetime | None = None,
) -> None:
    def _body():
        scope = resolve_live_scope(
            session, store, bearer, action=GATE_ACTION_REVOKE, now=now
        )
        _revoke_approval(session, approval_id, scope=scope)
        return None

    _run_in_controlled_tx(session, _body)


def revoke_m02_membership(session: Session, *, tenant: str, role: str) -> None:
    from app.m02_test.typed_ref import parse_typed_ref

    ref = parse_typed_ref(actor_payload_for(tenant=tenant, role=role))
    rows = (
        session.query(MembershipRow)
        .filter(
            MembershipRow.actor_issuer == ref.issuer,
            MembershipRow.actor_local_id == ref.normalized_local_id(),
            MembershipRow.actor_tenant_id == ref.tenant_id,
        )
        .all()
    )
    for row in rows:
        row.status = "revoked"
    session.flush()


def revoke_m02_event_role(session: Session, *, tenant: str, role: str) -> None:
    from app.m02_test.typed_ref import parse_typed_ref

    ref = parse_typed_ref(actor_payload_for(tenant=tenant, role=role))
    rows = (
        session.query(EventRoleRow)
        .filter(
            EventRoleRow.actor_issuer == ref.issuer,
            EventRoleRow.actor_local_id == ref.normalized_local_id(),
            EventRoleRow.actor_tenant_id == ref.tenant_id,
        )
        .all()
    )
    past = _utcnow() - timedelta(seconds=1)
    for row in rows:
        row.valid_to = past
    session.flush()


def revoke_m02_authority(session: Session, *, tenant: str, role: str, action: str) -> None:
    from app.m02_test.typed_ref import parse_typed_ref

    ref = parse_typed_ref(actor_payload_for(tenant=tenant, role=role))
    rows = (
        session.query(AuthorityRow)
        .filter(
            AuthorityRow.actor_issuer == ref.issuer,
            AuthorityRow.actor_local_id == ref.normalized_local_id(),
            AuthorityRow.actor_tenant_id == ref.tenant_id,
            AuthorityRow.action == action,
        )
        .all()
    )
    past = _utcnow() - timedelta(seconds=1)
    for row in rows:
        row.valid_to = past
    session.flush()
