"""Pydantic request/response models for the standalone M02-TEST FastAPI app.

P1-02: request bodies must NOT carry ``actor`` or ``requester_tenant_id`` as
credentials. Identity comes from the server-issued Bearer session.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.m02_test.typed_ref import TypedRef


class TypedRefBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issuer: str = Field(..., min_length=1, max_length=128)
    entity_type: str = Field(..., min_length=1)
    local_id: str | int
    tenant_id: str = Field(..., min_length=1, max_length=128)


class SessionIssueRequest(BaseModel):
    """Synthetic login: select a seeded test account to receive a session token.

    This is a test-harness login only. After issuance, actor/tenant are bound
    to the token and cannot be overridden by subsequent request bodies.
    """

    model_config = ConfigDict(extra="forbid")

    actor: dict[str, Any]


class SessionIssueResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    actor: TypedRef
    tenant_id: str


class ResolveRequest(BaseModel):
    """Resolve a TypedRef mapping. Tenant/actor come from the Bearer principal."""

    model_config = ConfigDict(extra="forbid")

    source: dict[str, Any]
    # Optional spoof fields — accepted for negative tests but IGNORED by server.
    # Present so clients attempting impersonation still get a structured denial
    # rather than a validation 422 that would hide the authz check.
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
    """Read a protected resource. Actor comes from the Bearer principal."""

    model_config = ConfigDict(extra="forbid")

    resource_local_id: str = Field(..., min_length=1)
    resource_tenant_id: str | None = None
    event_id: str | None = None
    # Optional spoof fields — ignored by server (negative-test surface).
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
