"""Seed synthetic Org A / Org B fixtures (public-repo safe, no PII)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.m02_test.constants import (
    COLLIDING_LOCAL_ID,
    EVENT_ID,
    ISSUER_A,
    ISSUER_B,
    ORG_A_NAME,
    ORG_B_NAME,
    OTHER_EVENT_ID,
    PERSON_CONFIRMED_LOCAL_ID,
    PERSON_PENDING_LOCAL_ID,
    RESOURCE_A_LOCAL_ID,
    RESOURCE_B_LOCAL_ID,
    TENANT_A,
    TENANT_B,
    USER_A_LOCAL_ID,
    USER_B_LOCAL_ID,
)
from app.m02_test.models import (
    AuthorityRow,
    EventRoleRow,
    IdMappingRow,
    MembershipRow,
    OrganizationRow,
    OrganizationTenantLinkRow,
    ResourceRow,
    TenantRow,
)
from app.m02_test.typed_ref import TypedRef


def org_ref(issuer: str, tenant_id: str) -> TypedRef:
    return TypedRef(
        issuer=issuer,
        entity_type="organization_id",
        local_id=COLLIDING_LOCAL_ID,
        tenant_id=tenant_id,
    )


def user_ref(issuer: str, tenant_id: str, local_id: str) -> TypedRef:
    return TypedRef(
        issuer=issuer,
        entity_type="user_id",
        local_id=local_id,
        tenant_id=tenant_id,
    )


def seed_m02_test_contour(session: Session, *, now: datetime | None = None) -> dict:
    """Populate both orgs with local_id=7 and tenant-isolated grants."""
    # Default to "now" so the standalone HTTP app stays valid under wall-clock.
    # Unit tests that need a frozen timeline pass ``now=`` explicitly.
    moment = now or datetime.now(timezone.utc)
    past = moment - timedelta(days=30)
    future = moment + timedelta(days=365)

    session.add_all(
        [
            TenantRow(tenant_id=TENANT_A, display_name="M02 Tenant Alpha"),
            TenantRow(tenant_id=TENANT_B, display_name="M02 Tenant Beta"),
            OrganizationRow(
                issuer=ISSUER_A,
                local_id=str(COLLIDING_LOCAL_ID),
                display_name=ORG_A_NAME,
            ),
            OrganizationRow(
                issuer=ISSUER_B,
                local_id=str(COLLIDING_LOCAL_ID),
                display_name=ORG_B_NAME,
            ),
            OrganizationTenantLinkRow(
                organization_issuer=ISSUER_A,
                organization_local_id=str(COLLIDING_LOCAL_ID),
                tenant_id=TENANT_A,
                relation="owns",
            ),
            OrganizationTenantLinkRow(
                organization_issuer=ISSUER_B,
                organization_local_id=str(COLLIDING_LOCAL_ID),
                tenant_id=TENANT_B,
                relation="owns",
            ),
        ]
    )

    # Org typed refs resolve to themselves (distinct despite same local_id).
    for issuer, tenant in ((ISSUER_A, TENANT_A), (ISSUER_B, TENANT_B)):
        session.add(
            IdMappingRow(
                issuer=issuer,
                entity_type="organization_id",
                local_id=str(COLLIDING_LOCAL_ID),
                tenant_id=tenant,
                target_issuer=issuer,
                target_entity_type="organization_id",
                target_local_id=str(COLLIDING_LOCAL_ID),
                target_tenant_id=tenant,
                link_status="confirmed",
                confirmed_by="m02-test-operator",
                confirmed_at=past,
            )
        )

    # Person mappings: pending vs confirmed (tenant A).
    session.add(
        IdMappingRow(
            issuer=ISSUER_A,
            entity_type="user_id",
            local_id="link-pending-user",
            tenant_id=TENANT_A,
            target_issuer=ISSUER_A,
            target_entity_type="person_id",
            target_local_id=PERSON_PENDING_LOCAL_ID,
            target_tenant_id=TENANT_A,
            link_status="pending",
            confirmed_by=None,
            confirmed_at=None,
        )
    )
    session.add(
        IdMappingRow(
            issuer=ISSUER_A,
            entity_type="user_id",
            local_id="link-confirmed-user",
            tenant_id=TENANT_A,
            target_issuer=ISSUER_A,
            target_entity_type="person_id",
            target_local_id=PERSON_CONFIRMED_LOCAL_ID,
            target_tenant_id=TENANT_A,
            link_status="confirmed",
            confirmed_by="m02-test-operator",
            confirmed_at=past,
        )
    )

    # Resources with colliding-looking ids are still tenant-scoped via TypedRef.
    session.add_all(
        [
            ResourceRow(
                issuer=ISSUER_A,
                entity_type="document_id",
                local_id=RESOURCE_A_LOCAL_ID,
                tenant_id=TENANT_A,
                title="Synthetic Doc Alpha",
                event_id=EVENT_ID,
            ),
            ResourceRow(
                issuer=ISSUER_B,
                entity_type="document_id",
                local_id=RESOURCE_B_LOCAL_ID,
                tenant_id=TENANT_B,
                title="Synthetic Doc Beta",
                event_id=EVENT_ID,
            ),
            # Same local_id string across tenants to prove collision safety.
            ResourceRow(
                issuer=ISSUER_A,
                entity_type="document_id",
                local_id="shared-local-7",
                tenant_id=TENANT_A,
                title="Alpha shared-local-7",
                event_id=EVENT_ID,
            ),
            ResourceRow(
                issuer=ISSUER_B,
                entity_type="document_id",
                local_id="shared-local-7",
                tenant_id=TENANT_B,
                title="Beta shared-local-7",
                event_id=EVENT_ID,
            ),
        ]
    )

    actor_a = user_ref(ISSUER_A, TENANT_A, USER_A_LOCAL_ID)
    actor_b = user_ref(ISSUER_B, TENANT_B, USER_B_LOCAL_ID)

    session.add_all(
        [
            MembershipRow(
                actor_issuer=actor_a.issuer,
                actor_entity_type=actor_a.entity_type,
                actor_local_id=actor_a.normalized_local_id(),
                actor_tenant_id=actor_a.tenant_id,
                organization_issuer=ISSUER_A,
                organization_local_id=str(COLLIDING_LOCAL_ID),
                organization_tenant_id=TENANT_A,
                tenant_id=TENANT_A,
                status="active",
                valid_from=past,
                valid_to=future,
            ),
            MembershipRow(
                actor_issuer=actor_b.issuer,
                actor_entity_type=actor_b.entity_type,
                actor_local_id=actor_b.normalized_local_id(),
                actor_tenant_id=actor_b.tenant_id,
                organization_issuer=ISSUER_B,
                organization_local_id=str(COLLIDING_LOCAL_ID),
                organization_tenant_id=TENANT_B,
                tenant_id=TENANT_B,
                status="active",
                valid_from=past,
                valid_to=future,
            ),
            EventRoleRow(
                actor_issuer=actor_a.issuer,
                actor_entity_type=actor_a.entity_type,
                actor_local_id=actor_a.normalized_local_id(),
                actor_tenant_id=actor_a.tenant_id,
                event_id=EVENT_ID,
                role="organizer",
                tenant_id=TENANT_A,
                valid_from=past,
                valid_to=future,
            ),
            EventRoleRow(
                actor_issuer=actor_b.issuer,
                actor_entity_type=actor_b.entity_type,
                actor_local_id=actor_b.normalized_local_id(),
                actor_tenant_id=actor_b.tenant_id,
                event_id=EVENT_ID,
                role="organizer",
                tenant_id=TENANT_B,
                valid_from=past,
                valid_to=future,
            ),
            AuthorityRow(
                actor_issuer=actor_a.issuer,
                actor_entity_type=actor_a.entity_type,
                actor_local_id=actor_a.normalized_local_id(),
                actor_tenant_id=actor_a.tenant_id,
                action="read_resource",
                basis="m02-test-policy:org-member-read",
                tenant_id=TENANT_A,
                resource_issuer=ISSUER_A,
                resource_entity_type="document_id",
                resource_local_id=RESOURCE_A_LOCAL_ID,
                resource_tenant_id=TENANT_A,
                valid_from=past,
                valid_to=future,
            ),
            AuthorityRow(
                actor_issuer=actor_a.issuer,
                actor_entity_type=actor_a.entity_type,
                actor_local_id=actor_a.normalized_local_id(),
                actor_tenant_id=actor_a.tenant_id,
                action="read_resource",
                basis="m02-test-policy:org-member-read",
                tenant_id=TENANT_A,
                resource_issuer=ISSUER_A,
                resource_entity_type="document_id",
                resource_local_id="shared-local-7",
                resource_tenant_id=TENANT_A,
                valid_from=past,
                valid_to=future,
            ),
            AuthorityRow(
                actor_issuer=actor_b.issuer,
                actor_entity_type=actor_b.entity_type,
                actor_local_id=actor_b.normalized_local_id(),
                actor_tenant_id=actor_b.tenant_id,
                action="read_resource",
                basis="m02-test-policy:org-member-read",
                tenant_id=TENANT_B,
                resource_issuer=ISSUER_B,
                resource_entity_type="document_id",
                resource_local_id=RESOURCE_B_LOCAL_ID,
                resource_tenant_id=TENANT_B,
                valid_from=past,
                valid_to=future,
            ),
            AuthorityRow(
                actor_issuer=actor_a.issuer,
                actor_entity_type=actor_a.entity_type,
                actor_local_id=actor_a.normalized_local_id(),
                actor_tenant_id=actor_a.tenant_id,
                action="resolve_mapping",
                basis="m02-test-policy:mapping-resolve",
                tenant_id=TENANT_A,
                valid_from=past,
                valid_to=future,
            ),
            AuthorityRow(
                actor_issuer=actor_b.issuer,
                actor_entity_type=actor_b.entity_type,
                actor_local_id=actor_b.normalized_local_id(),
                actor_tenant_id=actor_b.tenant_id,
                action="resolve_mapping",
                basis="m02-test-policy:mapping-resolve",
                tenant_id=TENANT_B,
                valid_from=past,
                valid_to=future,
            ),
            AuthorityRow(
                actor_issuer=actor_b.issuer,
                actor_entity_type=actor_b.entity_type,
                actor_local_id=actor_b.normalized_local_id(),
                actor_tenant_id=actor_b.tenant_id,
                action="read_resource",
                basis="m02-test-policy:org-member-read",
                tenant_id=TENANT_B,
                resource_issuer=ISSUER_B,
                resource_entity_type="document_id",
                resource_local_id="shared-local-7",
                resource_tenant_id=TENANT_B,
                valid_from=past,
                valid_to=future,
            ),
        ]
    )

    # Confirmed status WITHOUT evidence — must be rejected by resolution.
    session.add(
        IdMappingRow(
            issuer=ISSUER_A,
            entity_type="user_id",
            local_id="link-confirmed-no-evidence",
            tenant_id=TENANT_A,
            target_issuer=ISSUER_A,
            target_entity_type="person_id",
            target_local_id="person-no-evidence-001",
            target_tenant_id=TENANT_A,
            link_status="confirmed",
            confirmed_by=None,
            confirmed_at=None,
        )
    )

    # Revoked mapping (tenant A).
    session.add(
        IdMappingRow(
            issuer=ISSUER_A,
            entity_type="user_id",
            local_id="link-revoked-user",
            tenant_id=TENANT_A,
            target_issuer=ISSUER_A,
            target_entity_type="person_id",
            target_local_id="person-revoked-001",
            target_tenant_id=TENANT_A,
            link_status="revoked",
            confirmed_by="m02-test-operator",
            confirmed_at=past,
        )
    )

    session.flush()
    return {
        "now": moment,
        "org_a": org_ref(ISSUER_A, TENANT_A).as_dict(),
        "org_b": org_ref(ISSUER_B, TENANT_B).as_dict(),
        "actor_a": actor_a.as_dict(),
        "actor_b": actor_b.as_dict(),
        "event_id": EVENT_ID,
        "other_event_id": OTHER_EVENT_ID,
        "resource_a": RESOURCE_A_LOCAL_ID,
        "resource_b": RESOURCE_B_LOCAL_ID,
    }


def add_negative_membership(
    session: Session,
    *,
    actor: TypedRef,
    status: str = "revoked",
    valid_from: datetime | None = None,
    valid_to: datetime | None = None,
) -> MembershipRow:
    moment = datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc)
    row = MembershipRow(
        actor_issuer=actor.issuer,
        actor_entity_type=actor.entity_type,
        actor_local_id=actor.normalized_local_id(),
        actor_tenant_id=actor.tenant_id,
        organization_issuer=actor.issuer,
        organization_local_id=str(COLLIDING_LOCAL_ID),
        organization_tenant_id=actor.tenant_id,
        tenant_id=actor.tenant_id,
        status=status,
        valid_from=valid_from or (moment - timedelta(days=10)),
        valid_to=valid_to,
    )
    session.add(row)
    session.flush()
    return row


def add_event_role(
    session: Session,
    *,
    actor: TypedRef,
    event_id: str,
    role: str = "organizer",
    valid_from: datetime | None = None,
    valid_to: datetime | None = None,
) -> EventRoleRow:
    row = EventRoleRow(
        actor_issuer=actor.issuer,
        actor_entity_type=actor.entity_type,
        actor_local_id=actor.normalized_local_id(),
        actor_tenant_id=actor.tenant_id,
        event_id=event_id,
        role=role,
        tenant_id=actor.tenant_id,
        valid_from=valid_from,
        valid_to=valid_to,
    )
    session.add(row)
    session.flush()
    return row


def add_authority(
    session: Session,
    *,
    actor: TypedRef,
    action: str,
    basis: str,
    resource: TypedRef | None = None,
    valid_from: datetime | None = None,
    valid_to: datetime | None = None,
) -> AuthorityRow:
    moment = datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc)
    row = AuthorityRow(
        actor_issuer=actor.issuer,
        actor_entity_type=actor.entity_type,
        actor_local_id=actor.normalized_local_id(),
        actor_tenant_id=actor.tenant_id,
        action=action,
        basis=basis,
        tenant_id=actor.tenant_id,
        resource_issuer=resource.issuer if resource else None,
        resource_entity_type=resource.entity_type if resource else None,
        resource_local_id=resource.normalized_local_id() if resource else None,
        resource_tenant_id=resource.tenant_id if resource else None,
        valid_from=valid_from or (moment - timedelta(days=1)),
        valid_to=valid_to,
    )
    session.add(row)
    session.flush()
    return row
