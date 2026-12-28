"""Separate DeclarativeBase for P1-04 — never shared with main app Base."""

from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class P104IntegrationBase(DeclarativeBase):
    """ORM base isolated from main, M02-TEST, P1-03, and P1-03a bases."""

    pass
