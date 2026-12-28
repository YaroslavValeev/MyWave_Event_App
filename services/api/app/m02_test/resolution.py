"""Tenant-scoped ID mapping resolution for M02-TEST (P1-02 hardened).

- Source and target tenants must both match the requester tenant.
- Confirmed requires confirmed_by, confirmed_at (not in the future), and a
  valid active ConfirmationEvidenceRow reference.
- Target must exist in EntityRegistry with status active (not missing/revoked).
- Cross-tenant existence oracle: consistent denial without leaking existence.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.m02_test.models import ConfirmationEvidenceRow, EntityRegistryRow, IdMappingRow
from app.m02_test.typed_ref import BareIdError, TypedRef, parse_typed_ref, reject_bare_id

SAFE_DENIAL_CODE = "access_denied"
SAFE_DENIAL_MESSAGE = "access denied"


class MappingNotFoundError(LookupError):
    def __init__(self, message: str = "no mapping for typed ref in this tenant") -> None:
        super().__init__(message)
        self.code = "mapping_not_found"
        self.message = message


class TenantScopeError(PermissionError):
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
    def __init__(self, message: str = "person_id must not be issued without confirmed link") -> None:
        super().__init__(message)
        self.code = "person_id_unconfirmed"
        self.message = message


class MappingStatusError(PermissionError):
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
    confirmation_evidence_id: str | None = None


def _now(at: datetime | None = None) -> datetime:
    if at is not None:
        if at.tzinfo is None:
            return at.replace(tzinfo=timezone.utc)
        return at
    return datetime.now(timezone.utc)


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
        confirmation_evidence_id=row.confirmation_evidence_id,
    )


def _assert_target_active(session: Session, row: IdMappingRow) -> None:
    target = (
        session.query(EntityRegistryRow)
        .filter(
            EntityRegistryRow.issuer == row.target_issuer,
            EntityRegistryRow.entity_type == row.target_entity_type,
            EntityRegistryRow.local_id == row.target_local_id,
            EntityRegistryRow.tenant_id == row.target_tenant_id,
        )
        .one_or_none()
    )
    if target is None:
        raise MappingStatusError(
            "target_missing",
            "mapping target is missing from entity registry",
        )
    if target.status == "revoked":
        raise MappingStatusError(
            "target_revoked",
            "mapping target is revoked",
        )
    if target.status != "active":
        raise MappingStatusError(
            "target_inactive",
            f"mapping target status is {target.status}",
        )


def _assert_confirmation_evidence(
    session: Session,
    row: IdMappingRow,
    *,
    at: datetime | None = None,
) -> None:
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

    moment = _now(at)
    confirmed_at = row.confirmed_at
    if confirmed_at.tzinfo is None:
        confirmed_at = confirmed_at.replace(tzinfo=timezone.utc)
    if confirmed_at > moment:
        raise MappingStatusError(
            "confirmation_in_future",
            "confirmed_at must not be in the future",
        )

    if not row.confirmation_evidence_id or not str(row.confirmation_evidence_id).strip():
        raise MappingStatusError(
            "confirmation_evidence_missing",
            "confirmation_evidence_id is required for confirmed mappings",
        )
    if not row.mapping_id or not str(row.mapping_id).strip():
        raise MappingStatusError(
            "confirmation_evidence_invalid",
            "mapping_id is required for confirmed mappings",
        )

    evidence = (
        session.query(ConfirmationEvidenceRow)
        .filter(ConfirmationEvidenceRow.evidence_id == row.confirmation_evidence_id)
        .one_or_none()
    )
    if evidence is None:
        raise MappingStatusError(
            "confirmation_evidence_invalid",
            "confirmation evidence record not found",
        )
    if evidence.tenant_id != row.tenant_id:
        raise MappingStatusError(
            "confirmation_evidence_invalid",
            "confirmation evidence tenant mismatch",
        )
    if evidence.status == "revoked":
        raise MappingStatusError(
            "confirmation_evidence_revoked",
            "confirmation evidence is revoked",
        )
    if evidence.status != "active":
        raise MappingStatusError(
            "confirmation_evidence_invalid",
            f"confirmation evidence status is {evidence.status}",
        )

    if not evidence.mapping_id or evidence.mapping_id != row.mapping_id:
        raise MappingStatusError(
            "confirmation_evidence_invalid",
            "confirmation evidence is not bound to this mapping_id",
        )
    if not (
        evidence.source_issuer == row.issuer
        and evidence.source_entity_type == row.entity_type
        and evidence.source_local_id == row.local_id
        and evidence.source_tenant_id == row.tenant_id
        and evidence.target_issuer == row.target_issuer
        and evidence.target_entity_type == row.target_entity_type
        and evidence.target_local_id == row.target_local_id
        and evidence.target_tenant_id == row.target_tenant_id
    ):
        raise MappingStatusError(
            "confirmation_evidence_invalid",
            "confirmation evidence TypedRef pair does not match mapping",
        )

    if evidence.issued_at is None:
        raise MappingStatusError(
            "confirmation_evidence_invalid",
            "confirmation evidence issued_at is required",
        )
    issued_at = evidence.issued_at
    if issued_at.tzinfo is None:
        # SQLite may drop tzinfo; treat stored values as UTC rather than reject seed.
        issued_at = issued_at.replace(tzinfo=timezone.utc)
    if issued_at > moment:
        raise MappingStatusError(
            "confirmation_evidence_invalid",
            "confirmation evidence issued_at must not be in the future",
        )

    if evidence.valid_to is not None:
        vt = evidence.valid_to if evidence.valid_to.tzinfo else evidence.valid_to.replace(
            tzinfo=timezone.utc
        )
        if issued_at > vt:
            raise MappingStatusError(
                "confirmation_evidence_invalid",
                "confirmation evidence issued_at must be <= valid_to",
            )
        if moment > vt:
            raise MappingStatusError(
                "confirmation_evidence_expired",
                "confirmation evidence has expired",
            )


def resolve_mapping(
    session: Session,
    *,
    source: Any,
    requester_tenant_id: str,
    require_confirmed: bool = True,
    at: datetime | None = None,
) -> MappingResult:
    reject_bare_id(source)
    ref = parse_typed_ref(source)

    if not requester_tenant_id or not str(requester_tenant_id).strip():
        raise BareIdError("requester tenant_id is required")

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
        raise MappingNotFoundError()

    if row.target_tenant_id != requester_tenant_id:
        raise TenantScopeError()
    if row.tenant_id != row.target_tenant_id:
        raise TenantScopeError()

    if require_confirmed:
        _assert_confirmation_evidence(session, row, at=at)
        _assert_target_active(session, row)

    return _row_to_result(row)


def expose_person_id(result: MappingResult) -> TypedRef:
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
    if not result.confirmation_evidence_id:
        raise PersonIdProtectionError("confirmation_evidence_id required to expose person_id")

    if result.target.entity_type == "person_id":
        return result.target
    return result.source
