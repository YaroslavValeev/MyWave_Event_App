"""Judge scoring schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class JudgeAssignmentCreate(BaseModel):
    judge_user_id: int | None = None
    judge_email: str | None = Field(default=None, max_length=320)
    heat_id: int | None = None


class JudgeAssignmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    heat_id: int | None = None
    judge_user_id: int
    assigned_by_user_id: int
    created_at: datetime


class JudgeAssignmentListResponse(BaseModel):
    items: list[JudgeAssignmentOut]
    total: int


class JudgeScoreSubmit(BaseModel):
    participant_id: int
    heat_id: int | None = None
    attempt_no: int = Field(default=1, ge=1, le=10)
    criteria: dict[str, float]
    notes: str | None = Field(default=None, max_length=2000)
    engine: str | None = Field(default=None, max_length=64)
    expected_version: int | None = Field(
        default=None,
        ge=1,
        description="Optimistic lock: required when updating an existing sheet",
    )
    idempotency_key: str | None = Field(default=None, max_length=128)


class JudgeScoreOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    participant_id: int
    heat_id: int | None = None
    judge_user_id: int
    attempt_no: int
    engine: str
    criteria: dict[str, float]
    total: float
    notes: str | None = None
    version: int = 1
    idempotency_key: str | None = None
    created_at: datetime
    updated_at: datetime


class JudgeScoreListResponse(BaseModel):
    items: list[JudgeScoreOut]
    total: int


class AggregateScoresRequest(BaseModel):
    participant_id: int
    heat_id: int | None = None
    attempt_no: int = Field(default=1, ge=1, le=10)
    write_result_draft: bool = True
    place: int | None = Field(default=None, ge=1)


class AggregateScoresOut(BaseModel):
    engine: str
    panel_score: float
    judge_count: int
    judge_totals: list[float]
    result_id: int | None = None
    detail: dict[str, Any]


class ScoringEngineMetaOut(BaseModel):
    engine: str
    criteria: list[str]
    criteria_labels_ru: dict[str, str]
    aggregation: str
    drop_extremes_if_judges_ge: int | None = None
    best_of_runs: bool = False
    placement_overrides_score: bool = False
    min_score: float = 0
    max_score: float = 100
    score_step: float = 0.1
    rules_pack: str | None = None
    scale_source: str | None = None
    scale_note: str | None = None
