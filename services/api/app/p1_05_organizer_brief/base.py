"""Отдельный DeclarativeBase P1-05 — не общий с основным приложением и другими контурами."""

from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class P105OrganizerBriefBase(DeclarativeBase):
    """ORM-база с таблицами ``p1_05_*``."""
