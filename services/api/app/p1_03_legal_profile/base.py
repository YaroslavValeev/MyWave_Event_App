"""Separate DeclarativeBase for P1-03 — never shared with main app Base."""

from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class P103LegalProfileBase(DeclarativeBase):
    """ORM base isolated from ``app.models.base.Base`` and ``M02TestBase``."""

    pass
