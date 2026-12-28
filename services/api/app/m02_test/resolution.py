"""Tenant-scoped ID mapping resolution for M02-TEST (P1-02 hardened).

- Source and target tenants must both match the requester tenant.
- Unconfirmed / revoked / rejected links are rejected.
- ``confirmed`` requires both ``confirmed_by`` and ``confirmed_at``.
- Cross-tenant existence oracle: consistent denial without leaking whether a
  record exists in another tenant.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.m02_test.models import IdMappingRow
from app.m02_test.typed_ref import BareIdError, TypedRef, parse_typed_ref, reject_bare_id

# Uniform denial code/message used for cross-tenant non-disclosure.
SAFE_DENIAL_CODE = "access_denied"
SAFE_DENIAL_MESSAGE = "access denied"


class MappingNotFoundError(LookupError):
    """Mapping absent in the requester's tenant (safe to expose as 404)."""

    def __init__(self, message: str = "no mapping for typed ref in this tenant") -> None:
        super().__init__(message)
        self.code = "mapping_not_found"
        self.message = message


class TenantScopeError(PermissionError):
    """Raised when resolution would leak another tenant's link.

    Always uses a uniform message so callers cannot distinguish
    "exists elsewhere" from other cross-tenant denials.
    """

    def __init__(
        self,
        message: str = SAFE_DENIAL_MESSAGE,
        *,
        code: str = SAFE_DENIAL_CODE,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class PersonIdProtectionError(PermissionError):
    """Raised when person_id is requested without a confirmed link."""

    def __init__(self, message: str = "person_id must not be issued without confirmed link") -> None:
        super().__init__(message)
        self.code = "person_id_unconfirmed"
        self.message = message


class MappingStatusError(PermissionError):
    """Unconfirmed / revoked / incomplete confirmation evidence."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class MappingResult:
    source: TypedRef
    target: TypedRef
    link_status: str
    confirmed_by: str | None
    confirmed_at: str | None


def _row_to_result(row: IdMappingRow) -> MappingResult:
    source = TypedRef(
        issuer=row.issuer,
        entity_type=row.entity_type,
        local_id=row.local_id,
        tenant_id=row.tenant_id,
    )
    target = TypedRef(
        issuer=row.target_issuer,
        entity_type=row.target_entity_type,
        local_id=row.target_local_id,
        tenant_id=row.target_tenant_id,
    )
    confirmed_at = row.confirmed_at.isoformat() if row.confirmed_at else None
    return MappingResult(
        source=source,
        target=target,
        link_status=row.link_status,
        confirmed_by=row.confirmed_by,
        confirmed_at=confirmed_at,
    )


def _assert_confirmation_evidence(row: IdMappingRow) -> None:
    status = row.link_status
    if status in {"pending", "rejected", "revoked"}:
        raise MappingStatusError(
            "link_not_confirmed",
            f"mapping link status is {status}; confirmed link required",
        )
    if status != "confirmed":
        raise MappingStatusError(
            "link_not_confirmed",
            f"mapping link status is {status}; confirmed link required",
        )
    if not row.confirmed_by or not str(row.confirmed_by).strip():
        raise MappingStatusError(
            "confirmation_evidence_missing",
            "confirmed_by is required for confirmed mappings",
        )
    if row.confirmed_at is None:
        raise MappingStatusError(
            "confirmation_evidence_missing",
            "confirmed_at is required for confirmed mappings",
        )


def resolve_mapping(
    session: Session,
    *,
    source: Any,
    requester_tenant_id: str,
    require_confirmed: bool = True,
) -> MappingResult:
    """Resolve a mapping strictly within ``requester_tenant_id``.

    Never returns links belonging to another tenant. Bare IDs are rejected.
    Target tenant must also equal requester tenant (no cross-tenant targets).
    """
    reject_bare_id(source)
    ref = parse_typed_ref(source)

    if not requester_tenant_id or not str(requester_tenant_id).strip():
        raise BareIdError("requester tenant_id is required")

    # Source tenant must match requester — uniform denial (no existence leak).
    if ref.tenant_id != requester_tenant_id:
        raise TenantScopeError()

    row = (
        session.query(IdMappingRow)
        .filter(
            IdMappingRow.issuer == ref.issuer,
            IdMappingRow.entity_type == ref.entity_type,
            IdMappingRow.local_id == ref.normalized_local_id(),
            IdMappingRow.tenant_id == requester_tenant_id,
        )
        .one_or_none()
    )
    if row is None:
        # Probe whether a colliding key exists under another tenant — but NEVER
        # reveal that fact. Always raise the same TenantScopeError OR a safe
        # MappingNotFoundError consistently.
        #
        # Policy (P1-02): if the source TypedRef claims this tenant and no row
        # exists here, return mapping_not_found (same for missing-elsewhere).
        # Do not run a cross-tenant probe that changes the error class.
        raise MappingNotFoundError()

    # Target tenant must match requester — forbid cross-tenant target mappings.
    if row.target_tenant_id != requester_tenant_id:
        raise TenantScopeError()

    # Also require source row tenant == target tenant for defense in depth.
    if row.tenant_id != row.target_tenant_id:
        raise TenantScopeError()

    if require_confirmed:
        _assert_confirmation_evidence(row)

    return _row_to_result(row)


def expose_person_id(result: MappingResult) -> TypedRef:
    """Return person_id target only when link is confirmed with evidence."""
    if result.target.entity_type != "person_id" and result.source.entity_type != "person_id":
        return result.target

    if result.link_status != "confirmed":
        raise PersonIdProtectionError(
            "person_id must not be issued or exposed unless linking is confirmed"
        )
    if not result.confirmed_by or not str(result.confirmed_by).strip():
        raise PersonIdProtectionError("confirmed_by required to expose person_id")
    if not result.confirmed_at:
        raise PersonIdProtectionError("confirmed_at required to expose person_id")

    if result.target.entity_type == "person_id":
        return result.target
    return result.source
