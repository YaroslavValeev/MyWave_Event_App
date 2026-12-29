"""Health schemas."""

from __future__ import annotations

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str
    app: str
    env: str
    time: str
    db_ok: bool
    version: str | None = None
    # Present only for isolated integration stands that store a stand_id in DB.
    integration_stand_id: str | None = None


class ReadyResponse(BaseModel):
    status: str
    db_ok: bool
