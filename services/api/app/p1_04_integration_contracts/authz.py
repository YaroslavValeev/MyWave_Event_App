"""One server-side authorization contour for every TypedRef of an envelope.

The contour is server data. Nothing in it is derived from the envelope, so a
self-consistent envelope of a foreign tenant/issuer/organization is still denied.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app.p1_04_integration_contracts.constants import (
    ALLOWED_EVENT_LOCAL_IDS,
    ALLOWED_ISSUERS,
    ALLOWED_ORG_LOCAL_IDS,
    ALLOWED_TENANT_IDS,
    ISSUER_A,
    KNOWLEDGE_SOURCE_ID_A,
    KNOWLEDGE_SOURCE_ID_UNKNOWN,
    TEMPLATE_ID_A,
    TEMPLATE_ID_UNKNOWN,
    TENANT_A,
)
from app.p1_04_integration_contracts.errors import (
    AllowlistDenied,
    ForeignIssuerDenied,
    ForeignTenantDenied,
)
from app.p1_04_integration_contracts.schemas import (
    IntegrationEnvelope,
    TypedRef,
    assert_slot_entity_type,
    iter_typed_refs,
    reject_historical_m02_id,
)


@dataclass(frozen=True)
class AuthorizedContour:
    tenant_id: str
    issuer: str
    members: Mapping[str, frozenset[str]]


AUTHORIZED_CONTOURS: tuple[AuthorizedContour, ...] = (
    AuthorizedContour(
        tenant_id=TENANT_A,
        issuer=ISSUER_A,
        members={
            "event_id": ALLOWED_EVENT_LOCAL_IDS,
            "organization_id": ALLOWED_ORG_LOCAL_IDS,
            "template_id": frozenset({TEMPLATE_ID_A, TEMPLATE_ID_UNKNOWN}),
            "knowledge_source_id": frozenset(
                {KNOWLEDGE_SOURCE_ID_A, KNOWLEDGE_SOURCE_ID_UNKNOWN}
            ),
        },
    ),
)


def resolve_contour(tenant_id: str, issuer: str) -> AuthorizedContour:
    if tenant_id not in ALLOWED_TENANT_IDS:
        raise ForeignTenantDenied(f"foreign tenant_id={tenant_id!r} rejected")
    if issuer not in ALLOWED_ISSUERS:
        raise ForeignIssuerDenied(f"foreign issuer={issuer!r} rejected")
    for contour in AUTHORIZED_CONTOURS:
        if contour.tenant_id == tenant_id and contour.issuer == issuer:
            return contour
    raise AllowlistDenied(f"no contour for tenant={tenant_id!r} issuer={issuer!r}")


def authorize_ref(contour: AuthorizedContour, ref: TypedRef, *, slot: str, path: str) -> None:
    """Exact tenant + issuer + entity_type + local_id membership of one TypedRef."""
    assert_slot_entity_type(slot, ref)
    if ref.tenant_id != contour.tenant_id:
        raise ForeignTenantDenied(f"{path}.tenant_id={ref.tenant_id!r} is foreign")
    if ref.issuer != contour.issuer:
        raise ForeignIssuerDenied(f"{path}.issuer={ref.issuer!r} is foreign")
    if ref.local_id not in contour.members.get(ref.entity_type, frozenset()):
        raise AllowlistDenied(
            f"{path}: {ref.entity_type}={ref.local_id!r} is not in the authorized contour"
        )


def authorize_envelope(envelope: IntegrationEnvelope) -> AuthorizedContour:
    reject_historical_m02_id(envelope.event_ref.local_id, label="event_ref.local_id")
    contour = resolve_contour(envelope.tenant_id, envelope.issuer)
    for path, slot, ref in iter_typed_refs(envelope):
        authorize_ref(contour, ref, slot=slot, path=path)
    return contour
