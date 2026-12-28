"""Authoritative #28↔#29 TypedRef links for the P1-03a gate.

Reads **only** ``CrossContourTypedRefLinkRow`` from the P1-03 registry.
A local projection is not kept. Digests are verified against canonical fields.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.m02_test.principal import SyntheticPrincipal
from app.m02_test.typed_ref import TypedRef, parse_typed_ref
from app.p1_03_legal_profile.cross_contour import (
    assert_link_digest,
    compute_link_digest,
    lookup_cross_contour_link,
)
from app.p1_03_legal_profile.errors import CrossContourLinkRejected
from app.p1_03_legal_profile.models import CrossContourTypedRefLinkRow
from app.p1_03_legal_profile.schemas import ServerScope as LegalServerScope
from app.p1_03a_approval_gate.errors import CrossContourLinkDenied
from app.p1_03a_approval_gate.schemas import ServerScope


def _as_gate_error(exc: CrossContourLinkRejected) -> CrossContourLinkDenied:
    return CrossContourLinkDenied(str(exc))


def lookup_link(
    session: Session,
    *,
    issuer: str,
    entity_type: str,
    local_id: str,
    tenant_id: str,
) -> CrossContourTypedRefLinkRow:
    try:
        row = lookup_cross_contour_link(
            session,
            {
                "issuer": issuer,
                "entity_type": entity_type,
                "local_id": local_id,
                "tenant_id": tenant_id,
            },
        )
    except CrossContourLinkRejected as exc:
        raise _as_gate_error(exc) from exc
    if not row.link_digest:
        raise CrossContourLinkDenied("authoritative TypedRef link is missing link_digest")
    try:
        assert_link_digest(row)
    except CrossContourLinkRejected as exc:
        raise _as_gate_error(exc) from exc
    recomputed = compute_link_digest(
        {
            "m02_issuer": row.m02_issuer,
            "m02_entity_type": row.m02_entity_type,
            "m02_local_id": row.m02_local_id,
            "m02_tenant_id": row.m02_tenant_id,
            "p1_03_tenant_id": row.p1_03_tenant_id,
            "p1_03_organization_id": row.p1_03_organization_id,
            "p1_03_event_id": row.p1_03_event_id,
            "principal_id": row.principal_id,
            "principal_role": row.principal_role,
            "status": row.status,
        }
    )
    if recomputed != row.link_digest:
        raise CrossContourLinkDenied("authoritative TypedRef link_digest mismatch")
    return row


def resolve_typed_ref(session: Session, payload: Any) -> CrossContourTypedRefLinkRow:
    ref = payload if isinstance(payload, TypedRef) else parse_typed_ref(payload)
    return lookup_link(
        session,
        issuer=ref.issuer,
        entity_type=ref.entity_type,
        local_id=ref.normalized_local_id(),
        tenant_id=ref.tenant_id,
    )


def assert_request_matches_link(
    session: Session,
    *,
    tenant_id: str,
    organization_id: str,
    event_id: str,
    m02_org_ref: TypedRef | dict[str, str],
) -> CrossContourTypedRefLinkRow:
    link = resolve_typed_ref(session, m02_org_ref)
    if (
        link.p1_03_tenant_id != tenant_id
        or link.p1_03_organization_id != organization_id
        or link.p1_03_event_id != event_id
    ):
        raise CrossContourLinkDenied(
            "ApprovalRequest tenant/org/event do not match TypedRef link"
        )
    return link


def lookup_event_link_for_scope(
    session: Session,
    *,
    m02_issuer: str,
    m02_tenant_id: str,
    p1_03_event_id: str,
    m02_event_local_id: str,
) -> CrossContourTypedRefLinkRow:
    link = lookup_link(
        session,
        issuer=m02_issuer,
        entity_type="event_id",
        local_id=m02_event_local_id,
        tenant_id=m02_tenant_id,
    )
    if link.p1_03_event_id != p1_03_event_id:
        raise CrossContourLinkDenied("event TypedRef does not map to gate event_id")
    return link


def build_server_scope_from_principal(
    session: Session,
    principal: SyntheticPrincipal,
) -> ServerScope:
    """Map a verified m02 SyntheticPrincipal onto a P1-03a ServerScope."""
    actor_link = lookup_link(
        session,
        issuer=principal.actor.issuer,
        entity_type=principal.actor.entity_type,
        local_id=principal.actor.normalized_local_id(),
        tenant_id=principal.actor.tenant_id,
    )
    org_link = lookup_link(
        session,
        issuer=principal.organization_issuer,
        entity_type="organization_id",
        local_id=principal.organization_local_id,
        tenant_id=principal.tenant_id,
    )
    if (
        actor_link.p1_03_tenant_id != org_link.p1_03_tenant_id
        or actor_link.p1_03_organization_id != org_link.p1_03_organization_id
        or actor_link.p1_03_event_id != org_link.p1_03_event_id
    ):
        raise CrossContourLinkDenied("principal actor/org TypedRef links diverge")
    if not actor_link.principal_id or not actor_link.principal_role:
        raise CrossContourLinkDenied("actor TypedRef is not bound to a gate principal")
    if not actor_link.p1_03_event_id:
        raise CrossContourLinkDenied("actor TypedRef is not bound to a gate event")
    return ServerScope(
        principal_id=actor_link.principal_id,
        role=actor_link.principal_role,  # type: ignore[arg-type]
        tenant_id=actor_link.p1_03_tenant_id,
        organization_id=actor_link.p1_03_organization_id,
        event_id=actor_link.p1_03_event_id,
        m02_issuer=principal.actor.issuer,
        m02_tenant_id=principal.tenant_id,
        m02_organization_local_id=principal.organization_local_id,
        m02_actor_local_id=principal.actor.normalized_local_id(),
    )


def to_legal_scope(scope: ServerScope) -> LegalServerScope:
    return LegalServerScope(
        tenant_id=scope.tenant_id,
        organization_id=scope.organization_id,
    )


def assert_scope_matches_request(
    scope: ServerScope, *, tenant_id: str, organization_id: str, event_id: str
) -> None:
    if scope.tenant_id != tenant_id:
        from app.p1_03a_approval_gate.errors import CrossTenantDenied

        raise CrossTenantDenied("foreign tenant denied")
    if scope.organization_id != organization_id:
        from app.p1_03a_approval_gate.errors import CrossOrgDenied

        raise CrossOrgDenied("foreign organization denied")
    if scope.event_id != event_id:
        raise CrossContourLinkDenied("event_id mismatch vs ServerScope")
