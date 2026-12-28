"""ORM P1-05: каталог дисциплин и строки, которые только добавляются."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.p1_05_organizer_brief.base import P105OrganizerBriefBase


class DisciplineRow(P105OrganizerBriefBase):
    """Расширяемый каталог: новая дисциплина — это новая строка, а не правка кода."""

    __tablename__ = "p1_05_disciplines"

    code: Mapped[str] = mapped_column(String(64), primary_key=True)
    label: Mapped[str] = mapped_column(String(128), nullable=False)
    towing_methods_json: Mapped[str] = mapped_column(Text, nullable=False)
    conduct_methods_json: Mapped[str] = mapped_column(Text, nullable=False)
    in_p1_04_v2: Mapped[bool] = mapped_column(Boolean, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=100)


class BriefRow(P105OrganizerBriefBase):
    __tablename__ = "p1_05_briefs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "event_id", name="uq_p1_05_brief_event"),
    )

    brief_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    event_id: Mapped[str] = mapped_column(String(128), nullable=False)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    organization_issuer: Mapped[str] = mapped_column(String(128), nullable=False)
    organization_local_id: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class BriefRevisionRow(P105OrganizerBriefBase):
    __tablename__ = "p1_05_brief_revisions"
    __table_args__ = (
        UniqueConstraint("brief_id", "version", name="uq_p1_05_revision_version"),
        CheckConstraint("version >= 1", name="ck_p1_05_revision_version"),
    )

    revision_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    brief_id: Mapped[str] = mapped_column(ForeignKey("p1_05_briefs.brief_id"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    content_json: Mapped[str] = mapped_column(Text, nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class RegulationSnapshotRow(P105OrganizerBriefBase):
    """Проект положения ровно в том виде, в каком он был у этой версии брифа."""

    __tablename__ = "p1_05_regulation_snapshots"
    __table_args__ = (CheckConstraint("is_draft = 1", name="ck_p1_05_regulation_is_draft"),)

    revision_id: Mapped[str] = mapped_column(
        ForeignKey("p1_05_brief_revisions.revision_id"), primary_key=True
    )
    is_draft: Mapped[bool] = mapped_column(Boolean, nullable=False)
    document_json: Mapped[str] = mapped_column(Text, nullable=False)
    document_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PreviewAckRow(P105OrganizerBriefBase):
    """Организатор просмотрел три представления. Это не согласование."""

    __tablename__ = "p1_05_preview_acks"

    ack_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    revision_id: Mapped[str] = mapped_column(
        ForeignKey("p1_05_brief_revisions.revision_id"), nullable=False, index=True
    )
    readiness_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_local_id: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ApprovalRequestRow(P105OrganizerBriefBase):
    __tablename__ = "p1_05_approval_requests"
    __table_args__ = (
        CheckConstraint("decision_mode = 'SIMULATED'", name="ck_p1_05_request_simulated"),
        CheckConstraint("status = 'WAIT_OWNER'", name="ck_p1_05_request_wait_owner"),
        UniqueConstraint(
            "revision_id", "readiness_fingerprint", name="uq_p1_05_request_revision"
        ),
    )

    approval_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    brief_id: Mapped[str] = mapped_column(
        ForeignKey("p1_05_briefs.brief_id"), nullable=False, index=True
    )
    revision_id: Mapped[str] = mapped_column(
        ForeignKey("p1_05_brief_revisions.revision_id"), nullable=False
    )
    readiness_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    decision_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    requested_by: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ApprovalDecisionRow(P105OrganizerBriefBase):
    """Решение согласующего. Одно на запрос, только симуляция."""

    __tablename__ = "p1_05_approval_decisions"
    __table_args__ = (
        CheckConstraint("decision_mode = 'SIMULATED'", name="ck_p1_05_decision_simulated"),
        CheckConstraint("decision IN ('APPROVED', 'REJECTED')", name="ck_p1_05_decision"),
    )

    approval_id: Mapped[str] = mapped_column(
        ForeignKey("p1_05_approval_requests.approval_id"), primary_key=True
    )
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    decision_mode: Mapped[str] = mapped_column(String(32), nullable=False)
    decided_by: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
