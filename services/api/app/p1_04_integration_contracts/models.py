"""ORM rows for P1-04 outbox/inbox/projection (table prefix p1_04_)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.p1_04_integration_contracts.base import P104IntegrationBase


class EnvelopeMetadataMixin:
    """Metadata stored next to ``envelope_json``; every column is re-verified on use."""

    envelope_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    contract_id: Mapped[str] = mapped_column(String(128), nullable=False)
    contract_version: Mapped[str] = mapped_column(String(32), nullable=False)
    producer: Mapped[str] = mapped_column(String(32), nullable=False)
    consumer: Mapped[str] = mapped_column(String(32), nullable=False)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    event_local_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    organization_local_id: Mapped[str] = mapped_column(String(128), nullable=False)
    revision_id: Mapped[str] = mapped_column(String(128), nullable=False)
    revision_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(128), nullable=False)
    # ISO-8601 UTC text: SQLite DateTime would silently drop the timezone.
    deadline: Mapped[str] = mapped_column(String(40), nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    identity_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    envelope_json: Mapped[str] = mapped_column(Text, nullable=False)
    envelope_sha256: Mapped[str] = mapped_column(String(64), nullable=False)


class ContractVersionRow(P104IntegrationBase):
    """Which contract version may currently carry messages, and on which route."""

    __tablename__ = "p1_04_contract_versions"

    contract_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    version: Mapped[str] = mapped_column(String(32), primary_key=True)
    producer: Mapped[str] = mapped_column(String(32), nullable=False)
    consumer: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)


class RevisionRevocationRow(P104IntegrationBase):
    """Event App withdrew one revision; its messages must never be applied."""

    __tablename__ = "p1_04_revision_revocations"

    tenant_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    issuer: Mapped[str] = mapped_column(String(128), primary_key=True)
    event_local_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    revision_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    revoked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PreparationRow(P104IntegrationBase):
    """Event App synthetic preparation / revision record."""

    __tablename__ = "p1_04_preparations"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "issuer",
            "event_local_id",
            "revision_seq",
            name="uq_p1_04_prep_event_rev",
        ),
        UniqueConstraint(
            "tenant_id",
            "issuer",
            "event_local_id",
            "revision_id",
            name="uq_p1_04_prep_event_revision_id",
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


class OutboxRow(EnvelopeMetadataMixin, P104IntegrationBase):
    __tablename__ = "p1_04_outbox"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_p1_04_outbox_idem"),
    )

    envelope_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    preparation_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class InboxRow(EnvelopeMetadataMixin, P104IntegrationBase):
    __tablename__ = "p1_04_inbox"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_p1_04_inbox_idem"),
        UniqueConstraint(
            "tenant_id",
            "issuer",
            "event_local_id",
            "revision_id",
            name="uq_p1_04_inbox_event_revision_id",
        ),
    )

    inbox_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    rejection_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CalendarProjectionRow(P104IntegrationBase):
    """Read-only Calendar projection state (mutated only by inbox processor)."""

    __tablename__ = "p1_04_calendar_projection"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "issuer", "event_local_id", name="uq_p1_04_projection_event"
        ),
        CheckConstraint(
            "date_status = 'PROVISIONAL_TEST'", name="ck_p1_04_projection_provisional"
        ),
        CheckConstraint(
            "is_official_published = 0", name="ck_p1_04_projection_not_published"
        ),
        CheckConstraint(
            "published_date_owner = 'official_website'",
            name="ck_p1_04_projection_date_owner",
        ),
        CheckConstraint(
            "date_validity IN ('ACTIVE', 'CANCELLED', 'REVOKED', 'SUPERSEDED')",
            name="ck_p1_04_projection_date_validity",
        ),
        CheckConstraint(
            "date_validity != 'ACTIVE' OR (schedule_status IN ('SCHEDULED', 'RESCHEDULED') "
            "AND revocation_status = 'NONE')",
            name="ck_p1_04_projection_active_dates",
        ),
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
    date_status: Mapped[str] = mapped_column(String(32), nullable=False)
    date_validity: Mapped[str] = mapped_column(String(32), nullable=False)
    is_official_published: Mapped[bool] = mapped_column(Boolean, nullable=False)
    published_date_owner: Mapped[str] = mapped_column(String(64), nullable=False)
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
    revision_id: Mapped[str] = mapped_column(String(128), nullable=False)
    revision_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    envelope_id: Mapped[str] = mapped_column(String(128), nullable=False)
    starts_at: Mapped[str] = mapped_column(String(64), nullable=False)
    ends_at: Mapped[str] = mapped_column(String(64), nullable=False)
    date_validity: Mapped[str] = mapped_column(String(32), nullable=False)
    schedule_status: Mapped[str] = mapped_column(String(32), nullable=False)
    revocation_status: Mapped[str] = mapped_column(String(32), nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    note: Mapped[str] = mapped_column(String(256), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class HumanConfirmationRow(P104IntegrationBase):
    """SIMULATED confirmation bound to one processed envelope and one DecisionRow."""

    __tablename__ = "p1_04_human_confirmations"
    __table_args__ = (
        UniqueConstraint("envelope_id", name="uq_p1_04_confirmation_envelope"),
        CheckConstraint(
            "confirmation_mode = 'SIMULATED'", name="ck_p1_04_confirmation_simulated"
        ),
    )

    confirmation_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    envelope_id: Mapped[str] = mapped_column(String(128), nullable=False)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False)
    issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    event_local_id: Mapped[str] = mapped_column(String(128), nullable=False)
    revision_id: Mapped[str] = mapped_column(String(128), nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    approval_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    decision_row_id: Mapped[int] = mapped_column(Integer, nullable=False)
    decision_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    decision_actor_id: Mapped[str] = mapped_column(String(128), nullable=False)
    confirmation_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    synthetic_marker: Mapped[str] = mapped_column(String(32), nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class KnowledgeSourceRow(P104IntegrationBase):
    """Synthetic Knowledge source; revoking it disables every template built on it."""

    __tablename__ = "p1_04_knowledge_sources"
    __table_args__ = (
        UniqueConstraint(
            "issuer",
            "entity_type",
            "local_id",
            "tenant_id",
            name="uq_p1_04_knowledge_source_ref",
        ),
    )

    row_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    local_id: Mapped[str] = mapped_column(String(128), nullable=False)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    synthetic_marker: Mapped[str] = mapped_column(String(32), nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class KnowledgeTemplateRow(P104IntegrationBase):
    """Local synthetic Knowledge store (no external HTTP)."""

    __tablename__ = "p1_04_knowledge_templates"
    __table_args__ = (
        UniqueConstraint(
            "issuer",
            "entity_type",
            "template_id",
            "tenant_id",
            "version_sha",
            name="uq_p1_04_knowledge_ref_sha",
        ),
        Index(
            "uq_p1_04_knowledge_one_current",
            "issuer",
            "entity_type",
            "template_id",
            "tenant_id",
            unique=True,
            sqlite_where=text("currency_status = 'CURRENT'"),
        ),
        CheckConstraint(
            "currency_status IN ('CURRENT', 'SUPERSEDED', 'REVOKED')",
            name="ck_p1_04_knowledge_currency",
        ),
        CheckConstraint(
            "(currency_status = 'REVOKED') = (revoked_at IS NOT NULL)",
            name="ck_p1_04_knowledge_revoked_at",
        ),
    )

    row_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    template_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False)
    source_row_id: Mapped[str] = mapped_column(
        ForeignKey("p1_04_knowledge_sources.row_id"), nullable=False
    )
    version_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False)
    currency_status: Mapped[str] = mapped_column(String(32), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    content_json: Mapped[str] = mapped_column(Text, nullable=False)
    synthetic_marker: Mapped[str] = mapped_column(String(32), nullable=False)
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
