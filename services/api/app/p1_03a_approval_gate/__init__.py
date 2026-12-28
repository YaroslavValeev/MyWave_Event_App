"""Isolated P1-03a synthetic ApprovalRequest gate (M02-TEST).

NOT mounted on the main FastAPI app. Uses its own SQLAlchemy DeclarativeBase
and in-memory SQLite only. Zero real PII; zero network adapters.
Automated Owner decisions are marked decision_mode=SIMULATED.
"""

from __future__ import annotations

__all__ = [
    "SYNTHETIC_MARKER",
    "create_p1_03a_engine",
]

SYNTHETIC_MARKER = "SYNTHETIC"


def create_p1_03a_engine(url: str = "sqlite:///:memory:"):
    """Lazy import so the main app import graph stays free of P1-03a wiring."""
    from app.p1_03a_approval_gate.db import create_p1_03a_engine as _create

    return _create(url)
