"""Tenant-scoped ID mapping resolution for M02-TEST."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.m02_test.models import IdMappingRow
from app.m02_test.typed_ref import BareIdError, TypedRef, parse_typed_ref, reject_bare_id


class MappingNotFoundError(LookupError):
    pass


class TenantScopeError(PermissionError):
    """Raised when resolution would leak another tenant's link."""


class PersonIdProtectionError(PermissionError):
    """Raised when person_id is requested without a confirmed link."""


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


def resolve_mapping(
    session: Session,
    *,
    source: Any,
    requester_tenant_id: str,
) -> MappingResult:
    """Resolve a mapping strictly within ``requester_tenant_id``.

    Never returns links belonging to another tenant. Bare IDs are rejected.
    """
    reject_bare_id(source)
    ref = parse_typed_ref(source)

    if not requester_tenant_id:
        raise BareIdError("requester tenant_id is required")

    if ref.tenant_id != requester_tenant_id:
        raise TenantScopeError(
            "issuer/tenant mismatch: source tenant_id does not match requester tenant"
        )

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
        # Explicitly do not fall back to other tenants even if local_id collides.
        other = (
            session.query(IdMappingRow)
            .filter(
                IdMappingRow.issuer == ref.issuer,
                IdMappingRow.entity_type == ref.entity_type,
                IdMappingRow.local_id == ref.normalized_local_id(),
            )
            .all()
        )
        if other:
            raise TenantScopeError(
                "mapping exists only under a different tenant; access denied"
            )
        raise MappingNotFoundError("no mapping for typed ref in this tenant")

    return _row_to_result(row)


def expose_person_id(result: MappingResult) -> TypedRef:
    """Return person_id target only when link is confirmed."""
    if result.target.entity_type != "person_id" and result.source.entity_type != "person_id":
        return result.target

    if result.link_status != "confirmed":
        raise PersonIdProtectionError(
            "person_id must not be issued or exposed unless linking is confirmed"
        )
    if result.target.entity_type == "person_id":
        return result.target
    return result.source
