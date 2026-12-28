"""Server-side authorization for the isolated M02-TEST contour (P1-02).

Deltas:
- Resource bound to organization; membership checked against resource owner org.
- Query resources only within principal tenant; uniform external denial.
- resolve_mapping authority must match explicit scope resource (not resource=None).
- Default-deny for unrecognized actions.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.m02_test.constants import ISSUER_A, RESOLVE_MAPPING_SCOPE_LOCAL_ID, TENANT_A
from app.m02_test.models import AuthorityRow, EventRoleRow, MembershipRow, ResourceRow
from app.m02_test.principal import SyntheticPrincipal
from app.m02_test.typed_ref import BareIdError, TypedRef, parse_typed_ref, reject_bare_id

# Action → roles that are allowed to perform it (not merely "any role exists").
ACTION_ALLOWED_ROLES: dict[str, frozenset[str]] = {
    "read_resource": frozenset({"organizer", "judge", "operator", "viewer"}),
    "resolve_mapping": frozenset({"organizer", "operator"}),
    "read_person": frozenset({"organizer", "operator"}),
    "manage_event": frozenset({"organizer"}),
    # P1-03a ApprovalRequest gate (isolated; not mounted on main).
    "p1_03a_create": frozenset({"organizer", "operator"}),
    "p1_03a_decide": frozenset({"organizer"}),
    "p1_03a_execute": frozenset({"organizer", "operator"}),
    "p1_03a_replay": frozenset({"organizer", "operator"}),
    "p1_03a_revoke": frozenset({"organizer"}),
}

KNOWN_ACTIONS = frozenset(ACTION_ALLOWED_ROLES.keys())

# Uniform external denial — no existence oracle for foreign/missing resources.
UNIFORM_ACCESS_DENIED_CODE = "access_denied"
UNIFORM_ACCESS_DENIED_MESSAGE = "access denied"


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
    except Exception as exc:
        raise AuthzDenied("invalid_typed_ref", str(exc)) from exc


def assert_issuer_tenant_present(actor: TypedRef) -> None:
    if not actor.issuer or not actor.tenant_id:
        raise AuthzDenied(
            "issuer_tenant_required",
            "issuer and tenant_id are required",
        )


def resolve_mapping_scope_ref(*, issuer: str, tenant_id: str) -> TypedRef:
    """Explicit authority resource scope required for resolve_mapping."""
    return TypedRef(
        issuer=issuer,
        entity_type="document_id",
        local_id=RESOLVE_MAPPING_SCOPE_LOCAL_ID,
        tenant_id=tenant_id,
    )


def find_active_membership(
    session: Session,
    actor: TypedRef,
    *,
    organization_tenant_id: str,
    organization_issuer: str | None = None,
    organization_local_id: str | None = None,
    at: datetime | None = None,
) -> MembershipRow:
    """Require active membership bound to the specific org (when provided)."""
    moment = _now(at)
    q = session.query(MembershipRow).filter(
        MembershipRow.actor_issuer == actor.issuer,
        MembershipRow.actor_entity_type == actor.entity_type,
        MembershipRow.actor_local_id == actor.normalized_local_id(),
        MembershipRow.actor_tenant_id == actor.tenant_id,
        MembershipRow.tenant_id == organization_tenant_id,
    )
    if organization_issuer is not None:
        q = q.filter(MembershipRow.organization_issuer == organization_issuer)
    if organization_local_id is not None:
        q = q.filter(MembershipRow.organization_local_id == str(organization_local_id))
    if organization_tenant_id is not None:
        q = q.filter(MembershipRow.organization_tenant_id == organization_tenant_id)

    rows = q.all()
    if not rows:
        raise AuthzDenied("membership_missing", "no membership for actor in organization/tenant")

    for row in rows:
        if row.status == "revoked":
            continue
        if row.status != "active":
            continue
        if not _in_window(row.valid_from, row.valid_to, moment):
            continue
        return row

    statuses = {r.status for r in rows}
    if statuses == {"revoked"} or ("revoked" in statuses and all(r.status == "revoked" for r in rows)):
        raise AuthzDenied("membership_revoked", "membership is revoked")
    if all(r.status != "active" for r in rows):
        raise AuthzDenied("membership_inactive", "membership is not active")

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
    action: str | None = None,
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

    allowed_roles = ACTION_ALLOWED_ROLES.get(action) if action else None

    for row in matching:
        if not _in_window(row.valid_from, row.valid_to, moment):
            continue
        if allowed_roles is not None and row.role not in allowed_roles:
            continue
        return row

    if allowed_roles is not None:
        in_window = [r for r in matching if _in_window(r.valid_from, r.valid_to, moment)]
        if in_window and all(r.role not in allowed_roles for r in in_window):
            raise AuthzDenied(
                "event_role_not_allowed",
                f"event role not allowed for action {action}",
            )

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
    require_basis: bool = True,
    require_explicit_resource_scope: bool = False,
    at: datetime | None = None,
) -> AuthorityRow:
    # Default-deny unrecognized actions.
    if action not in KNOWN_ACTIONS:
        raise AuthzDenied("action_unknown", f"unrecognized action denied by default: {action}")

    if require_explicit_resource_scope and resource is None:
        raise AuthzDenied(
            "authority_scope_required",
            "explicit authority resource scope is required",
        )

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
        if require_basis and (not row.basis or not str(row.basis).strip()):
            continue

        if require_explicit_resource_scope or resource is not None:
            # Must match the provided resource/scope exactly.
            # Document-scoped rows must NOT act as global when resource=None.
            if resource is None or row.resource_local_id is None:
                continue
            if not (
                row.resource_issuer == resource.issuer
                and row.resource_entity_type == resource.entity_type
                and row.resource_local_id == resource.normalized_local_id()
                and row.resource_tenant_id == resource.tenant_id
            ):
                continue
        else:
            # Unscoped lookup: only authorities with no resource binding.
            if row.resource_local_id is not None:
                continue
        candidates.append(row)

    if not candidates:
        if require_basis and rows and all(not (r.basis and str(r.basis).strip()) for r in rows):
            raise AuthzDenied("authority_basis_missing", "authority basis/ground is required")
        raise AuthzDenied(
            "authority_resource_mismatch",
            f"no authority for action {action} on this resource/scope",
        )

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


def _coerce_resource_ref(resource_ref: TypedRef | dict[str, Any] | None) -> TypedRef:
    if resource_ref is None:
        raise AuthzDenied(UNIFORM_ACCESS_DENIED_CODE, UNIFORM_ACCESS_DENIED_MESSAGE)
    if isinstance(resource_ref, TypedRef):
        return resource_ref
    try:
        return parse_typed_ref(resource_ref)
    except BareIdError as exc:
        raise AuthzDenied("invalid_typed_ref", str(exc)) from exc
    except Exception as exc:
        raise AuthzDenied("invalid_typed_ref", str(exc)) from exc


def authorize_resource_read(
    session: Session,
    *,
    actor: TypedRef | None = None,
    actor_payload: Any = None,
    principal: SyntheticPrincipal | None = None,
    resource_ref: TypedRef | dict[str, Any],
    resource_tenant_hint: str | None = None,
    event_id: str | None = None,
    organization_issuer: str | None = None,
    organization_local_id: str | None = None,
    at: datetime | None = None,
) -> ResourceRow:
    """Full server-side check for reading a synthetic resource.

    Lookup requires the full TypedRef (issuer + entity_type + local_id + tenant_id).
    Resources are queried strictly within the actor/principal tenant.
    Missing, colliding-issuer, and foreign-tenant resources share the same
    external denial. Membership is checked against the **resource owning organization**.
    """
    if principal is not None:
        actor_ref = principal.actor
    elif actor is not None:
        actor_ref = actor
    elif actor_payload is not None:
        actor_ref = require_typed_actor(actor_payload)
        if isinstance(actor_payload, dict) and set(actor_payload.keys()) <= {
            "local_id",
            "user_id",
            "id",
        }:
            raise AuthzDenied("shared_id_no_access", "shared/common ID alone grants no access")
    else:
        raise AuthzDenied("unauthenticated", "actor/principal required")

    assert_issuer_tenant_present(actor_ref)
    ref = _coerce_resource_ref(resource_ref)

    # Ref tenant or hint that points outside principal tenant → uniform denial.
    if ref.tenant_id != actor_ref.tenant_id:
        raise AuthzDenied(UNIFORM_ACCESS_DENIED_CODE, UNIFORM_ACCESS_DENIED_MESSAGE)
    if resource_tenant_hint is not None and (
        resource_tenant_hint != actor_ref.tenant_id or resource_tenant_hint != ref.tenant_id
    ):
        raise AuthzDenied(UNIFORM_ACCESS_DENIED_CODE, UNIFORM_ACCESS_DENIED_MESSAGE)

    # Query ONLY by full TypedRef within principal tenant — never reveal foreign existence.
    resource = (
        session.query(ResourceRow)
        .filter(
            ResourceRow.issuer == ref.issuer,
            ResourceRow.entity_type == ref.entity_type,
            ResourceRow.local_id == ref.normalized_local_id(),
            ResourceRow.tenant_id == actor_ref.tenant_id,
        )
        .one_or_none()
    )
    if resource is None:
        raise AuthzDenied(UNIFORM_ACCESS_DENIED_CODE, UNIFORM_ACCESS_DENIED_MESSAGE)

    # Membership against the resource's owning organization (not principal's default org).
    owning_issuer = resource.organization_issuer
    owning_local_id = resource.organization_local_id
    find_active_membership(
        session,
        actor_ref,
        organization_tenant_id=resource.tenant_id,
        organization_issuer=owning_issuer,
        organization_local_id=owning_local_id,
        at=at,
    )

    resource_event = resource.event_id
    if event_id is not None and event_id != resource_event:
        raise AuthzDenied(
            "event_id_mismatch",
            "client event_id does not match the protected resource event",
        )

    find_event_role(
        session,
        actor_ref,
        event_id=resource_event,
        tenant_id=resource.tenant_id,
        action="read_resource",
        at=at,
    )

    matched_ref = TypedRef(
        issuer=resource.issuer,
        entity_type=resource.entity_type,
        local_id=resource.local_id,
        tenant_id=resource.tenant_id,
    )
    find_authority(
        session,
        actor_ref,
        action="read_resource",
        tenant_id=resource.tenant_id,
        resource=matched_ref,
        require_basis=True,
        require_explicit_resource_scope=True,
        at=at,
    )

    return resource


def authorize_resolve_mapping(
    session: Session,
    principal: SyntheticPrincipal,
    *,
    at: datetime | None = None,
) -> None:
    """Require membership + explicitly scoped resolve_mapping authority."""
    find_active_membership(
        session,
        principal.actor,
        organization_tenant_id=principal.tenant_id,
        organization_issuer=principal.organization_issuer,
        organization_local_id=principal.organization_local_id,
        at=at,
    )
    scope = resolve_mapping_scope_ref(
        issuer=principal.organization_issuer,
        tenant_id=principal.tenant_id,
    )
    find_authority(
        session,
        principal.actor,
        action="resolve_mapping",
        tenant_id=principal.tenant_id,
        resource=scope,
        require_basis=True,
        require_explicit_resource_scope=True,
        at=at,
    )


def shared_local_id_grants_no_access(session: Session, local_id: int | str) -> AuthzDecision:
    try:
        authorize_resource_read(
            session,
            actor_payload={"user_id": local_id},
            resource_ref=TypedRef(
                issuer=ISSUER_A,
                entity_type="document_id",
                local_id=str(local_id),
                tenant_id=TENANT_A,
            ),
        )
    except AuthzDenied as exc:
        return AuthzDecision(False, exc.code, exc.message)
    return AuthzDecision(True, "unexpected_allow", "should not allow")
