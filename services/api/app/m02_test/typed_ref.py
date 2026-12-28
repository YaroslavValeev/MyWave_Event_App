"""TypedRef contract and bare-ID rejection for M02-TEST."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.m02_test.constants import ENTITY_TYPES


class TypedRef(BaseModel):
    """Canonical typed reference: issuer + entity_type + local_id + tenant_id."""

    model_config = ConfigDict(extra="forbid")

    issuer: str = Field(..., min_length=1, max_length=128)
    entity_type: str = Field(..., min_length=1, max_length=64)
    local_id: str | int
    tenant_id: str = Field(..., min_length=1, max_length=128)

    @field_validator("entity_type")
    @classmethod
    def _known_entity_type(cls, value: str) -> str:
        if value not in ENTITY_TYPES:
            raise ValueError(f"unknown entity_type: {value}")
        return value

    @field_validator("local_id")
    @classmethod
    def _non_empty_local_id(cls, value: str | int) -> str | int:
        if isinstance(value, str) and not value.strip():
            raise ValueError("local_id must be non-empty")
        return value

    def normalized_local_id(self) -> str:
        return str(self.local_id)

    def key(self) -> tuple[str, str, str, str]:
        return (self.issuer, self.entity_type, self.normalized_local_id(), self.tenant_id)

    def as_dict(self) -> dict[str, str | int]:
        return {
            "issuer": self.issuer,
            "entity_type": self.entity_type,
            "local_id": self.local_id,
            "tenant_id": self.tenant_id,
        }


class BareIdError(ValueError):
    """Raised when a caller presents a bare ID without issuer/tenant."""


_BARE_ID_KEYS = frozenset(
    {
        "person_id",
        "user_id",
        "athlete_id",
        "club_id",
        "organization_id",
        "tenant_id",
        "legal_entity_id",
        "event_id",
        "calendar_event_id",
        "spot_id",
        "installation_id",
        "operator_id",
        "document_id",
        "id",
        "local_id",
    }
)


def reject_bare_id(payload: Any) -> None:
    """Reject bare ID shapes (e.g. ``{\"user_id\": 7}``) for resolution/access.

    A payload is bare when it lacks a complete TypedRef and only supplies a
    naked identity field.
    """
    if payload is None:
        raise BareIdError("identity payload is required")

    if isinstance(payload, TypedRef):
        return

    if not isinstance(payload, dict):
        raise BareIdError("identity must be a TypedRef object")

    has_issuer = bool(payload.get("issuer"))
    has_tenant = bool(payload.get("tenant_id"))
    has_entity = bool(payload.get("entity_type"))
    has_local = payload.get("local_id") is not None

    if has_issuer and has_tenant and has_entity and has_local:
        return

    bare_keys = [k for k in payload if k in _BARE_ID_KEYS]
    if bare_keys and not (has_issuer and has_tenant):
        raise BareIdError(
            f"bare ID rejected: fields {bare_keys} without issuer and tenant_id"
        )

    missing = [
        name
        for name, ok in (
            ("issuer", has_issuer),
            ("entity_type", has_entity),
            ("local_id", has_local),
            ("tenant_id", has_tenant),
        )
        if not ok
    ]
    raise BareIdError(f"incomplete TypedRef, missing: {', '.join(missing)}")


def parse_typed_ref(payload: Any) -> TypedRef:
    """Parse and validate a TypedRef; never accept bare IDs."""
    reject_bare_id(payload)
    if isinstance(payload, TypedRef):
        return payload
    return TypedRef.model_validate(payload)


class ActorContext(BaseModel):
    """Request actor identity for authz checks."""

    model_config = ConfigDict(extra="forbid")

    actor: TypedRef

    @model_validator(mode="before")
    @classmethod
    def _coerce(cls, data: Any) -> Any:
        if isinstance(data, dict) and "actor" not in data and "issuer" in data:
            return {"actor": data}
        return data
