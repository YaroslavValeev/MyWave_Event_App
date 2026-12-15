"""Schemas for ExternalRef and FVLS link catalogs (phase A)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ExternalRefRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    system: str
    external_id: str
    entity_type: str
    entity_id: int
    label: str | None = None
    created_at: datetime
    updated_at: datetime


class ExternalRefListResponse(BaseModel):
    items: list[ExternalRefRead]
    total: int


class CalendarLinkRequest(BaseModel):
    calendar_event_id: str = Field(..., min_length=1, max_length=255)


class LegalBasisCatalogOut(BaseModel):
    version: str
    codes: dict[str, dict[str, object]]
    total: int


class VenuesCatalogOut(BaseModel):
    venues: dict[str, dict[str, str]]
    total: int
