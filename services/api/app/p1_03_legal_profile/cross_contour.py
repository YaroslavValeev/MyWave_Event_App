"""Explicit #28 ↔ #29 TypedRef link lookup and ServerScope provenance.

Never derives p1-03 tenant/org by stripping ``m02-test-`` prefixes or any
other string-similarity heuristic. Scope is returned only from an active
registered link row.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.p1_03_legal_profile.constants import ACTIVE_STATUS
from app.p1_03_legal_profile.errors import CrossContourLinkRejected
from app.p1_03_legal_profile.models import CrossContourTypedRefLinkRow
from app.p1_03_legal_profile.schemas import ServerScope


LINK_DIGEST_FIELDS = (
    "m02_issuer",
    "m02_entity_type",
    "m02_local_id",
    "m02_tenant_id",
    "p1_03_tenant_id",
    "p1_03_organization_id",
    "p1_03_event_id",
    "principal_id",
    "principal_role",
    "status",
)


def compute_link_digest(record: dict) -> str:
    """SHA-256 of canonical TypedRef link fields (sorted keys, compact JSON)."""
    payload = {name: record.get(name) for name in LINK_DIGEST_FIELDS}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def link_digest_record(row: CrossContourTypedRefLinkRow) -> dict:
    return {name: getattr(row, name) for name in LINK_DIGEST_FIELDS}


def assert_link_digest(row: CrossContourTypedRefLinkRow) -> None:
    """Reject a link whose stored digest does not match canonical fields."""
    if not row.link_digest:
        return
    expected = compute_link_digest(link_digest_record(row))
    if row.link_digest != expected:
        raise CrossContourLinkRejected("cross-contour link_digest mismatch")


def _typed_ref_tuple(ref: Any, *, label: str) -> tuple[str, str, str, str]:
    """Extract issuer/entity_type/local_id/tenant_id from TypedRef-like input."""
    if ref is None:
        raise CrossContourLinkRejected(f"{label} TypedRef is required")
    if isinstance(ref, tuple) and len(ref) == 4:
        issuer, entity_type, local_id, tenant_id = ref
        parts = (issuer, entity_type, local_id, tenant_id)
        if not all(isinstance(p, str) and p for p in parts):
            raise CrossContourLinkRejected(
                f"{label} TypedRef fields must be non-empty strings"
            )
        return parts  # type: ignore[return-value]
    if isinstance(ref, dict):
        try:
            issuer = ref["issuer"]
            entity_type = ref["entity_type"]
            local_id = ref["local_id"]
            tenant_id = ref["tenant_id"]
        except KeyError as exc:
            raise CrossContourLinkRejected(
                f"{label} TypedRef missing field {exc.args[0]!r}"
            ) from exc
    else:
        try:
            issuer = ref.issuer
            entity_type = ref.entity_type
            local_id = ref.local_id
            tenant_id = ref.tenant_id
        except AttributeError as exc:
            raise CrossContourLinkRejected(
                f"{label} must be a TypedRef (issuer/entity_type/local_id/tenant_id)"
            ) from exc
    parts = (issuer, entity_type, local_id, tenant_id)
    if not all(isinstance(p, str) and p for p in parts):
        raise CrossContourLinkRejected(f"{label} TypedRef fields must be non-empty strings")
    return parts  # type: ignore[return-value]


def _membership_org_tuple(membership: Any) -> tuple[str, str, str, str]:
    """Build organization TypedRef tuple from a membership-like object."""
    if isinstance(membership, dict):
        issuer = membership.get("organization_issuer") or membership.get("issuer")
        local_id = membership.get("organization_local_id") or membership.get("local_id")
        tenant_id = membership.get("tenant_id") or membership.get("actor_tenant_id")
        entity_type = membership.get("entity_type") or "organization_id"
    else:
        issuer = getattr(membership, "organization_issuer", None) or getattr(
            membership, "issuer", None
        )
        local_id = getattr(membership, "organization_local_id", None) or getattr(
            membership, "local_id", None
        )
        tenant_id = getattr(membership, "tenant_id", None) or getattr(
            membership, "actor_tenant_id", None
        )
        entity_type = getattr(membership, "entity_type", None) or "organization_id"
    return _typed_ref_tuple(
        {
            "issuer": issuer,
            "entity_type": entity_type,
            "local_id": local_id,
            "tenant_id": tenant_id,
        },
        label="organization",
    )


def lookup_cross_contour_link(
    session: Session,
    typed_ref: Any,
) -> CrossContourTypedRefLinkRow:
    """Return the active link row for an exact m02 TypedRef four-tuple."""
    issuer, entity_type, local_id, tenant_id = _typed_ref_tuple(
        typed_ref, label="principal"
    )
    row = session.scalars(
        select(CrossContourTypedRefLinkRow).where(
            CrossContourTypedRefLinkRow.m02_issuer == issuer,
            CrossContourTypedRefLinkRow.m02_entity_type == entity_type,
            CrossContourTypedRefLinkRow.m02_local_id == local_id,
            CrossContourTypedRefLinkRow.m02_tenant_id == tenant_id,
        )
    ).first()
    if row is None:
        raise CrossContourLinkRejected(
            "no registered cross-contour TypedRef link "
            f"({issuer!r}, {entity_type!r}, {local_id!r}, {tenant_id!r})"
        )
    if row.status != ACTIVE_STATUS:
        raise CrossContourLinkRejected(
            f"cross-contour link status={row.status!r} is not active"
        )
    assert_link_digest(row)
    return row


def build_server_scope_from_principal(
    session: Session,
    principal_typed_ref: Any,
    organization_typed_ref: Any | None = None,
    membership: Any | None = None,
) -> ServerScope:
    """Derive ServerScope only from an explicit active #28↔#29 link.

    Client-supplied ``ServerScope`` is never accepted. Unlinked TypedRefs are
    rejected. Prefix stripping (``m02-test-tenant-a`` → ``p1-03-tenant-a``)
    is not performed.
    """
    if isinstance(principal_typed_ref, ServerScope):
        raise CrossContourLinkRejected(
            "client-supplied ServerScope is not accepted; TypedRef link required"
        )

    principal_link = lookup_cross_contour_link(session, principal_typed_ref)

    org_ref = organization_typed_ref
    if org_ref is None and membership is not None:
        org_ref = _membership_org_tuple(membership)

    if org_ref is not None:
        if isinstance(org_ref, ServerScope):
            raise CrossContourLinkRejected(
                "client-supplied ServerScope is not accepted; TypedRef link required"
            )
        org_link = lookup_cross_contour_link(session, org_ref)
        if (
            org_link.p1_03_tenant_id != principal_link.p1_03_tenant_id
            or org_link.p1_03_organization_id != principal_link.p1_03_organization_id
        ):
            raise CrossContourLinkRejected(
                "principal and organization TypedRef links map to different p1-03 scopes"
            )

    return ServerScope(
        tenant_id=principal_link.p1_03_tenant_id,
        organization_id=principal_link.p1_03_organization_id,
    )
