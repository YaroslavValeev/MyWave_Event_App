"""Local synthetic Knowledge adapter (no external HTTP / network).

Two independent axes: ``verification_status`` says whether provenance was
checked; ``currency_status`` says whether the version may still be used. Only
``VERIFIED`` + ``CURRENT`` from a non-revoked source backs a new submission;
historical versions stay readable through ``read_template_for_audit``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.p1_04_integration_contracts.constants import (
    CURRENCY_CURRENT,
    CURRENCY_REVOKED,
    CURRENCY_SUPERSEDED,
    ISSUER_A,
    KNOWLEDGE_SOURCE_ID_A,
    KNOWLEDGE_SOURCE_ID_UNKNOWN,
    SYNTHETIC_MARKER,
    TEMPLATE_CONTENT_A,
    TEMPLATE_CONTENT_DEPRECATED,
    TEMPLATE_CONTENT_REVOKED,
    TEMPLATE_CONTENT_STALE,
    TEMPLATE_CONTENT_UNKNOWN,
    TEMPLATE_ID_A,
    TEMPLATE_ID_UNKNOWN,
    TENANT_A,
    VERIFICATION_DEPRECATED,
    VERIFICATION_UNKNOWN,
    VERIFICATION_VERIFIED,
)
from app.p1_04_integration_contracts.errors import (
    KnowledgeDigestMismatch,
    KnowledgeNotCurrent,
    KnowledgeRevoked,
    KnowledgeTemplateRejected,
    UnknownNotVerifiedError,
    VerificationPromotionDenied,
)
from app.p1_04_integration_contracts.hashing import canonical_json, sha256_canonical
from app.p1_04_integration_contracts.models import KnowledgeSourceRow, KnowledgeTemplateRow
from app.p1_04_integration_contracts.schemas import (
    KnowledgeTemplateRef,
    TypedRef,
    assert_slot_entity_type,
    assert_verified_required,
    refuse_unknown_to_verified,
)


@dataclass(frozen=True)
class KnowledgeAuditView:
    """Historical read. Deliberately not a row, so it cannot back a submission."""

    template_ref: TypedRef
    version_sha: str
    verification_status: str
    currency_status: str
    revoked_at: datetime | None
    source_revoked_at: datetime | None
    content: dict[str, Any]
    usable_for_submission: bool = False


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _source_ref(local_id: str) -> TypedRef:
    return TypedRef(
        issuer=ISSUER_A,
        entity_type="knowledge_source_id",
        local_id=local_id,
        tenant_id=TENANT_A,
    )


def _template_ref(local_id: str) -> TypedRef:
    return TypedRef(
        issuer=ISSUER_A, entity_type="template_id", local_id=local_id, tenant_id=TENANT_A
    )


def add_source(
    session: Session, source_ref: TypedRef, *, row_id: str, verification_status: str
) -> KnowledgeSourceRow:
    assert_slot_entity_type("source_ref", source_ref)
    row = KnowledgeSourceRow(
        row_id=row_id,
        issuer=source_ref.issuer,
        entity_type=source_ref.entity_type,
        local_id=source_ref.local_id,
        tenant_id=source_ref.tenant_id,
        verification_status=verification_status,
        revoked_at=None,
        synthetic_marker=SYNTHETIC_MARKER,
        is_synthetic=True,
    )
    session.add(row)
    session.flush()
    return row


def add_template_version(
    session: Session,
    template_ref: TypedRef,
    content: dict[str, Any],
    *,
    row_id: str,
    source_row_id: str,
    verification_status: str,
    currency_status: str = CURRENCY_CURRENT,
    revoked_at: datetime | None = None,
) -> KnowledgeTemplateRow:
    """Store one immutable version; its SHA is always computed from the content."""
    assert_slot_entity_type("template_ref", template_ref)
    row = KnowledgeTemplateRow(
        row_id=row_id,
        issuer=template_ref.issuer,
        entity_type=template_ref.entity_type,
        template_id=template_ref.local_id,
        tenant_id=template_ref.tenant_id,
        source_row_id=source_row_id,
        version_sha=sha256_canonical(content),
        verification_status=verification_status,
        currency_status=currency_status,
        revoked_at=revoked_at,
        content_json=canonical_json(content),
        synthetic_marker=SYNTHETIC_MARKER,
        is_synthetic=True,
    )
    session.add(row)
    session.flush()
    return row


def seed_knowledge_store(session: Session) -> None:
    """Seed one current verified version plus historical/revoked/unknown ones."""
    if session.get(KnowledgeSourceRow, "p1-04-know-src-verified") is not None:
        return
    add_source(
        session,
        _source_ref(KNOWLEDGE_SOURCE_ID_A),
        row_id="p1-04-know-src-verified",
        verification_status=VERIFICATION_VERIFIED,
    )
    add_source(
        session,
        _source_ref(KNOWLEDGE_SOURCE_ID_UNKNOWN),
        row_id="p1-04-know-src-unknown",
        verification_status=VERIFICATION_UNKNOWN,
    )
    template = _template_ref(TEMPLATE_ID_A)
    for row_id, content, verification, currency, revoked_at in (
        (
            "p1-04-know-row-verified",
            TEMPLATE_CONTENT_A,
            VERIFICATION_VERIFIED,
            CURRENCY_CURRENT,
            None,
        ),
        (
            "p1-04-know-row-stale",
            TEMPLATE_CONTENT_STALE,
            VERIFICATION_VERIFIED,
            CURRENCY_SUPERSEDED,
            None,
        ),
        (
            "p1-04-know-row-deprecated",
            TEMPLATE_CONTENT_DEPRECATED,
            VERIFICATION_DEPRECATED,
            CURRENCY_SUPERSEDED,
            None,
        ),
        (
            "p1-04-know-row-revoked",
            TEMPLATE_CONTENT_REVOKED,
            VERIFICATION_VERIFIED,
            CURRENCY_REVOKED,
            _now(),
        ),
    ):
        add_template_version(
            session,
            template,
            content,
            row_id=row_id,
            source_row_id="p1-04-know-src-verified",
            verification_status=verification,
            currency_status=currency,
            revoked_at=revoked_at,
        )
    add_template_version(
        session,
        _template_ref(TEMPLATE_ID_UNKNOWN),
        TEMPLATE_CONTENT_UNKNOWN,
        row_id="p1-04-know-row-unknown",
        source_row_id="p1-04-know-src-unknown",
        verification_status=VERIFICATION_UNKNOWN,
    )


def _find_version(
    session: Session, template_ref: TypedRef, version_sha: str
) -> tuple[KnowledgeTemplateRow, KnowledgeSourceRow]:
    """Lookup by the FULL TypedRef + SHA, with the digest recomputed from content."""
    assert_slot_entity_type("template_ref", template_ref)
    row = session.scalar(
        select(KnowledgeTemplateRow).where(
            KnowledgeTemplateRow.issuer == template_ref.issuer,
            KnowledgeTemplateRow.entity_type == template_ref.entity_type,
            KnowledgeTemplateRow.template_id == template_ref.local_id,
            KnowledgeTemplateRow.tenant_id == template_ref.tenant_id,
            KnowledgeTemplateRow.version_sha == version_sha,
        )
    )
    if row is None:
        raise KnowledgeTemplateRejected(
            f"no template for TypedRef local_id={template_ref.local_id!r} "
            f"issuer={template_ref.issuer!r} with this version_sha"
        )
    if sha256_canonical(template_content(row)) != row.version_sha:
        raise KnowledgeDigestMismatch("stored template content does not match version_sha")
    source = session.get(KnowledgeSourceRow, row.source_row_id)
    if (
        source is None
        or source.tenant_id != row.tenant_id
        or source.issuer != row.issuer
        or source.entity_type != "knowledge_source_id"
    ):
        raise KnowledgeTemplateRejected("template source is missing or foreign")
    return row, source


def resolve_template(
    session: Session,
    *,
    template_ref: TypedRef,
    version_sha: str,
    require_verified: bool = True,
) -> KnowledgeTemplateRow:
    """Resolve a version usable for a NEW submission. Never upgrades UNKNOWN."""
    row, source = _find_version(session, template_ref, version_sha)
    if row.currency_status == CURRENCY_REVOKED or row.revoked_at is not None:
        raise KnowledgeRevoked("template version is revoked")
    if source.revoked_at is not None:
        raise KnowledgeRevoked("knowledge source is revoked")
    if row.verification_status == VERIFICATION_DEPRECATED:
        raise KnowledgeTemplateRejected("deprecated template SHA rejected")
    if row.currency_status != CURRENCY_CURRENT:
        raise KnowledgeNotCurrent(
            f"template version is {row.currency_status}: readable for audit only"
        )
    if require_verified:
        if VERIFICATION_UNKNOWN in (row.verification_status, source.verification_status):
            raise UnknownNotVerifiedError(
                "UNKNOWN knowledge source cannot satisfy VERIFIED requirement"
            )
        assert_verified_required(row.verification_status)
        assert_verified_required(source.verification_status)
    return row


def resolve_template_ref(
    session: Session,
    ref: KnowledgeTemplateRef,
    *,
    require_verified: bool = True,
) -> KnowledgeTemplateRow:
    row = resolve_template(
        session,
        template_ref=ref.template_ref,
        version_sha=ref.version_sha,
        require_verified=require_verified,
    )
    # Caller-supplied status must not silently upgrade store status.
    refuse_unknown_to_verified(row.verification_status, ref.verification_status)
    if ref.verification_status != row.verification_status:
        raise VerificationPromotionDenied(
            "claimed verification_status does not match the Knowledge store"
        )
    return row


def read_template_for_audit(
    session: Session, template_ref: TypedRef, version_sha: str
) -> KnowledgeAuditView:
    """Read ANY stored version, including superseded and revoked ones."""
    row, source = _find_version(session, template_ref, version_sha)
    return KnowledgeAuditView(
        template_ref=template_ref,
        version_sha=row.version_sha,
        verification_status=row.verification_status,
        currency_status=row.currency_status,
        revoked_at=row.revoked_at,
        source_revoked_at=source.revoked_at,
        content=template_content(row),
    )


def supersede_current_version(
    session: Session, template_ref: TypedRef, content: dict[str, Any], *, row_id: str
) -> KnowledgeTemplateRow:
    """Publish a new verified version; the previous CURRENT becomes historical."""
    current = session.scalars(
        select(KnowledgeTemplateRow).where(
            KnowledgeTemplateRow.issuer == template_ref.issuer,
            KnowledgeTemplateRow.entity_type == template_ref.entity_type,
            KnowledgeTemplateRow.template_id == template_ref.local_id,
            KnowledgeTemplateRow.tenant_id == template_ref.tenant_id,
            KnowledgeTemplateRow.currency_status == CURRENCY_CURRENT,
        )
    ).one()
    current.currency_status = CURRENCY_SUPERSEDED
    session.flush()
    return add_template_version(
        session,
        template_ref,
        content,
        row_id=row_id,
        source_row_id=current.source_row_id,
        verification_status=VERIFICATION_VERIFIED,
    )


def revoke_template_version(
    session: Session, template_ref: TypedRef, version_sha: str, *, now: datetime | None = None
) -> None:
    row, _source = _find_version(session, template_ref, version_sha)
    if row.revoked_at is None:
        row.currency_status = CURRENCY_REVOKED
        row.revoked_at = now or _now()
        session.flush()


def revoke_source(
    session: Session, source_ref: TypedRef, *, now: datetime | None = None
) -> None:
    assert_slot_entity_type("source_ref", source_ref)
    source = session.scalar(
        select(KnowledgeSourceRow).where(
            KnowledgeSourceRow.issuer == source_ref.issuer,
            KnowledgeSourceRow.entity_type == source_ref.entity_type,
            KnowledgeSourceRow.local_id == source_ref.local_id,
            KnowledgeSourceRow.tenant_id == source_ref.tenant_id,
        )
    )
    if source is None:
        raise KnowledgeTemplateRejected("knowledge source not found")
    if source.revoked_at is None:
        source.revoked_at = now or _now()
        session.flush()


def promote_verification(from_status: str, to_status: str) -> None:
    """Explicit API used by tests — always denies UNKNOWN→VERIFIED."""
    refuse_unknown_to_verified(from_status, to_status)
    if from_status != to_status:
        # Other transitions are out of scope for this synthetic store.
        raise VerificationPromotionDenied(
            f"verification transition {from_status}→{to_status} not allowed in P1-04 store"
        )


def template_content(row: KnowledgeTemplateRow) -> dict[str, Any]:
    try:
        return json.loads(row.content_json)
    except ValueError as exc:
        raise KnowledgeDigestMismatch("stored template content is not valid JSON") from exc
