"""Separate DeclarativeBase for M02-TEST — never shared with main app Base."""

from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class M02TestBase(DeclarativeBase):
    """ORM base isolated from ``app.models.base.Base``."""

    pass
