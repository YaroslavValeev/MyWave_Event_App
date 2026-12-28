"""ORM rows for P1-04 outbox/inbox/projection (table prefix p1_04_)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.p1_04_integration_contracts.base import P104IntegrationBase


class PreparationRow(P104IntegrationBase):
    """Event App synthetic preparation / revision record."""

    __tablename__ = "p1_04_preparations"
    __table_args__ = (
        UniqueConstraint(
            "event_local_id",
            "revision_seq",
            name="uq_p1_04_prep_event_rev",
        ),
    )

    preparation_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    event_local_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    organization_local_id: Mapped[str] = mapped_column(String(128), nullable=False)
    revision_id: Mapped[str] = mapped_column(String(128), nullable=False)
    revision_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    synthetic_marker: Mapped[str] = mapped_column(String(32), nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class OutboxRow(P104IntegrationBase):
    __tablename__ = "p1_04_outbox"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_p1_04_outbox_idem"),
    )

    envelope_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    preparation_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    event_local_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    revision_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(128), nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    envelope_json: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class InboxRow(P104IntegrationBase):
    __tablename__ = "p1_04_inbox"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_p1_04_inbox_idem"),
    )

    inbox_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    envelope_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    event_local_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    revision_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    envelope_json: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CalendarProjectionRow(P104IntegrationBase):
    """Read-only Calendar projection state (mutated only by inbox processor)."""

    __tablename__ = "p1_04_calendar_projection"
    __table_args__ = (
        UniqueConstraint("event_local_id", name="uq_p1_04_projection_event"),
    )

    projection_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    event_local_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False)
    issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    organization_local_id: Mapped[str] = mapped_column(String(128), nullable=False)
    revision_id: Mapped[str] = mapped_column(String(128), nullable=False)
    revision_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    schedule_status: Mapped[str] = mapped_column(String(32), nullable=False)
    revocation_status: Mapped[str] = mapped_column(String(32), nullable=False)
    starts_at: Mapped[str] = mapped_column(String(64), nullable=False)
    ends_at: Mapped[str] = mapped_column(String(64), nullable=False)
    registration_deadline: Mapped[str | None] = mapped_column(String(64), nullable=True)
    event_level: Mapped[str] = mapped_column(String(64), nullable=False)
    discipline: Mapped[str] = mapped_column(String(64), nullable=False)
    region: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    knowledge_template_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    knowledge_version_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    knowledge_verification_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    last_envelope_id: Mapped[str] = mapped_column(String(128), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ProjectionHistoryRow(P104IntegrationBase):
    """Append-only audit of projection transitions (revocation preserves history)."""

    __tablename__ = "p1_04_projection_history"

    history_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    event_local_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    revision_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    envelope_id: Mapped[str] = mapped_column(String(128), nullable=False)
    schedule_status: Mapped[str] = mapped_column(String(32), nullable=False)
    revocation_status: Mapped[str] = mapped_column(String(32), nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    note: Mapped[str] = mapped_column(String(256), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class HumanConfirmationRow(P104IntegrationBase):
    """Independent SIMULATED confirmation — not coupled to delivery/processing."""

    __tablename__ = "p1_04_human_confirmations"

    confirmation_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    envelope_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    confirmation_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    synthetic_marker: Mapped[str] = mapped_column(String(32), nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class KnowledgeTemplateRow(P104IntegrationBase):
    """Local synthetic Knowledge store (no external HTTP)."""

    __tablename__ = "p1_04_knowledge_templates"
    __table_args__ = (
        UniqueConstraint(
            "template_id",
            "version_sha",
            name="uq_p1_04_knowledge_tpl_sha",
        ),
    )

    row_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    template_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    version_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False)
    content_json: Mapped[str] = mapped_column(Text, nullable=False)
    issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False)
    synthetic_marker: Mapped[str] = mapped_column(String(32), nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
