"""Schemas for organizer checklist catalog, import and event instance."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.services.organizer_catalog import ALLOWED_STATUSES


class OrganizerCatalogItemOut(BaseModel):
    id: str
    sort_order: int
    section_title: str
    title: str
    description: str = ""
    priority: str
    weight: int
    target_screen: str
    target_screen_label: str
    responsible_role: str
    confirmation: str
    applicability: str
    legal_requirement: bool = False


class OrganizerCatalogOut(BaseModel):
    catalog_id: str
    version: str
    item_count: int
    section_count: int
    items: list[OrganizerCatalogItemOut]


class ChecklistImportCreate(BaseModel):
    template_id: str = Field(default="organizer-checklist", max_length=64)
    template_version: str = Field(default="2026.12.1", max_length=32)
    idempotency_key: str = Field(..., min_length=8, max_length=128)
    wished_item_ids: list[str] = Field(default_factory=list, max_length=73)
    source: str = Field(default="site_checklist", max_length=64)

    @field_validator("wished_item_ids")
    @classmethod
    def unique_ids(cls, value: list[str]) -> list[str]:
        seen: list[str] = []
        for item_id in value:
            text = str(item_id).strip()
            if text and text not in seen:
                seen.append(text)
        return seen


class ChecklistImportPreviewItem(BaseModel):
    id: str
    title: str
    section_title: str
    priority: str
    wished: bool


class ChecklistImportPreviewOut(BaseModel):
    import_id: str
    template_id: str
    template_version: str
    item_count: int
    wished_count: int
    expires_at: datetime
    consumed_event_id: int | None = None
    items: list[ChecklistImportPreviewItem]


class ChecklistImportCreatedOut(BaseModel):
    import_id: str
    preview_path: str
    expires_at: datetime
    reused: bool = False


class ChecklistImportConsumeOut(BaseModel):
    import_id: str
    event_id: int
    slug: str
    title: str
    status: str
    reused: bool = False


class OrganizerChecklistItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    item_id: str
    title: str
    description: str | None = None
    section_title: str | None = None
    priority: str
    status: str
    assignee: str | None = None
    due_at: datetime | None = None
    comment: str | None = None
    evidence: str | None = None
    not_applicable_reason: str | None = None
    imported_wish: bool
    is_custom: bool
    sort_order: int
    updated_at: datetime


class OrganizerChecklistOut(BaseModel):
    event_id: int
    template_id: str
    template_version: str
    import_id: str | None = None
    items: list[OrganizerChecklistItemOut]
    total: int
    confirmed_count: int
    wished_count: int


class OrganizerChecklistItemUpdate(BaseModel):
    status: str | None = None
    assignee: str | None = Field(default=None, max_length=255)
    due_at: datetime | None = None
    comment: str | None = None
    evidence: str | None = None
    not_applicable_reason: str | None = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str | None) -> str | None:
        if value is None:
            return value
        if value not in ALLOWED_STATUSES:
            raise ValueError("Unsupported checklist status")
        return value


class OrganizerChecklistCustomCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=512)
    description: str | None = None
    section_title: str | None = Field(default="Свои пункты", max_length=255)
    comment: str | None = None


class EventPreviewOut(BaseModel):
    kind: str
    event_id: int
    title: str
    status: str
    public_safe: bool
    payload: dict
