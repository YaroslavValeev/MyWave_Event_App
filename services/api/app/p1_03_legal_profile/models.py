"""ORM models for the isolated P1-03 append-only legal profile store + registry."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.p1_03_legal_profile.base import P103LegalProfileBase
from app.p1_03_legal_profile.constants import DEFAULT_STATUS, SYNTHETIC_MARKER


class LegalEntityRegistryRow(P103LegalProfileBase):
    __tablename__ = "p1_03_registry_legal_entities"

    legal_entity_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="SYNTHETIC_ACTIVE")
    synthetic_marker: Mapped[str] = mapped_column(
        String(32), nullable=False, default=SYNTHETIC_MARKER
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class OrganizationRegistryRow(P103LegalProfileBase):
    __tablename__ = "p1_03_registry_organizations"

    organization_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="SYNTHETIC_ACTIVE")
    synthetic_marker: Mapped[str] = mapped_column(
        String(32), nullable=False, default=SYNTHETIC_MARKER
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class PDOperatorRegistryRow(P103LegalProfileBase):
    __tablename__ = "p1_03_registry_pd_operators"

    pd_operator_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="SYNTHETIC_ACTIVE")
    synthetic_marker: Mapped[str] = mapped_column(
        String(32), nullable=False, default=SYNTHETIC_MARKER
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class EntityLinkRegistryRow(P103LegalProfileBase):
    """Canonical link LegalEntity ↔ Organization ↔ PDOperator (tenant-scoped)."""

    __tablename__ = "p1_03_registry_entity_links"
    __table_args__ = (
        UniqueConstraint(
            "legal_entity_id",
            "organization_id",
            "pd_operator_id",
            "tenant_id",
            name="uq_p1_03_entity_link",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    legal_entity_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    organization_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    pd_operator_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="SYNTHETIC_ACTIVE")
    synthetic_marker: Mapped[str] = mapped_column(
        String(32), nullable=False, default=SYNTHETIC_MARKER
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class AuthorityRegistryRow(P103LegalProfileBase):
    __tablename__ = "p1_03_registry_authorities"
    __table_args__ = (
        UniqueConstraint("signer_id", "organization_id", name="uq_p1_03_authority"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    signer_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(64), nullable=False)
    organization_id: Mapped[str] = mapped_column(String(128), nullable=False)
    legal_entity_id: Mapped[str] = mapped_column(String(128), nullable=False)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="SYNTHETIC_ACTIVE")
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    valid_to: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    synthetic_marker: Mapped[str] = mapped_column(
        String(32), nullable=False, default=SYNTHETIC_MARKER
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class EvidenceRegistryRow(P103LegalProfileBase):
    """Registered synthetic evidence — arbitrary strings are not accepted."""

    __tablename__ = "p1_03_registry_evidence"

    evidence_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="SYNTHETIC_ACTIVE")
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    legal_entity_id: Mapped[str] = mapped_column(String(128), nullable=False)
    organization_id: Mapped[str] = mapped_column(String(128), nullable=False)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    synthetic_marker: Mapped[str] = mapped_column(
        String(32), nullable=False, default=SYNTHETIC_MARKER
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class LegalProfileVersionRow(P103LegalProfileBase):
    """Append-only committed (or draft) profile versions.

    Rows are never updated or deleted in place after ``commit_state=COMMITTED``.
    DB-level SQLite triggers enforce this for COMMITTED/REVOKED/EXPIRED rows.
    """

    __tablename__ = "p1_03_legal_profile_versions"
    __table_args__ = (
        UniqueConstraint("profile_id", "version", name="uq_p1_03_profile_version"),
        UniqueConstraint("version_record_id", name="uq_p1_03_version_record_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version_record_id: Mapped[str] = mapped_column(String(128), nullable=False)
    profile_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_version_id: Mapped[str | None] = mapped_column(String(128), nullable=True)

    legal_entity_id: Mapped[str] = mapped_column(String(128), nullable=False)
    organization_id: Mapped[str] = mapped_column(String(128), nullable=False)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    pd_operator_id: Mapped[str] = mapped_column(String(128), nullable=False)
    subject_id: Mapped[str | None] = mapped_column(String(128), nullable=True)

    processing_basis: Mapped[str] = mapped_column(String(64), nullable=False)
    purpose: Mapped[str] = mapped_column(String(256), nullable=False)
    retention_period: Mapped[str] = mapped_column(String(64), nullable=False)
    allowed_recipients_json: Mapped[str] = mapped_column(Text, nullable=False)
    data_category: Mapped[str] = mapped_column(String(64), nullable=False)
    consent_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    consent_version: Mapped[str | None] = mapped_column(String(64), nullable=True)

    signer_id: Mapped[str] = mapped_column(String(128), nullable=False)
    signer_role: Mapped[str] = mapped_column(String(64), nullable=False)
    signer_status: Mapped[str] = mapped_column(String(32), nullable=False)
    signer_valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    signer_valid_to: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    valid_to: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    evidence_refs_json: Mapped[str] = mapped_column(Text, nullable=False)

    registration_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=DEFAULT_STATUS
    )
    accreditation_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=DEFAULT_STATUS
    )
    authority_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=DEFAULT_STATUS
    )
    pd_operator_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=DEFAULT_STATUS
    )
    technical_activation_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=DEFAULT_STATUS
    )

    synthetic_marker: Mapped[str] = mapped_column(
        String(32), nullable=False, default=SYNTHETIC_MARKER
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    official_release_forbidden: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )
    commit_state: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revocation_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ConsentRecordRow(P103LegalProfileBase):
    """Synthetic consent versions — status flips recorded with audit; row kept."""

    __tablename__ = "p1_03_consent_records"
    __table_args__ = (
        UniqueConstraint("consent_id", "consent_version", name="uq_p1_03_consent_ver"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    consent_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    consent_version: Mapped[str] = mapped_column(String(64), nullable=False)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    organization_id: Mapped[str] = mapped_column(String(128), nullable=False)
    subject_id: Mapped[str] = mapped_column(String(128), nullable=False)
    purpose: Mapped[str] = mapped_column(String(256), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT")
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    synthetic_marker: Mapped[str] = mapped_column(
        String(32), nullable=False, default=SYNTHETIC_MARKER
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class CrossContourTypedRefLinkRow(P103LegalProfileBase):
    """Explicit #28 m02 TypedRef → #29 p1-03 tenant/org mapping.

    Lookup is by the full m02 four-tuple. String-similarity / prefix stripping
    is never used. Unique m02 key maps to exactly one p1-03 pair; several m02
    refs (user + org) may share the same p1-03 pair.
    """

    __tablename__ = "p1_03_cross_contour_typed_ref_links"
    __table_args__ = (
        UniqueConstraint(
            "m02_issuer",
            "m02_entity_type",
            "m02_local_id",
            "m02_tenant_id",
            name="uq_p1_03_cross_contour_m02_ref",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    m02_issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    m02_entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    m02_local_id: Mapped[str] = mapped_column(String(128), nullable=False)
    m02_tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    p1_03_tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    p1_03_organization_id: Mapped[str] = mapped_column(String(128), nullable=False)
    p1_03_event_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    principal_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    principal_role: Mapped[str | None] = mapped_column(String(64), nullable=True)
    link_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="SYNTHETIC_ACTIVE")
    synthetic_marker: Mapped[str] = mapped_column(
        String(32), nullable=False, default=SYNTHETIC_MARKER
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class AuditEventRow(P103LegalProfileBase):
    """Permissible audit history — structured allowlisted codes only."""

    __tablename__ = "p1_03_audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    profile_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    version_record_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    organization_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    detail_code: Mapped[str] = mapped_column(String(64), nullable=False, default="REGISTRY_OK")
    synthetic_marker: Mapped[str] = mapped_column(
        String(32), nullable=False, default=SYNTHETIC_MARKER
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
