"""Separate DeclarativeBase for P1-03a — never shared with main app Base."""

from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class P103AApprovalGateBase(DeclarativeBase):
    """ORM base isolated from main, M02-TEST, and P1-03 legal-profile bases."""

    pass
