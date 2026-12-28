"""Self-contained #28↔#29 TypedRef link table + ServerScope from principal.

P1-03 Dot helpers (`build_server_scope_from_principal`, shared link table) land
on a parallel branch. This module duplicates the thin mapping so P1-03a tests
run standalone. Deduplicate after merge.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.m02_test.constants import (
    COLLIDING_LOCAL_ID,
    EVENT_ID as M02_EVENT_ID,
    ISSUER_A,
    ISSUER_B,
    TENANT_A as M02_TENANT_A,
    TENANT_B as M02_TENANT_B,
    USER_A_LOCAL_ID,
    USER_B_LOCAL_ID,
)
from app.m02_test.principal import SyntheticPrincipal
from app.m02_test.typed_ref import TypedRef, parse_typed_ref
from app.p1_03_legal_profile.schemas import ServerScope as LegalServerScope
from app.p1_03a_approval_gate.constants import (
    AGENT_A,
    AGENT_B,
    EVENT_A,
    EVENT_B,
    ORG_A,
    ORG_B,
    OWNER_A,
    OWNER_B,
    ROLE_AGENT,
    ROLE_OWNER,
    ROLE_VIEWER,
    SYNTHETIC_MARKER,
    TENANT_A,
    TENANT_B,
    VIEWER_A,
)
from app.p1_03a_approval_gate.errors import CrossContourLinkDenied
from app.p1_03a_approval_gate.models import CrossContourLinkRow
from app.p1_03a_approval_gate.schemas import ServerScope

# Explicit allowlisted mapping used to seed the link table.
CROSS_CONTOUR_LINKS: tuple[dict[str, Any], ...] = (
    {
        "m02_issuer": ISSUER_A,
        "m02_entity_type": "organization_id",
        "m02_local_id": COLLIDING_LOCAL_ID,
        "m02_tenant_id": M02_TENANT_A,
        "p103_tenant_id": TENANT_A,
        "p103_organization_id": ORG_A,
        "p103_event_id": EVENT_A,
        "principal_id": None,
        "principal_role": None,
    },
    {
        "m02_issuer": ISSUER_B,
        "m02_entity_type": "organization_id",
        "m02_local_id": COLLIDING_LOCAL_ID,
        "m02_tenant_id": M02_TENANT_B,
        "p103_tenant_id": TENANT_B,
        "p103_organization_id": ORG_B,
        "p103_event_id": EVENT_B,
        "principal_id": None,
        "principal_role": None,
    },
    {
        "m02_issuer": ISSUER_A,
        "m02_entity_type": "event_id",
        "m02_local_id": M02_EVENT_ID,
        "m02_tenant_id": M02_TENANT_A,
        "p103_tenant_id": TENANT_A,
        "p103_organization_id": ORG_A,
        "p103_event_id": EVENT_A,
        "principal_id": None,
        "principal_role": None,
    },
    {
        "m02_issuer": ISSUER_B,
        "m02_entity_type": "event_id",
        "m02_local_id": "m02-test-evt-other",
        "m02_tenant_id": M02_TENANT_B,
        "p103_tenant_id": TENANT_B,
        "p103_organization_id": ORG_B,
        "p103_event_id": EVENT_B,
        "principal_id": None,
        "principal_role": None,
    },
    {
        "m02_issuer": ISSUER_A,
        "m02_entity_type": "user_id",
        "m02_local_id": USER_A_LOCAL_ID,
        "m02_tenant_id": M02_TENANT_A,
        "p103_tenant_id": TENANT_A,
        "p103_organization_id": ORG_A,
        "p103_event_id": EVENT_A,
        "principal_id": OWNER_A,
        "principal_role": ROLE_OWNER,
    },
    {
        "m02_issuer": ISSUER_A,
        "m02_entity_type": "user_id",
        "m02_local_id": "u-a-agent-0001",
        "m02_tenant_id": M02_TENANT_A,
        "p103_tenant_id": TENANT_A,
        "p103_organization_id": ORG_A,
        "p103_event_id": EVENT_A,
        "principal_id": AGENT_A,
        "principal_role": ROLE_AGENT,
    },
    {
        "m02_issuer": ISSUER_A,
        "m02_entity_type": "user_id",
        "m02_local_id": "u-a-viewer-0001",
        "m02_tenant_id": M02_TENANT_A,
        "p103_tenant_id": TENANT_A,
        "p103_organization_id": ORG_A,
        "p103_event_id": EVENT_A,
        "principal_id": VIEWER_A,
        "principal_role": ROLE_VIEWER,
    },
    {
        "m02_issuer": ISSUER_B,
        "m02_entity_type": "user_id",
        "m02_local_id": USER_B_LOCAL_ID,
        "m02_tenant_id": M02_TENANT_B,
        "p103_tenant_id": TENANT_B,
        "p103_organization_id": ORG_B,
        "p103_event_id": EVENT_B,
        "principal_id": OWNER_B,
        "principal_role": ROLE_OWNER,
    },
    {
        "m02_issuer": ISSUER_B,
        "m02_entity_type": "user_id",
        "m02_local_id": "u-b-agent-0001",
        "m02_tenant_id": M02_TENANT_B,
        "p103_tenant_id": TENANT_B,
        "p103_organization_id": ORG_B,
        "p103_event_id": EVENT_B,
        "principal_id": AGENT_B,
        "principal_role": ROLE_AGENT,
    },
)


def seed_cross_contour_links(session: Session) -> None:
    """Idempotent seed of the thin TypedRef ↔ p1_03 mapping."""
    for item in CROSS_CONTOUR_LINKS:
        existing = session.scalars(
            select(CrossContourLinkRow).where(
                CrossContourLinkRow.m02_issuer == item["m02_issuer"],
                CrossContourLinkRow.m02_entity_type == item["m02_entity_type"],
                CrossContourLinkRow.m02_local_id == item["m02_local_id"],
                CrossContourLinkRow.m02_tenant_id == item["m02_tenant_id"],
            )
        ).first()
        if existing is None:
            session.add(
                CrossContourLinkRow(
                    **item,
                    synthetic_marker=SYNTHETIC_MARKER,
                    is_synthetic=True,
                )
            )
    session.flush()


def lookup_link(
    session: Session,
    *,
    issuer: str,
    entity_type: str,
    local_id: str,
    tenant_id: str,
) -> CrossContourLinkRow:
    row = session.scalars(
        select(CrossContourLinkRow).where(
            CrossContourLinkRow.m02_issuer == issuer,
            CrossContourLinkRow.m02_entity_type == entity_type,
            CrossContourLinkRow.m02_local_id == local_id,
            CrossContourLinkRow.m02_tenant_id == tenant_id,
        )
    ).first()
    if row is None:
        raise CrossContourLinkDenied(
            "no #28↔#29 TypedRef link for "
            f"{issuer}/{entity_type}/{local_id}@{tenant_id}"
        )
    return row


def resolve_typed_ref(session: Session, payload: Any) -> CrossContourLinkRow:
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
) -> CrossContourLinkRow:
    link = resolve_typed_ref(session, m02_org_ref)
    if (
        link.p103_tenant_id != tenant_id
        or link.p103_organization_id != organization_id
        or link.p103_event_id != event_id
    ):
        raise CrossContourLinkDenied(
            "ApprovalRequest tenant/org/event do not match TypedRef link"
        )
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
        actor_link.p103_tenant_id != org_link.p103_tenant_id
        or actor_link.p103_organization_id != org_link.p103_organization_id
    ):
        raise CrossContourLinkDenied("principal actor/org TypedRef links diverge")
    if not actor_link.principal_id or not actor_link.principal_role:
        raise CrossContourLinkDenied("actor TypedRef is not bound to a gate principal")
    return ServerScope(
        principal_id=actor_link.principal_id,
        role=actor_link.principal_role,  # type: ignore[arg-type]
        tenant_id=actor_link.p103_tenant_id,
        organization_id=actor_link.p103_organization_id,
        event_id=actor_link.p103_event_id,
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


def assert_scope_matches_request(scope: ServerScope, *, tenant_id: str, organization_id: str, event_id: str) -> None:
    if scope.tenant_id != tenant_id:
        from app.p1_03a_approval_gate.errors import CrossTenantDenied

        raise CrossTenantDenied("foreign tenant denied")
    if scope.organization_id != organization_id:
        from app.p1_03a_approval_gate.errors import CrossOrgDenied

        raise CrossOrgDenied("foreign organization denied")
    if scope.event_id != event_id:
        raise CrossContourLinkDenied("event_id mismatch vs ServerScope")
