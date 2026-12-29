"""Isolated P1-04 Event App ↔ Calendar ↔ Knowledge integration contracts.

NOT mounted on the main FastAPI app. Uses its own SQLAlchemy DeclarativeBase
and in-memory SQLite only. Zero real PII; zero network adapters. Historical
calendar M02 / P0 ambiguous IDs rejected. ``gate_binding`` is the ONLY module
that knows the P1-03a gate; the gate never imports this package.
"""

from __future__ import annotations

__all__ = [
    "SYNTHETIC_MARKER",
    "SYNTHETIC_EVENT_ID",
    "create_p1_04_engine",
]

SYNTHETIC_MARKER = "SYNTHETIC"
SYNTHETIC_EVENT_ID = "m02-test-evt-0001"


def create_p1_04_engine(url: str = "sqlite:///:memory:"):
    """Lazy import so the main app import graph stays free of P1-04 wiring."""
    from app.p1_04_integration_contracts.db import create_p1_04_engine as _create

    return _create(url)
