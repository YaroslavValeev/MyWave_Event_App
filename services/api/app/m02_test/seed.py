"""Seed synthetic Org A / Org B fixtures (public-repo safe, no PII)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.m02_test.constants import (
    COLLIDING_LOCAL_ID,
    CREDENTIAL_A,
    CREDENTIAL_A2,
    CREDENTIAL_B,
    EVENT_ID,
    EVIDENCE_CONFIRMED_ID,
    EVIDENCE_REVOKED_ID,
    ISSUER_A,
    ISSUER_A2,
    ISSUER_ALT,
    ISSUER_B,
    ORG_A2_LOCAL_ID,
    ORG_A2_NAME,
    ORG_A_NAME,
    ORG_B_NAME,
    OTHER_EVENT_ID,
    PERSON_CONFIRMED_LOCAL_ID,
    PERSON_PENDING_LOCAL_ID,
    RESOLVE_MAPPING_SCOPE_LOCAL_ID,
    RESOURCE_A2_LOCAL_ID,
    RESOURCE_ALT_LOCAL_ID,
    RESOURCE_A_LOCAL_ID,
    RESOURCE_B_LOCAL_ID,
    TENANT_A,
    TENANT_B,
    USER_A2_LOCAL_ID,
    USER_A_LOCAL_ID,
    USER_B_LOCAL_ID,
)
from app.m02_test.models import (
    AuthorityRow,
    ConfirmationEvidenceRow,
    EntityRegistryRow,
    EventRoleRow,
    IdMappingRow,
    MembershipRow,
    OrganizationRow,
    OrganizationTenantLinkRow,
    ResourceRow,
    SyntheticAccountRow,
    TenantRow,
)
from app.m02_test.typed_ref import TypedRef


def org_ref(issuer: str, tenant_id: str, local_id: str = COLLIDING_LOCAL_ID) -> TypedRef:
    return TypedRef(
        issuer=issuer,
        entity_type="organization_id",
        local_id=local_id,
        tenant_id=tenant_id,
    )


def user_ref(issuer: str, tenant_id: str, local_id: str) -> TypedRef:
    return TypedRef(
        issuer=issuer,
        entity_type="user_id",
        local_id=local_id,
        tenant_id=tenant_id,
    )


def _resolve_scope(issuer: str, tenant_id: str) -> TypedRef:
    return TypedRef(
        issuer=issuer,
        entity_type="document_id",
        local_id=RESOLVE_MAPPING_SCOPE_LOCAL_ID,
        tenant_id=tenant_id,
    )


def _bound_evidence(
    *,
    evidence_id: str,
    mapping_id: str,
    issuer: str,
    entity_type: str,
    local_id: str,
    tenant_id: str,
    target_issuer: str,
    target_entity_type: str,
    target_local_id: str,
    target_tenant_id: str,
    issued_at: datetime,
    valid_to: datetime,
    status: str = "active",
) -> ConfirmationEvidenceRow:
    """Evidence row bound to one mapping_id and its source/target TypedRef pair."""
    return ConfirmationEvidenceRow(
        evidence_id=evidence_id,
        status=status,
        issued_at=issued_at,
        valid_to=valid_to,
        tenant_id=tenant_id,
        mapping_id=mapping_id,
        source_issuer=issuer,
        source_entity_type=entity_type,
        source_local_id=local_id,
        source_tenant_id=tenant_id,
        target_issuer=target_issuer,
        target_entity_type=target_entity_type,
        target_local_id=target_local_id,
        target_tenant_id=target_tenant_id,
    )


def seed_m02_test_contour(session: Session, *, now: datetime | None = None) -> dict:
    """Populate orgs with local_id='7', same-tenant Org A2, and tenant-isolated grants."""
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
                issuer=ISSUER_A2,
                local_id=ORG_A2_LOCAL_ID,
                display_name=ORG_A2_NAME,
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
                organization_issuer=ISSUER_A2,
                organization_local_id=ORG_A2_LOCAL_ID,
                tenant_id=TENANT_A,
                relation="owns",
            ),
            OrganizationTenantLinkRow(
                organization_issuer=ISSUER_B,
                organization_local_id=str(COLLIDING_LOCAL_ID),
                tenant_id=TENANT_B,
                relation="owns",
            ),
            _bound_evidence(
                evidence_id=EVIDENCE_CONFIRMED_ID,
                mapping_id="mapping-org-a",
                issuer=ISSUER_A,
                entity_type="organization_id",
                local_id=str(COLLIDING_LOCAL_ID),
                tenant_id=TENANT_A,
                target_issuer=ISSUER_A,
                target_entity_type="organization_id",
                target_local_id=str(COLLIDING_LOCAL_ID),
                target_tenant_id=TENANT_A,
                issued_at=past,
                valid_to=future,
            ),
            _bound_evidence(
                evidence_id="evidence-confirmed-b-001",
                mapping_id="mapping-org-b",
                issuer=ISSUER_B,
                entity_type="organization_id",
                local_id=str(COLLIDING_LOCAL_ID),
                tenant_id=TENANT_B,
                target_issuer=ISSUER_B,
                target_entity_type="organization_id",
                target_local_id=str(COLLIDING_LOCAL_ID),
                target_tenant_id=TENANT_B,
                issued_at=past,
                valid_to=future,
            ),
            _bound_evidence(
                evidence_id=EVIDENCE_REVOKED_ID,
                mapping_id="mapping-link-revoked-evidence",
                issuer=ISSUER_A,
                entity_type="user_id",
                local_id="link-revoked-evidence",
                tenant_id=TENANT_A,
                target_issuer=ISSUER_A,
                target_entity_type="person_id",
                target_local_id=PERSON_CONFIRMED_LOCAL_ID,
                target_tenant_id=TENANT_A,
                issued_at=past,
                valid_to=future,
                status="revoked",
            ),
        ]
    )

    # Org typed refs resolve to themselves. Each confirmed mapping has its own evidence.
    session.add(
        IdMappingRow(
            mapping_id="mapping-org-a",
            issuer=ISSUER_A,
            entity_type="organization_id",
            local_id=str(COLLIDING_LOCAL_ID),
            tenant_id=TENANT_A,
            target_issuer=ISSUER_A,
            target_entity_type="organization_id",
            target_local_id=str(COLLIDING_LOCAL_ID),
            target_tenant_id=TENANT_A,
            link_status="confirmed",
            confirmed_by="m02-test-operator",
            confirmed_at=past,
            confirmation_evidence_id=EVIDENCE_CONFIRMED_ID,
        )
    )
    session.add(
        IdMappingRow(
            mapping_id="mapping-org-b",
            issuer=ISSUER_B,
            entity_type="organization_id",
            local_id=str(COLLIDING_LOCAL_ID),
            tenant_id=TENANT_B,
            target_issuer=ISSUER_B,
            target_entity_type="organization_id",
            target_local_id=str(COLLIDING_LOCAL_ID),
            target_tenant_id=TENANT_B,
            link_status="confirmed",
            confirmed_by="m02-test-operator",
            confirmed_at=past,
            confirmation_evidence_id="evidence-confirmed-b-001",
        )
    )

    # Register org targets + person targets.
    session.add_all(
        [
            EntityRegistryRow(
                issuer=ISSUER_A,
                entity_type="organization_id",
                local_id=str(COLLIDING_LOCAL_ID),
                tenant_id=TENANT_A,
                status="active",
            ),
            EntityRegistryRow(
                issuer=ISSUER_B,
                entity_type="organization_id",
                local_id=str(COLLIDING_LOCAL_ID),
                tenant_id=TENANT_B,
                status="active",
            ),
            EntityRegistryRow(
                issuer=ISSUER_A,
                entity_type="person_id",
                local_id=PERSON_PENDING_LOCAL_ID,
                tenant_id=TENANT_A,
                status="active",
            ),
            EntityRegistryRow(
                issuer=ISSUER_A,
                entity_type="person_id",
                local_id=PERSON_CONFIRMED_LOCAL_ID,
                tenant_id=TENANT_A,
                status="active",
            ),
            EntityRegistryRow(
                issuer=ISSUER_A,
                entity_type="person_id",
                local_id="person-revoked-target-001",
                tenant_id=TENANT_A,
                status="revoked",
            ),
        ]
    )

    session.add(
        IdMappingRow(
            mapping_id=None,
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
            confirmation_evidence_id=None,
        )
    )
    session.add(
        _bound_evidence(
            evidence_id="evidence-link-confirmed-user",
            mapping_id="mapping-link-confirmed-user",
            issuer=ISSUER_A,
            entity_type="user_id",
            local_id="link-confirmed-user",
            tenant_id=TENANT_A,
            target_issuer=ISSUER_A,
            target_entity_type="person_id",
            target_local_id=PERSON_CONFIRMED_LOCAL_ID,
            target_tenant_id=TENANT_A,
            issued_at=past,
            valid_to=future,
        )
    )
    session.add(
        IdMappingRow(
            mapping_id="mapping-link-confirmed-user",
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
            confirmation_evidence_id="evidence-link-confirmed-user",
        )
    )
    session.add(
        IdMappingRow(
            mapping_id="mapping-link-confirmed-no-evidence",
            issuer=ISSUER_A,
            entity_type="user_id",
            local_id="link-confirmed-no-evidence",
            tenant_id=TENANT_A,
            target_issuer=ISSUER_A,
            target_entity_type="person_id",
            target_local_id=PERSON_CONFIRMED_LOCAL_ID,
            target_tenant_id=TENANT_A,
            link_status="confirmed",
            confirmed_by=None,
            confirmed_at=None,
            confirmation_evidence_id=None,
        )
    )
    session.add(
        _bound_evidence(
            evidence_id="evidence-link-revoked-user",
            mapping_id="mapping-link-revoked-user",
            issuer=ISSUER_A,
            entity_type="user_id",
            local_id="link-revoked-user",
            tenant_id=TENANT_A,
            target_issuer=ISSUER_A,
            target_entity_type="person_id",
            target_local_id=PERSON_CONFIRMED_LOCAL_ID,
            target_tenant_id=TENANT_A,
            issued_at=past,
            valid_to=future,
        )
    )
    session.add(
        IdMappingRow(
            mapping_id="mapping-link-revoked-user",
            issuer=ISSUER_A,
            entity_type="user_id",
            local_id="link-revoked-user",
            tenant_id=TENANT_A,
            target_issuer=ISSUER_A,
            target_entity_type="person_id",
            target_local_id=PERSON_CONFIRMED_LOCAL_ID,
            target_tenant_id=TENANT_A,
            link_status="revoked",
            confirmed_by="m02-test-operator",
            confirmed_at=past,
            confirmation_evidence_id="evidence-link-revoked-user",
        )
    )
    session.add(
        _bound_evidence(
            evidence_id="evidence-link-future-confirmed",
            mapping_id="mapping-link-future-confirmed",
            issuer=ISSUER_A,
            entity_type="user_id",
            local_id="link-future-confirmed",
            tenant_id=TENANT_A,
            target_issuer=ISSUER_A,
            target_entity_type="person_id",
            target_local_id=PERSON_CONFIRMED_LOCAL_ID,
            target_tenant_id=TENANT_A,
            issued_at=past,
            valid_to=future,
        )
    )
    session.add(
        IdMappingRow(
            mapping_id="mapping-link-future-confirmed",
            issuer=ISSUER_A,
            entity_type="user_id",
            local_id="link-future-confirmed",
            tenant_id=TENANT_A,
            target_issuer=ISSUER_A,
            target_entity_type="person_id",
            target_local_id=PERSON_CONFIRMED_LOCAL_ID,
            target_tenant_id=TENANT_A,
            link_status="confirmed",
            confirmed_by="m02-test-operator",
            confirmed_at=moment + timedelta(days=7),
            confirmation_evidence_id="evidence-link-future-confirmed",
        )
    )
    session.add(
        IdMappingRow(
            mapping_id="mapping-link-revoked-evidence",
            issuer=ISSUER_A,
            entity_type="user_id",
            local_id="link-revoked-evidence",
            tenant_id=TENANT_A,
            target_issuer=ISSUER_A,
            target_entity_type="person_id",
            target_local_id=PERSON_CONFIRMED_LOCAL_ID,
            target_tenant_id=TENANT_A,
            link_status="confirmed",
            confirmed_by="m02-test-operator",
            confirmed_at=past,
            confirmation_evidence_id=EVIDENCE_REVOKED_ID,
        )
    )
    session.add(
        _bound_evidence(
            evidence_id="evidence-link-revoked-target",
            mapping_id="mapping-link-revoked-target",
            issuer=ISSUER_A,
            entity_type="user_id",
            local_id="link-revoked-target",
            tenant_id=TENANT_A,
            target_issuer=ISSUER_A,
            target_entity_type="person_id",
            target_local_id="person-revoked-target-001",
            target_tenant_id=TENANT_A,
            issued_at=past,
            valid_to=future,
        )
    )
    session.add(
        IdMappingRow(
            mapping_id="mapping-link-revoked-target",
            issuer=ISSUER_A,
            entity_type="user_id",
            local_id="link-revoked-target",
            tenant_id=TENANT_A,
            target_issuer=ISSUER_A,
            target_entity_type="person_id",
            target_local_id="person-revoked-target-001",
            target_tenant_id=TENANT_A,
            link_status="confirmed",
            confirmed_by="m02-test-operator",
            confirmed_at=past,
            confirmation_evidence_id="evidence-link-revoked-target",
        )
    )
    session.add(
        _bound_evidence(
            evidence_id="evidence-link-missing-target",
            mapping_id="mapping-link-missing-target",
            issuer=ISSUER_A,
            entity_type="user_id",
            local_id="link-missing-target",
            tenant_id=TENANT_A,
            target_issuer=ISSUER_A,
            target_entity_type="person_id",
            target_local_id="person-does-not-exist",
            target_tenant_id=TENANT_A,
            issued_at=past,
            valid_to=future,
        )
    )
    session.add(
        IdMappingRow(
            mapping_id="mapping-link-missing-target",
            issuer=ISSUER_A,
            entity_type="user_id",
            local_id="link-missing-target",
            tenant_id=TENANT_A,
            target_issuer=ISSUER_A,
            target_entity_type="person_id",
            target_local_id="person-does-not-exist",
            target_tenant_id=TENANT_A,
            link_status="confirmed",
            confirmed_by="m02-test-operator",
            confirmed_at=past,
            confirmation_evidence_id="evidence-link-missing-target",
        )
    )

    # Resources bound to owning organizations.
    session.add_all(
        [
            ResourceRow(
                issuer=ISSUER_A,
                entity_type="document_id",
                local_id=RESOURCE_A_LOCAL_ID,
                tenant_id=TENANT_A,
                organization_issuer=ISSUER_A,
                organization_local_id=str(COLLIDING_LOCAL_ID),
                title="Synthetic Doc Alpha",
                event_id=EVENT_ID,
            ),
            ResourceRow(
                issuer=ISSUER_ALT,
                entity_type="document_id",
                local_id=RESOURCE_ALT_LOCAL_ID,
                tenant_id=TENANT_A,
                organization_issuer=ISSUER_A,
                organization_local_id=str(COLLIDING_LOCAL_ID),
                title="Synthetic Doc Alpha Alt-Issuer Collision",
                event_id=EVENT_ID,
            ),
            ResourceRow(
                issuer=ISSUER_A,
                entity_type="document_id",
                local_id=RESOURCE_A2_LOCAL_ID,
                tenant_id=TENANT_A,
                organization_issuer=ISSUER_A,
                organization_local_id=ORG_A2_LOCAL_ID,
                title="Synthetic Doc Alpha-Two",
                event_id=EVENT_ID,
            ),
            ResourceRow(
                issuer=ISSUER_B,
                entity_type="document_id",
                local_id=RESOURCE_B_LOCAL_ID,
                tenant_id=TENANT_B,
                organization_issuer=ISSUER_B,
                organization_local_id=str(COLLIDING_LOCAL_ID),
                title="Synthetic Doc Beta",
                event_id=EVENT_ID,
            ),
            ResourceRow(
                issuer=ISSUER_A,
                entity_type="document_id",
                local_id="shared-local-7",
                tenant_id=TENANT_A,
                organization_issuer=ISSUER_A,
                organization_local_id=str(COLLIDING_LOCAL_ID),
                title="Alpha shared-local-7",
                event_id=EVENT_ID,
            ),
            ResourceRow(
                issuer=ISSUER_B,
                entity_type="document_id",
                local_id="shared-local-7",
                tenant_id=TENANT_B,
                organization_issuer=ISSUER_B,
                organization_local_id=str(COLLIDING_LOCAL_ID),
                title="Beta shared-local-7",
                event_id=EVENT_ID,
            ),
        ]
    )

    actor_a = user_ref(ISSUER_A, TENANT_A, USER_A_LOCAL_ID)
    actor_a2 = user_ref(ISSUER_A, TENANT_A, USER_A2_LOCAL_ID)
    actor_b = user_ref(ISSUER_B, TENANT_B, USER_B_LOCAL_ID)

    session.add_all(
        [
            SyntheticAccountRow(
                actor_issuer=actor_a.issuer,
                actor_entity_type=actor_a.entity_type,
                actor_local_id=actor_a.normalized_local_id(),
                actor_tenant_id=actor_a.tenant_id,
                credential=CREDENTIAL_A,
            ),
            SyntheticAccountRow(
                actor_issuer=actor_a2.issuer,
                actor_entity_type=actor_a2.entity_type,
                actor_local_id=actor_a2.normalized_local_id(),
                actor_tenant_id=actor_a2.tenant_id,
                credential=CREDENTIAL_A2,
            ),
            SyntheticAccountRow(
                actor_issuer=actor_b.issuer,
                actor_entity_type=actor_b.entity_type,
                actor_local_id=actor_b.normalized_local_id(),
                actor_tenant_id=actor_b.tenant_id,
                credential=CREDENTIAL_B,
            ),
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
                actor_issuer=actor_a2.issuer,
                actor_entity_type=actor_a2.entity_type,
                actor_local_id=actor_a2.normalized_local_id(),
                actor_tenant_id=actor_a2.tenant_id,
                organization_issuer=ISSUER_A2,
                organization_local_id=ORG_A2_LOCAL_ID,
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
                actor_issuer=actor_a2.issuer,
                actor_entity_type=actor_a2.entity_type,
                actor_local_id=actor_a2.normalized_local_id(),
                actor_tenant_id=actor_a2.tenant_id,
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
        ]
    )

    def _auth(
        actor: TypedRef,
        action: str,
        basis: str,
        resource: TypedRef,
    ) -> AuthorityRow:
        return AuthorityRow(
            actor_issuer=actor.issuer,
            actor_entity_type=actor.entity_type,
            actor_local_id=actor.normalized_local_id(),
            actor_tenant_id=actor.tenant_id,
            action=action,
            basis=basis,
            tenant_id=actor.tenant_id,
            resource_issuer=resource.issuer,
            resource_entity_type=resource.entity_type,
            resource_local_id=resource.normalized_local_id(),
            resource_tenant_id=resource.tenant_id,
            valid_from=past,
            valid_to=future,
        )

    res_a = TypedRef(
        issuer=ISSUER_A,
        entity_type="document_id",
        local_id=RESOURCE_A_LOCAL_ID,
        tenant_id=TENANT_A,
    )
    res_a2 = TypedRef(
        issuer=ISSUER_A,
        entity_type="document_id",
        local_id=RESOURCE_A2_LOCAL_ID,
        tenant_id=TENANT_A,
    )
    res_b = TypedRef(
        issuer=ISSUER_B,
        entity_type="document_id",
        local_id=RESOURCE_B_LOCAL_ID,
        tenant_id=TENANT_B,
    )
    shared_a = TypedRef(
        issuer=ISSUER_A,
        entity_type="document_id",
        local_id="shared-local-7",
        tenant_id=TENANT_A,
    )
    shared_b = TypedRef(
        issuer=ISSUER_B,
        entity_type="document_id",
        local_id="shared-local-7",
        tenant_id=TENANT_B,
    )

    session.add_all(
        [
            _auth(actor_a, "read_resource", "m02-test-policy:org-member-read", res_a),
            _auth(actor_a, "read_resource", "m02-test-policy:org-member-read", shared_a),
            _auth(actor_a, "resolve_mapping", "m02-test-policy:mapping-resolve", _resolve_scope(ISSUER_A, TENANT_A)),
            _auth(actor_a2, "read_resource", "m02-test-policy:org-member-read", res_a2),
            _auth(actor_a2, "resolve_mapping", "m02-test-policy:mapping-resolve", _resolve_scope(ISSUER_A, TENANT_A)),
            _auth(actor_b, "read_resource", "m02-test-policy:org-member-read", res_b),
            _auth(actor_b, "read_resource", "m02-test-policy:org-member-read", shared_b),
            _auth(actor_b, "resolve_mapping", "m02-test-policy:mapping-resolve", _resolve_scope(ISSUER_B, TENANT_B)),
        ]
    )

    session.flush()
    return {
        "now": moment,
        "org_a": org_ref(ISSUER_A, TENANT_A).as_dict(),
        "org_a2": org_ref(ISSUER_A2, TENANT_A, ORG_A2_LOCAL_ID).as_dict(),
        "org_b": org_ref(ISSUER_B, TENANT_B).as_dict(),
        "actor_a": actor_a.as_dict(),
        "actor_a2": actor_a2.as_dict(),
        "actor_b": actor_b.as_dict(),
        "credential_a": CREDENTIAL_A,
        "credential_a2": CREDENTIAL_A2,
        "credential_b": CREDENTIAL_B,
        "event_id": EVENT_ID,
        "other_event_id": OTHER_EVENT_ID,
        "resource_a": RESOURCE_A_LOCAL_ID,
        "resource_a2": RESOURCE_A2_LOCAL_ID,
        "resource_b": RESOURCE_B_LOCAL_ID,
    }


def add_negative_membership(
    session: Session,
    *,
    actor: TypedRef,
    status: str = "revoked",
    valid_from: datetime | None = None,
    valid_to: datetime | None = None,
    organization_issuer: str | None = None,
    organization_local_id: str | None = None,
) -> MembershipRow:
    moment = datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc)
    row = MembershipRow(
        actor_issuer=actor.issuer,
        actor_entity_type=actor.entity_type,
        actor_local_id=actor.normalized_local_id(),
        actor_tenant_id=actor.tenant_id,
        organization_issuer=organization_issuer or actor.issuer,
        organization_local_id=organization_local_id or str(COLLIDING_LOCAL_ID),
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
