"""Isolated P1-03 synthetic legal profile contour (M02-TEST).

NOT mounted on the main FastAPI app. Uses its own SQLAlchemy DeclarativeBase
and in-memory SQLite only. Zero real PII; official release always forbidden.
"""

from __future__ import annotations

__all__ = [
    "SYNTHETIC_MARKER",
    "OFFICIAL_RELEASE_FORBIDDEN",
    "create_p1_03_engine",
]

SYNTHETIC_MARKER = "SYNTHETIC"
OFFICIAL_RELEASE_FORBIDDEN = True


def create_p1_03_engine(url: str = "sqlite:///:memory:"):
    """Lazy import so the main app import graph stays free of P1-03 wiring."""
    from app.p1_03_legal_profile.db import create_p1_03_engine as _create

    return _create(url)
