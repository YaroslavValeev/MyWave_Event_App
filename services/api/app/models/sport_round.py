"""SportRound — спортивный круг категории (CHAMP-03).

Иерархия: Event → Category (+discipline) → SportRound → Heat (стартовая группа)
→ StartListEntry → Run (попытка / выступление / программа).

Существующие Heat без sport_round_id остаются валидными; квалификация
им автоматически не присваивается.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class SportRound(Base):
    __tablename__ = "sport_rounds"
    __table_args__ = (
        UniqueConstraint("event_id", "category_id", "code", name="uq_sport_round_event_cat_code"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id", ondelete="CASCADE"),
        index=True,
    )
    discipline_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # qualification | lcq | quarterfinal | semifinal | final
    round_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    title_ru: Mapped[str] = mapped_column(String(255), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # planned | ready | live | completed | cancelled
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="planned")
    rules_pack_id: Mapped[str] = mapped_column(String(64), nullable=False)
    bracket_pack_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    bracket_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # null = главный судья ещё не решил; только для round_kind=lcq имеет смысл как флаг круга
    lcq_enabled: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
