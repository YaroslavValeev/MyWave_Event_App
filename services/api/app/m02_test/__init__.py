"""Isolated M02-TEST contour (P1-01 / FVLS-ECO-ADR-001 v0.2.3).

This package is intentionally NOT mounted on the main FastAPI app and uses its
own SQLAlchemy DeclarativeBase so main ``init_db`` / ``create_all`` never
creates these tables in staging/prod databases.
"""

from __future__ import annotations

__all__ = ["SYNTHETIC_EVENT_ID", "create_m02_test_app"]

SYNTHETIC_EVENT_ID = "m02-test-evt-0001"


def create_m02_test_app():
    """Lazy import to keep main app import graph free of m02_test wiring."""
    from app.m02_test.app import create_m02_test_app as _create

    return _create()
