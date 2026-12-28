"""ORM models for the isolated M02-TEST SQLite contour."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.m02_test.base import M02TestBase


class OrganizationRow(M02TestBase):
    __tablename__ = "m02_test_organizations"
    __table_args__ = (
        UniqueConstraint("issuer", "local_id", name="uq_m02_org_issuer_local"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    local_id: Mapped[str] = mapped_column(String(128), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)


class TenantRow(M02TestBase):
    __tablename__ = "m02_test_tenants"

    tenant_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)


class OrganizationTenantLinkRow(M02TestBase):
    """Explicit org↔tenant mapping (even if 1:1 in MVP)."""

    __tablename__ = "m02_test_org_tenant_links"
    __table_args__ = (
        UniqueConstraint(
            "organization_issuer",
            "organization_local_id",
            "tenant_id",
            name="uq_m02_org_tenant",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    organization_issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    organization_local_id: Mapped[str] = mapped_column(String(128), nullable=False)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    relation: Mapped[str] = mapped_column(String(32), nullable=False, default="owns")


class SyntheticAccountRow(M02TestBase):
    """Seeded synthetic login account: TypedRef + possession credential."""

    __tablename__ = "m02_test_synthetic_accounts"
    __table_args__ = (
        UniqueConstraint(
            "actor_issuer",
            "actor_entity_type",
            "actor_local_id",
            "actor_tenant_id",
            name="uq_m02_synth_account",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_local_id: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    # Synthetic fixture credential (not a production secret).
    credential: Mapped[str] = mapped_column(String(256), nullable=False)


class ConfirmationEvidenceRow(M02TestBase):
    """Synthetic confirmation evidence bound to one mapping TypedRef pair."""

    __tablename__ = "m02_test_confirmation_evidence"

    evidence_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    # Binding: evidence confirms exactly one mapping_id and its source/target TypedRef.
    mapping_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    source_issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    source_entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    source_local_id: Mapped[str] = mapped_column(String(128), nullable=False)
    source_tenant_id: Mapped[str] = mapped_column(String(128), nullable=False)
    target_issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    target_entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_local_id: Mapped[str] = mapped_column(String(128), nullable=False)
    target_tenant_id: Mapped[str] = mapped_column(String(128), nullable=False)


class EntityRegistryRow(M02TestBase):
    """Registry of synthetic entities that may appear as mapping targets."""

    __tablename__ = "m02_test_entity_registry"
    __table_args__ = (
        UniqueConstraint(
            "issuer",
            "entity_type",
            "local_id",
            "tenant_id",
            name="uq_m02_entity_registry",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    local_id: Mapped[str] = mapped_column(String(128), nullable=False)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")


class IdMappingRow(M02TestBase):
    __tablename__ = "m02_test_id_mappings"
    __table_args__ = (
        UniqueConstraint(
            "issuer",
            "entity_type",
            "local_id",
            "tenant_id",
            name="uq_m02_id_mapping_source",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Unique when set. Confirmed mappings require a non-null mapping_id; pending may omit it.
    mapping_id: Mapped[str | None] = mapped_column(String(128), nullable=True, unique=True)
    issuer: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    local_id: Mapped[str] = mapped_column(String(128), nullable=False)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)

    target_issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    target_entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_local_id: Mapped[str] = mapped_column(String(128), nullable=False)
    target_tenant_id: Mapped[str] = mapped_column(String(128), nullable=False)

    link_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    confirmed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    confirmation_evidence_id: Mapped[str | None] = mapped_column(String(128), nullable=True)


class MembershipRow(M02TestBase):
    __tablename__ = "m02_test_memberships"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_local_id: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)

    organization_issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    organization_local_id: Mapped[str] = mapped_column(String(128), nullable=False)
    organization_tenant_id: Mapped[str] = mapped_column(String(128), nullable=False)

    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EventRoleRow(M02TestBase):
    __tablename__ = "m02_test_event_roles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_local_id: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)

    event_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(64), nullable=False)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    valid_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuthorityRow(M02TestBase):
    __tablename__ = "m02_test_authorities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_local_id: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)

    action: Mapped[str] = mapped_column(String(64), nullable=False)
    basis: Mapped[str] = mapped_column(Text, nullable=False)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)

    resource_issuer: Mapped[str | None] = mapped_column(String(128), nullable=True)
    resource_entity_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    resource_local_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    resource_tenant_id: Mapped[str | None] = mapped_column(String(128), nullable=True)

    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ResourceRow(M02TestBase):
    """Synthetic protected resource bound to a specific organization (no PII)."""

    __tablename__ = "m02_test_resources"
    __table_args__ = (
        UniqueConstraint(
            "issuer",
            "entity_type",
            "local_id",
            "tenant_id",
            name="uq_m02_resource",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, default="document_id")
    local_id: Mapped[str] = mapped_column(String(128), nullable=False)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    # Owning organization (membership must match these, not merely tenant).
    organization_issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    organization_local_id: Mapped[str] = mapped_column(String(128), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    event_id: Mapped[str] = mapped_column(String(128), nullable=False)
