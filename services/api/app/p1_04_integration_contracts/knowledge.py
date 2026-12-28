"""Local synthetic Knowledge adapter (no external HTTP / network)."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.p1_04_integration_contracts.constants import (
    SYNTHETIC_MARKER,
    TEMPLATE_ID_A,
    TEMPLATE_SHA_A,
    TEMPLATE_SHA_DEPRECATED,
    TEMPLATE_SHA_STALE,
    TENANT_A,
    ISSUER_A,
    VERIFICATION_DEPRECATED,
    VERIFICATION_UNKNOWN,
    VERIFICATION_VERIFIED,
)
from app.p1_04_integration_contracts.errors import (
    KnowledgeTemplateRejected,
    UnknownNotVerifiedError,
    VerificationPromotionDenied,
)
from app.p1_04_integration_contracts.models import KnowledgeTemplateRow
from app.p1_04_integration_contracts.schemas import (
    KnowledgeTemplateRef,
    assert_verified_required,
    refuse_unknown_to_verified,
)


def seed_knowledge_store(session: Session) -> None:
    """Seed verified + unknown + deprecated synthetic templates."""
    rows = [
        KnowledgeTemplateRow(
            row_id="p1-04-know-row-verified",
            template_id=TEMPLATE_ID_A,
            version_sha=TEMPLATE_SHA_A,
            verification_status=VERIFICATION_VERIFIED,
            content_json=json.dumps(
                {"title": "synthetic-requirements", "items": ["schedule", "venue"]},
                separators=(",", ":"),
            ),
            issuer=ISSUER_A,
            tenant_id=TENANT_A,
            synthetic_marker=SYNTHETIC_MARKER,
            is_synthetic=True,
        ),
        KnowledgeTemplateRow(
            row_id="p1-04-know-row-stale",
            template_id=TEMPLATE_ID_A,
            version_sha=TEMPLATE_SHA_STALE,
            verification_status=VERIFICATION_VERIFIED,
            content_json=json.dumps({"title": "stale", "items": []}, separators=(",", ":")),
            issuer=ISSUER_A,
            tenant_id=TENANT_A,
            synthetic_marker=SYNTHETIC_MARKER,
            is_synthetic=True,
        ),
        KnowledgeTemplateRow(
            row_id="p1-04-know-row-deprecated",
            template_id=TEMPLATE_ID_A,
            version_sha=TEMPLATE_SHA_DEPRECATED,
            verification_status=VERIFICATION_DEPRECATED,
            content_json=json.dumps(
                {"title": "deprecated", "items": []}, separators=(",", ":")
            ),
            issuer=ISSUER_A,
            tenant_id=TENANT_A,
            synthetic_marker=SYNTHETIC_MARKER,
            is_synthetic=True,
        ),
        KnowledgeTemplateRow(
            row_id="p1-04-know-row-unknown",
            template_id="p1-04-tpl-unknown-a",
            version_sha="d" * 64,
            verification_status=VERIFICATION_UNKNOWN,
            content_json=json.dumps(
                {"title": "unknown-source", "items": []}, separators=(",", ":")
            ),
            issuer=ISSUER_A,
            tenant_id=TENANT_A,
            synthetic_marker=SYNTHETIC_MARKER,
            is_synthetic=True,
        ),
    ]
    for row in rows:
        existing = session.get(KnowledgeTemplateRow, row.row_id)
        if existing is None:
            session.add(row)


def resolve_template(
    session: Session,
    *,
    template_id: str,
    version_sha: str,
    require_verified: bool = True,
) -> KnowledgeTemplateRow:
    """Resolve template by id+sha. Never upgrades UNKNOWN → VERIFIED."""
    row = session.scalar(
        select(KnowledgeTemplateRow).where(
            KnowledgeTemplateRow.template_id == template_id,
            KnowledgeTemplateRow.version_sha == version_sha,
        )
    )
    if row is None:
        raise KnowledgeTemplateRejected(
            f"template_id={template_id!r} version_sha mismatch or missing"
        )

    if row.verification_status == VERIFICATION_DEPRECATED:
        raise KnowledgeTemplateRejected("deprecated template SHA rejected")

    if require_verified:
        if row.verification_status == VERIFICATION_UNKNOWN:
            raise UnknownNotVerifiedError(
                "UNKNOWN knowledge source cannot satisfy VERIFIED requirement"
            )
        assert_verified_required(row.verification_status)

    return row


def resolve_template_ref(
    session: Session,
    ref: KnowledgeTemplateRef,
    *,
    require_verified: bool = True,
) -> KnowledgeTemplateRow:
    template_id = ref.template_id or ref.template_ref.local_id
    row = resolve_template(
        session,
        template_id=template_id,
        version_sha=ref.version_sha,
        require_verified=require_verified,
    )
    # Caller-supplied status must not silently upgrade store status.
    refuse_unknown_to_verified(row.verification_status, ref.verification_status)
    if (
        ref.verification_status == VERIFICATION_VERIFIED
        and row.verification_status != VERIFICATION_VERIFIED
    ):
        raise VerificationPromotionDenied(
            "cannot claim VERIFIED when store status is not VERIFIED"
        )
    if (
        row.verification_status == VERIFICATION_UNKNOWN
        and ref.verification_status == VERIFICATION_VERIFIED
    ):
        raise VerificationPromotionDenied(
            "UNKNOWN must NEVER be promoted/transformed into VERIFIED"
        )
    return row


def promote_verification(from_status: str, to_status: str) -> None:
    """Explicit API used by tests — always denies UNKNOWN→VERIFIED."""
    refuse_unknown_to_verified(from_status, to_status)
    if from_status != to_status:
        # Other transitions are out of scope for this synthetic store.
        raise VerificationPromotionDenied(
            f"verification transition {from_status}→{to_status} not allowed in P1-04 store"
        )


def template_content(row: KnowledgeTemplateRow) -> dict[str, Any]:
    return json.loads(row.content_json)
