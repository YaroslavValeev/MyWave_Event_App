"""TypedRef contract and bare-ID rejection for M02-TEST.

Pydantic ↔ JSON Schema parity rules (P1-02):
- ``local_id`` may be a non-boolean ``int`` or a non-empty ``str`` (max 128).
  Python ``bool`` is a subclass of ``int`` and MUST be rejected (no ``True``→``1``).
- Lookup keys canonicalize via ``normalized_local_id()`` = ``str(local_id)``.
  Therefore int ``7`` and str ``"7"`` intentionally share one canonical key;
  this is documented and tested (not a silent accidental collision).
- ``issuer`` / ``tenant_id``: non-empty after strip, max 128, no whitespace-only.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.m02_test.constants import ENTITY_TYPES

_LOCAL_ID_MAX = 128
_ISSUER_TENANT_MAX = 128


def _reject_bool(value: Any, field_name: str) -> None:
    # bool is a subclass of int — must reject before any int coercion.
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must not be a boolean")


def _validate_issuer_or_tenant(value: str, field_name: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")
    if value != value.strip():
        raise ValueError(f"{field_name} must not have leading/trailing whitespace")
    if not value.strip():
        raise ValueError(f"{field_name} must be non-empty")
    if len(value) > _ISSUER_TENANT_MAX:
        raise ValueError(f"{field_name} must be at most {_ISSUER_TENANT_MAX} characters")
    # Disallow pure whitespace / control-only after strip already covered;
    # also reject embedded newlines for schema parity with pattern-ish intent.
    if any(ch.isspace() for ch in value):
        # Allow internal spaces only if we want — review asked for whitespace-only
        # rejection. Internal spaces in issuer IDs are unusual; reject any whitespace.
        raise ValueError(f"{field_name} must not contain whitespace")
    return value


class TypedRef(BaseModel):
    """Canonical typed reference: issuer + entity_type + local_id + tenant_id."""

    model_config = ConfigDict(extra="forbid")

    issuer: str = Field(..., min_length=1, max_length=_ISSUER_TENANT_MAX)
    entity_type: str = Field(..., min_length=1, max_length=64)
    local_id: str | int
    tenant_id: str = Field(..., min_length=1, max_length=_ISSUER_TENANT_MAX)

    @field_validator("issuer", "tenant_id", mode="before")
    @classmethod
    def _issuer_tenant(cls, value: Any, info) -> str:  # type: ignore[no-untyped-def]
        _reject_bool(value, info.field_name)
        if not isinstance(value, str):
            raise ValueError(f"{info.field_name} must be a string")
        return _validate_issuer_or_tenant(value, info.field_name)

    @field_validator("entity_type")
    @classmethod
    def _known_entity_type(cls, value: str) -> str:
        if value not in ENTITY_TYPES:
            raise ValueError(f"unknown entity_type: {value}")
        return value

    @field_validator("local_id", mode="before")
    @classmethod
    def _strict_local_id(cls, value: Any) -> str | int:
        _reject_bool(value, "local_id")
        if isinstance(value, int):
            # Canonical decimal form length check (no leading zeros concern for int).
            as_str = str(value)
            if len(as_str) > _LOCAL_ID_MAX:
                raise ValueError(f"local_id must be at most {_LOCAL_ID_MAX} characters")
            return value
        if isinstance(value, str):
            if not value.strip():
                raise ValueError("local_id must be non-empty")
            if len(value) > _LOCAL_ID_MAX:
                raise ValueError(f"local_id must be at most {_LOCAL_ID_MAX} characters")
            return value
        raise ValueError("local_id must be a string or integer (not boolean)")

    def normalized_local_id(self) -> str:
        """Canonical lookup key form.

        Explicit policy (P1-02): int ``7`` and str ``\"7\"`` normalize to the
        same key ``\"7\"``. Callers that need type-preserving equality must
        compare ``local_id`` directly, not the normalized key.
        """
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
    """Request actor identity for authz checks (service-layer only)."""

    model_config = ConfigDict(extra="forbid")

    actor: TypedRef

    @model_validator(mode="before")
    @classmethod
    def _coerce(cls, data: Any) -> Any:
        if isinstance(data, dict) and "actor" not in data and "issuer" in data:
            return {"actor": data}
        return data
