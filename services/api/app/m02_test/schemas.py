"""Pydantic request/response models for the standalone M02-TEST FastAPI app."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.m02_test.typed_ref import TypedRef


class TypedRefBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issuer: str = Field(..., min_length=1, max_length=128)
    entity_type: str = Field(..., min_length=1)
    local_id: str
    tenant_id: str = Field(..., min_length=1, max_length=128)


class SessionIssueRequest(BaseModel):
    """Synthetic login: TypedRef + possession credential (not TypedRef alone)."""

    model_config = ConfigDict(extra="forbid")

    actor: dict[str, Any]
    credential: str = Field(..., min_length=1)


class SessionIssueResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    actor: TypedRef
    tenant_id: str


class ResolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: dict[str, Any]
    actor: dict[str, Any] | None = None
    requester_tenant_id: str | None = None


class ResolveResponse(BaseModel):
    source: TypedRef
    target: TypedRef | None = None
    link_status: str | None = None
    confirmed_by: str | None = None
    confirmed_at: str | None = None
    person_id: TypedRef | None = None


class ResourceReadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resource_ref: TypedRef
    # Optional hint: must match principal tenant and resource_ref.tenant_id.
    resource_tenant_id: str | None = None
    event_id: str | None = None
    actor: dict[str, Any] | None = None
    requester_tenant_id: str | None = None


class ResourceReadResponse(BaseModel):
    issuer: str
    entity_type: str
    local_id: str
    tenant_id: str
    title: str
    event_id: str


class ErrorBody(BaseModel):
    error: dict[str, str]
