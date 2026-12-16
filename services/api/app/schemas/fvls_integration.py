"""Pydantic schemas for FVLS Contract phases B–E."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ContractBindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    purpose: str
    contract_ref: str
    status: str
    version: str
    required_for_eligibility: bool
    created_at: datetime
    updated_at: datetime


class ContractPackResponse(BaseModel):
    items: list[ContractBindingOut]
    total: int


class BindingStatusUpdate(BaseModel):
    status: str = Field(..., pattern="^(draft|signed|void)$")


class GuardianLinkCreate(BaseModel):
    minor_user_id: int
    guardian_user_id: int
    relation: str = "parent"


class GuardianLinkOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    minor_user_id: int
    guardian_user_id: int
    relation: str
    status: str
    created_at: datetime
    updated_at: datetime


class EligibilityDecisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    participant_id: int
    allowed: bool
    legal_basis_code: str | None
    reason: str
    decided_at: datetime


class DelegationCreate(BaseModel):
    org_name: str = Field(..., min_length=1, max_length=255)
    participant_ids: list[int] = Field(default_factory=list)


class DelegationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    org_name: str
    status: str
    created_by_user_id: int | None
    created_at: datetime


class MediaPermitCreate(BaseModel):
    holder_name: str = Field(..., min_length=1, max_length=255)
    role: str = Field(..., pattern="^(photo|camera|broadcast)$")
    scope: str = "venue"
    contract_ref: str | None = None


class MediaPermitOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    holder_name: str
    role: str
    scope: str
    contract_ref: str | None
    status: str
    created_at: datetime


class OutboxOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    system: str
    event_id: int | None
    kind: str
    status: str
    idempotency_key: str
    created_at: datetime


class OutboundPushResponse(BaseModel):
    items: list[OutboxOut]
    total: int


class CancelRequest(BaseModel):
    reason: str = Field(..., min_length=1, max_length=512)


class CancelCaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event_id: int
    reason: str
    cascade_status: str
    created_by_user_id: int | None
    created_at: datetime
    closed_at: datetime | None
