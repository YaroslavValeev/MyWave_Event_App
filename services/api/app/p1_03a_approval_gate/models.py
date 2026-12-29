"""ORM models for the isolated P1-03a approval gate store."""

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

from app.p1_03a_approval_gate.base import P103AApprovalGateBase
from app.p1_03a_approval_gate.constants import STATE_WAIT_OWNER, SYNTHETIC_MARKER


class TargetObjectVersionRow(P103AApprovalGateBase):
    """Live synthetic target bound to tenant/org/event + TypedRef (not object_id alone)."""

    __tablename__ = "p1_03a_target_object_versions"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "organization_id",
            "event_id",
            "ref_issuer",
            "ref_entity_type",
            "ref_local_id",
            name="uq_p1_03a_target_typed_binding",
        ),
        UniqueConstraint(
            "tenant_id",
            "organization_id",
            "event_id",
            "target_object_ref",
            name="uq_p1_03a_target_ref_in_contour",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    organization_id: Mapped[str] = mapped_column(String(128), nullable=False)
    event_id: Mapped[str] = mapped_column(String(128), nullable=False)
    target_object_ref: Mapped[str] = mapped_column(String(128), nullable=False)
    ref_issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    ref_entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    ref_local_id: Mapped[str] = mapped_column(String(128), nullable=False)
    target_object_version: Mapped[str] = mapped_column(String(64), nullable=False)
    synthetic_marker: Mapped[str] = mapped_column(
        String(32), nullable=False, default=SYNTHETIC_MARKER
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class AuthorityBasisBindingRow(P103AApprovalGateBase):
    """Exact AuthorityRegistryRow snapshot bound to an authority_basis_id."""

    __tablename__ = "p1_03a_authority_basis_bindings"

    authority_basis_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    authority_id: Mapped[int] = mapped_column(Integer, nullable=False)
    signer_id: Mapped[str] = mapped_column(String(128), nullable=False)
    principal_id: Mapped[str] = mapped_column(String(128), nullable=False)
    role: Mapped[str] = mapped_column(String(64), nullable=False)
    legal_entity_id: Mapped[str] = mapped_column(String(128), nullable=False)
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    organization_id: Mapped[str] = mapped_column(String(128), nullable=False)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    valid_to: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    synthetic_marker: Mapped[str] = mapped_column(
        String(32), nullable=False, default=SYNTHETIC_MARKER
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class ApprovalRequestRow(P103AApprovalGateBase):
    __tablename__ = "p1_03a_approval_requests"

    approval_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    organization_id: Mapped[str] = mapped_column(String(128), nullable=False)
    event_id: Mapped[str] = mapped_column(String(128), nullable=False)
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_object_ref: Mapped[str] = mapped_column(String(128), nullable=False)
    target_object_version: Mapped[str] = mapped_column(String(64), nullable=False)
    artifact_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    legal_profile_id: Mapped[str] = mapped_column(String(128), nullable=False)
    legal_profile_version: Mapped[int] = mapped_column(Integer, nullable=False)
    authority_basis_id: Mapped[str] = mapped_column(String(128), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    initiator_principal_id: Mapped[str] = mapped_column(String(128), nullable=False)
    assigned_approver_principal_id: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default=STATE_WAIT_OWNER)
    consumed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    executed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    revoked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    decision_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    synthetic_marker: Mapped[str] = mapped_column(
        String(32), nullable=False, default=SYNTHETIC_MARKER
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class DecisionRow(P103AApprovalGateBase):
    """Append-only decision record. Actor is always server-derived."""

    __tablename__ = "p1_03a_decisions"
    __table_args__ = (UniqueConstraint("approval_id", name="uq_p1_03a_decision_approval"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    approval_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    decision_actor_id: Mapped[str] = mapped_column(String(128), nullable=False)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    decision_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    decision_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    reason_code: Mapped[str] = mapped_column(String(64), nullable=False)
    synthetic_marker: Mapped[str] = mapped_column(
        String(32), nullable=False, default=SYNTHETIC_MARKER
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class SyntheticArtifactRow(P103AApprovalGateBase):
    """Exactly-once local synthetic training artifact (append-only)."""

    __tablename__ = "p1_03a_synthetic_artifacts"
    __table_args__ = (
        UniqueConstraint("approval_id", name="uq_p1_03a_artifact_approval"),
        UniqueConstraint("idempotency_key", name="uq_p1_03a_artifact_idempotency"),
    )

    artifact_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    approval_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    organization_id: Mapped[str] = mapped_column(String(128), nullable=False)
    event_id: Mapped[str] = mapped_column(String(128), nullable=False)
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_object_ref: Mapped[str] = mapped_column(String(128), nullable=False)
    target_object_version: Mapped[str] = mapped_column(String(64), nullable=False)
    artifact_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    decision_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    result_payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    synthetic_marker: Mapped[str] = mapped_column(
        String(32), nullable=False, default=SYNTHETIC_MARKER
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AuditEventRow(P103AApprovalGateBase):
    """Append-only structured audit (allowlisted codes only)."""

    __tablename__ = "p1_03a_audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    approval_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    organization_id: Mapped[str] = mapped_column(String(128), nullable=False)
    detail_code: Mapped[str] = mapped_column(String(64), nullable=False)
    synthetic_marker: Mapped[str] = mapped_column(
        String(32), nullable=False, default=SYNTHETIC_MARKER
    )
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
