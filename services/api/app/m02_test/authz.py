"""Server-side authorization for the isolated M02-TEST contour."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.m02_test.models import AuthorityRow, EventRoleRow, MembershipRow, ResourceRow
from app.m02_test.typed_ref import BareIdError, TypedRef, parse_typed_ref, reject_bare_id


class AuthzDenied(PermissionError):
    """Authorization failure (maps to HTTP 403 in the test app)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class AuthzDecision:
    allowed: bool
    code: str
    message: str


def _now(at: datetime | None = None) -> datetime:
    if at is not None:
        if at.tzinfo is None:
            return at.replace(tzinfo=timezone.utc)
        return at
    return datetime.now(timezone.utc)


def _in_window(valid_from: datetime | None, valid_to: datetime | None, at: datetime) -> bool:
    if valid_from is not None:
        vf = valid_from if valid_from.tzinfo else valid_from.replace(tzinfo=timezone.utc)
        if at < vf:
            return False
    if valid_to is not None:
        vt = valid_to if valid_to.tzinfo else valid_to.replace(tzinfo=timezone.utc)
        if at > vt:
            return False
    return True


def require_typed_actor(actor_payload: Any) -> TypedRef:
    try:
        reject_bare_id(actor_payload)
        return parse_typed_ref(actor_payload)
    except BareIdError as exc:
        raise AuthzDenied("bare_id_rejected", str(exc)) from exc
    except Exception as exc:  # pydantic ValidationError etc.
        raise AuthzDenied("invalid_typed_ref", str(exc)) from exc


def assert_tenant_match(actor: TypedRef, resource_tenant_id: str) -> None:
    if actor.tenant_id != resource_tenant_id:
        raise AuthzDenied(
            "cross_tenant_denied",
            "cross-tenant access denied: actor tenant does not own the resource",
        )


def assert_issuer_tenant_present(actor: TypedRef) -> None:
    if not actor.issuer or not actor.tenant_id:
        raise AuthzDenied(
            "issuer_tenant_required",
            "issuer and tenant_id are required",
        )


def find_active_membership(
    session: Session,
    actor: TypedRef,
    *,
    organization_tenant_id: str,
    at: datetime | None = None,
) -> MembershipRow:
    moment = _now(at)
    rows = (
        session.query(MembershipRow)
        .filter(
            MembershipRow.actor_issuer == actor.issuer,
            MembershipRow.actor_entity_type == actor.entity_type,
            MembershipRow.actor_local_id == actor.normalized_local_id(),
            MembershipRow.actor_tenant_id == actor.tenant_id,
            MembershipRow.tenant_id == organization_tenant_id,
        )
        .all()
    )
    if not rows:
        raise AuthzDenied("membership_missing", "no membership for actor in tenant")

    for row in rows:
        if row.status == "revoked":
            continue
        if row.status != "active":
            continue
        if not _in_window(row.valid_from, row.valid_to, moment):
            continue
        return row

    # Distinguish revoked / inactive / expired for clearer negatives.
    statuses = {r.status for r in rows}
    if statuses == {"revoked"} or "revoked" in statuses and all(
        r.status == "revoked" for r in rows
    ):
        raise AuthzDenied("membership_revoked", "membership is revoked")
    if all(r.status != "active" for r in rows):
        raise AuthzDenied("membership_inactive", "membership is not active")

    # Active but outside validity window.
    for row in rows:
        if row.status == "active":
            vf = row.valid_from if row.valid_from.tzinfo else row.valid_from.replace(
                tzinfo=timezone.utc
            )
            if moment < vf:
                raise AuthzDenied("authority_not_yet_valid", "membership not yet valid")
            if row.valid_to is not None:
                vt = row.valid_to if row.valid_to.tzinfo else row.valid_to.replace(
                    tzinfo=timezone.utc
                )
                if moment > vt:
                    raise AuthzDenied("authority_expired", "membership expired")

    raise AuthzDenied("membership_inactive", "no valid active membership")


def find_event_role(
    session: Session,
    actor: TypedRef,
    *,
    event_id: str,
    tenant_id: str,
    at: datetime | None = None,
) -> EventRoleRow:
    moment = _now(at)
    rows = (
        session.query(EventRoleRow)
        .filter(
            EventRoleRow.actor_issuer == actor.issuer,
            EventRoleRow.actor_entity_type == actor.entity_type,
            EventRoleRow.actor_local_id == actor.normalized_local_id(),
            EventRoleRow.actor_tenant_id == actor.tenant_id,
            EventRoleRow.tenant_id == tenant_id,
        )
        .all()
    )
    if not rows:
        raise AuthzDenied("event_role_missing", "no event role for actor")

    matching = [r for r in rows if r.event_id == event_id]
    if not matching:
        raise AuthzDenied(
            "event_role_wrong_event",
            "event role exists only for a different event",
        )

    for row in matching:
        if _in_window(row.valid_from, row.valid_to, moment):
            return row

    for row in matching:
        if row.valid_from is not None:
            vf = row.valid_from if row.valid_from.tzinfo else row.valid_from.replace(
                tzinfo=timezone.utc
            )
            if moment < vf:
                raise AuthzDenied("authority_not_yet_valid", "event role not yet valid")
        if row.valid_to is not None:
            vt = row.valid_to if row.valid_to.tzinfo else row.valid_to.replace(
                tzinfo=timezone.utc
            )
            if moment > vt:
                raise AuthzDenied("authority_expired", "event role expired")

    raise AuthzDenied("event_role_missing", "no valid event role")


def find_authority(
    session: Session,
    actor: TypedRef,
    *,
    action: str,
    tenant_id: str,
    resource: TypedRef | None = None,
    at: datetime | None = None,
) -> AuthorityRow:
    moment = _now(at)
    rows = (
        session.query(AuthorityRow)
        .filter(
            AuthorityRow.actor_issuer == actor.issuer,
            AuthorityRow.actor_entity_type == actor.entity_type,
            AuthorityRow.actor_local_id == actor.normalized_local_id(),
            AuthorityRow.actor_tenant_id == actor.tenant_id,
            AuthorityRow.action == action,
            AuthorityRow.tenant_id == tenant_id,
        )
        .all()
    )
    if not rows:
        raise AuthzDenied("authority_missing", f"no authority for action {action}")

    candidates: list[AuthorityRow] = []
    for row in rows:
        if resource is not None and row.resource_local_id is not None:
            if not (
                row.resource_issuer == resource.issuer
                and row.resource_entity_type == resource.entity_type
                and row.resource_local_id == resource.normalized_local_id()
                and row.resource_tenant_id == resource.tenant_id
            ):
                continue
        candidates.append(row)

    if not candidates:
        raise AuthzDenied("authority_missing", f"no authority for action {action}")

    for row in candidates:
        if _in_window(row.valid_from, row.valid_to, moment):
            return row

    for row in candidates:
        vf = row.valid_from if row.valid_from.tzinfo else row.valid_from.replace(
            tzinfo=timezone.utc
        )
        if moment < vf:
            raise AuthzDenied("authority_not_yet_valid", "authority not yet valid")
        if row.valid_to is not None:
            vt = row.valid_to if row.valid_to.tzinfo else row.valid_to.replace(
                tzinfo=timezone.utc
            )
            if moment > vt:
                raise AuthzDenied("authority_expired", "authority expired")

    raise AuthzDenied("authority_missing", "no valid authority")


def authorize_resource_read(
    session: Session,
    *,
    actor_payload: Any,
    resource_local_id: str,
    resource_tenant_hint: str | None = None,
    event_id: str | None = None,
    at: datetime | None = None,
) -> ResourceRow:
    """Full server-side check for reading a synthetic resource.

    Enforces: TypedRef completeness, tenant match, membership, event_role,
    and authority validity. A shared/common local_id alone grants NO access.
    """
    actor = require_typed_actor(actor_payload)
    assert_issuer_tenant_present(actor)

    # Common/bare local id alone — deliberately insufficient.
    if isinstance(actor_payload, dict) and set(actor_payload.keys()) <= {
        "local_id",
        "user_id",
        "id",
    }:
        raise AuthzDenied("shared_id_no_access", "shared/common ID alone grants no access")

    q = session.query(ResourceRow).filter(ResourceRow.local_id == str(resource_local_id))
    if resource_tenant_hint:
        q = q.filter(ResourceRow.tenant_id == resource_tenant_hint)
    resources = q.all()

    if not resources:
        raise AuthzDenied("resource_not_found", "resource not found in scope")

    # If multiple tenants share the same local_id, pick only actor's tenant.
    same_tenant = [r for r in resources if r.tenant_id == actor.tenant_id]
    if not same_tenant:
        raise AuthzDenied(
            "cross_tenant_denied",
            "cross-tenant access denied: resource belongs to another tenant",
        )
    resource = same_tenant[0]

    assert_tenant_match(actor, resource.tenant_id)

    # Issuer on resource must align with actor's org issuer for this contour.
    if actor.issuer != resource.issuer:
        raise AuthzDenied(
            "issuer_mismatch",
            "issuer mismatch between actor and resource",
        )

    find_active_membership(
        session,
        actor,
        organization_tenant_id=resource.tenant_id,
        at=at,
    )

    target_event = event_id or resource.event_id
    find_event_role(
        session,
        actor,
        event_id=target_event,
        tenant_id=resource.tenant_id,
        at=at,
    )

    resource_ref = TypedRef(
        issuer=resource.issuer,
        entity_type=resource.entity_type,
        local_id=resource.local_id,
        tenant_id=resource.tenant_id,
    )
    find_authority(
        session,
        actor,
        action="read_resource",
        tenant_id=resource.tenant_id,
        resource=resource_ref,
        at=at,
    )

    return resource


def shared_local_id_grants_no_access(session: Session, local_id: int | str) -> AuthzDecision:
    """Demonstrate that a bare/common local_id grants no access."""
    try:
        authorize_resource_read(
            session,
            actor_payload={"user_id": local_id},
            resource_local_id=str(local_id),
        )
    except AuthzDenied as exc:
        return AuthzDecision(False, exc.code, exc.message)
    return AuthzDecision(True, "unexpected_allow", "should not allow")
