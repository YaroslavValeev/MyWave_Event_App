"""Pydantic-модели содержимого брифа и ответов API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

OptionSource = Literal["catalog", "assumption"]


class CatalogOption(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str | None = None
    label_ru: str = Field(min_length=1, max_length=200)
    source: OptionSource = "catalog"


class ProgramItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    program_item_id: str | None = None
    discipline: str = Field(min_length=1, max_length=64)
    categories: list[CatalogOption] = Field(default_factory=list)
    gender_divisions: list[CatalogOption] = Field(default_factory=list)
    rules_id: str | None = None
    knowledge_template: str | None = None


class BriefContent(BaseModel):
    """Содержимое одной версии брифа. Неполный черновик допустим."""

    model_config = ConfigDict(extra="forbid")

    event_title: str = ""
    event_type: str = ""
    competition_format: str = ""
    conduct_method: str = ""
    towing_method: str = ""
    event_level: str = ""
    municipal_level_confirmed: bool = False
    russian_profile_national_status: bool = False
    official_status: str = ""
    region: str = ""
    org_contact_email: str = ""
    org_contact_phone: str = ""

    program_items: list[ProgramItem] = Field(default_factory=list)
    program_note: str = ""

    starts_at: str = ""
    ends_at: str = ""
    registration_deadline: str = ""
    schedule_status: str = "SCHEDULED"
    venue_source: Literal["spotmap", "manual"] = "spotmap"
    spot_id: str = ""
    installation_id: str = ""
    venue_manual_name: str = ""
    venue_manual_address: str = ""
    # Явный флаг: выбор SpotMap ≠ подтверждение документов безопасности.
    venue_safety_confirmed: bool = False

    eligibility_docs: list[CatalogOption] = Field(default_factory=list)
    minors_allowed: bool = False
    guardian_consent_note: str = ""
    safety_measures: list[CatalogOption] = Field(default_factory=list)
    responsible_person: str = ""
    judging_panel: str = ""
    judges_count: int | None = None
    judging_roles: list[CatalogOption] = Field(default_factory=list)

    athlete_fee: str = ""
    athlete_fee_amount: float | None = None
    spectator_entry: str = ""
    spectator_ticket_price: float | None = None
    spectator_zones: str = ""
    how_to_get: str = ""
    resources_note: str = ""

    @field_validator("athlete_fee_amount", "spectator_ticket_price", "judges_count", mode="before")
    @classmethod
    def _empty_to_none(cls, value: Any) -> Any:
        if value == "" or value is None:
            return None
        return value

    def to_store_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


class SessionLoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_key: str


class SwitchOrgIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    organization_issuer: str
    organization_local_id: str
    organization_tenant_id: str


class BriefCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: BriefContent | None = None


class BriefSaveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    content: BriefContent


class PreviewAckIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision_id: str
    readiness_fingerprint: str


class ApprovalRequestIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision_id: str
    readiness_fingerprint: str


class ExchangeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision_id: str
    program_item_id: str
