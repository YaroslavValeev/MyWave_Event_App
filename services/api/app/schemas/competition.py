"""Category / participant / document schemas."""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    code: str
    title: str
    discipline: str | None = None
    notes: str | None = None
    created_at: datetime


class CategoryCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=128)
    title: str = Field(..., min_length=1, max_length=255)
    discipline: str | None = Field(default=None, max_length=128)
    notes: str | None = Field(default=None, max_length=2000)


class ParticipantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    category_id: int | None = None
    user_id: int | None = None
    athlete_id: str | None = None
    full_name: str
    name_latin: str | None = None
    gender: str | None = None
    birth_year: int | None = None
    club: str | None = None
    region: str | None = None
    city: str | None = None
    federation: str | None = None
    # Tri-state: true / false / null(unknown). Never expose medical_cert_url.
    # null must not be treated as "no certificate" by clients.
    has_medical_cert: bool | None = None
    status: str
    created_at: datetime


class ApplicationCreate(BaseModel):
    category_id: int | None = None
    club: str | None = Field(default=None, max_length=255)
    region: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=128)
    gender: str | None = Field(default=None, max_length=32)
    birth_year: int | None = Field(default=None, ge=1900, le=2100)


class ApplicationDecision(BaseModel):
    status: str = Field(..., pattern=r"^(accepted|rejected)$")


class ApplicationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    category_id: int | None = None
    user_id: int | None = None
    full_name: str
    club: str | None = None
    region: str | None = None
    city: str | None = None
    gender: str | None = None
    birth_year: int | None = None
    status: str
    created_at: datetime


class ApplicationListResponse(BaseModel):
    items: list[ApplicationOut]
    total: int


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    title: str
    kind: str
    language: str | None = None
    file_name: str
    description: str | None = None
    created_at: datetime


class EventDetailOut(BaseModel):
    id: int
    slug: str
    title: str
    description: str | None = None
    city: str | None = None
    location: str | None = None
    venue: str | None = None
    disciplines: str | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    status: str
    created_at: datetime
    updated_at: datetime
    categories_count: int = 0
    participants_count: int = 0
    documents_count: int = 0
    officials_count: int = 0
    training_slots_count: int = 0
    archived: bool = False


class ParticipantListResponse(BaseModel):
    items: list[ParticipantOut]
    total: int


class CategoryListResponse(BaseModel):
    items: list[CategoryOut]
    total: int


class DocumentListResponse(BaseModel):
    items: list[DocumentOut]
    total: int


class OfficialOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    sort_order: int
    full_name: str
    position: str
    region: str | None = None
    judge_category: str | None = None
    notes: str | None = None
    user_id: int | None = None
    created_at: datetime


class OfficialListResponse(BaseModel):
    items: list[OfficialOut]
    total: int


class TrainingSlotOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    discipline: str
    venue: str | None = None
    slot_date: date
    slot_time: str | None = None
    status: str
    athlete_name: str | None = None
    notes: str | None = None
    sort_order: int

    @field_validator("slot_time", mode="before")
    @classmethod
    def _time_to_str(cls, value: Any) -> str | None:
        if value is None:
            return None
        if isinstance(value, time):
            return value.strftime("%H:%M")
        text = str(value)
        if len(text) >= 5 and text[2] == ":":
            return text[:5]
        return text


class TrainingSlotListResponse(BaseModel):
    items: list[TrainingSlotOut]
    total: int


class ScheduleHint(BaseModel):
    summary: str
    notes: list[str] = Field(default_factory=list)


class ChecklistItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    code: str
    title: str
    is_done: bool
    sort_order: int
    done_at: datetime | None = None
    done_by_user_id: int | None = None
    created_at: datetime


class ChecklistListResponse(BaseModel):
    items: list[ChecklistItemOut]
    total: int
    done_count: int


class ChecklistUpdate(BaseModel):
    is_done: bool


class SportRoundOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    category_id: int
    discipline_code: str | None = None
    round_kind: str
    code: str
    title_ru: str
    sort_order: int
    status: str
    rules_pack_id: str
    bracket_pack_id: str | None = None
    bracket_version: str | None = None
    lcq_enabled: bool | None = None
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


class SportRoundCreate(BaseModel):
    category_id: int
    round_kind: str = Field(
        ...,
        pattern=r"^(qualification|lcq|quarterfinal|semifinal|final)$",
    )
    code: str = Field(..., min_length=1, max_length=64)
    title_ru: str = Field(..., min_length=1, max_length=255)
    rules_pack_id: str = Field(..., min_length=1, max_length=64)
    discipline_code: str | None = Field(default=None, max_length=64)
    sort_order: int = Field(default=0, ge=0, le=9999)
    bracket_pack_id: str | None = Field(default=None, max_length=64)
    bracket_version: str | None = Field(default=None, max_length=32)
    lcq_enabled: bool | None = None
    notes: str | None = Field(default=None, max_length=2000)


class SportRoundListResponse(BaseModel):
    items: list[SportRoundOut]
    total: int


class FormNextRoundFromPlaces(BaseModel):
    source_sport_round_id: int
    target_round_kind: str = Field(
        ...,
        pattern=r"^(qualification|lcq|quarterfinal|semifinal|final)$",
    )
    code: str = Field(..., min_length=1, max_length=64)
    title_ru: str = Field(..., min_length=1, max_length=255)
    rules_pack_id: str = Field(..., min_length=1, max_length=64)
    bracket_pack_id: str = Field(..., min_length=1, max_length=64)
    participant_count: int = Field(..., ge=1, le=256)
    extra_participant_ids: list[int] = Field(default_factory=list)


class FormNextRoundOut(BaseModel):
    target_sport_round_id: int
    advanced_participant_ids: list[int]
    heat_ids: list[int]


class BracketPlanOut(BaseModel):
    """План кругов для N участников (DRAFT-пакеты №808 / IWWF Appendix B)."""

    pack_id: str
    participant_count: int
    supported: bool
    message_ru: str
    lcq_decision_owner: str = "chief_judge"
    lcq_optional: bool = True
    entry: dict | None = None
    notes: list[str] = []


class HeatOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    category_id: int | None = None
    # CHAMP-03: null = legacy / без круга (не авто-квалификация)
    sport_round_id: int | None = None
    code: str
    title: str
    heat_number: int
    scheduled_at: datetime | None = None
    status: str
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


class HeatCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=64)
    title: str = Field(..., min_length=1, max_length=255)
    heat_number: int = Field(default=1, ge=1, le=9999)
    category_id: int | None = None
    sport_round_id: int | None = None
    scheduled_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=2000)


class HeatStatusUpdate(BaseModel):
    status: str = Field(..., pattern=r"^(planned|ready|on_water|completed|cancelled)$")


class HeatListResponse(BaseModel):
    items: list[HeatOut]
    total: int


class StartListEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    heat_id: int
    event_id: int
    participant_id: int
    start_order: int
    bib_number: str | None = None
    status: str
    checked_in_at: datetime | None = None
    ready_at: datetime | None = None
    on_water_at: datetime | None = None
    completed_at: datetime | None = None
    notes: str | None = None
    created_at: datetime


class StartListEntryCreate(BaseModel):
    participant_id: int
    start_order: int = Field(..., ge=1, le=9999)
    bib_number: str | None = Field(default=None, max_length=32)


class StartListStatusUpdate(BaseModel):
    status: str = Field(
        ...,
        pattern=r"^(scheduled|checked_in|ready|on_water|completed|dns|dnf)$",
    )


class StartListResponse(BaseModel):
    items: list[StartListEntryOut]
    total: int


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    heat_id: int
    start_list_entry_id: int
    participant_id: int
    attempt_no: int
    status: str
    started_at: datetime | None = None
    finished_at: datetime | None = None
    notes: str | None = None
    created_at: datetime


class RunListResponse(BaseModel):
    items: list[RunOut]
    total: int


class StartListFillRequest(BaseModel):
    category_id: int | None = None


class ResultOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    participant_id: int
    heat_id: int | None = None
    run_id: int | None = None
    category_id: int | None = None
    attempt_no: int
    status: str
    score: float | None = None
    place: int | None = None
    notes: str | None = None
    published_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ResultDraftCreate(BaseModel):
    participant_id: int
    score: float | None = None
    place: int | None = Field(default=None, ge=1, le=9999)
    heat_id: int | None = None
    run_id: int | None = None
    attempt_no: int = Field(default=1, ge=1, le=99)
    notes: str | None = Field(default=None, max_length=2000)


class ResultStatusUpdate(BaseModel):
    status: str = Field(..., pattern=r"^(draft|verified|published|void)$")


class ResultListResponse(BaseModel):
    items: list[ResultOut]
    total: int


class ResultHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    result_id: int
    event_id: int
    from_status: str | None = None
    to_status: str
    score: float | None = None
    place: int | None = None
    actor_user_id: int | None = None
    note: str | None = None
    created_at: datetime


class ResultHistoryListResponse(BaseModel):
    items: list[ResultHistoryOut]
    total: int
