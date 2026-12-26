"""Judge assignment: Judge ID → Event ID → Heat ID."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class JudgeHeatAssignment(Base):
    """Organizer assigns a judge user to an event heat (or to the event if no heats)."""

    __tablename__ = "judge_heat_assignments"
    __table_args__ = (
        UniqueConstraint(
            "event_id",
            "heat_id",
            "judge_user_id",
            name="uq_judge_heat_assignment",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    heat_id: Mapped[int | None] = mapped_column(
        ForeignKey("heats.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    judge_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    assigned_by_user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
