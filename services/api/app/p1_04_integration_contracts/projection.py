"""Read-only Calendar projection API for P1-04.

Calendar consumer cannot mutate Event App or Knowledge state and cannot
self-publish. Only the controlled inbox processor writes projection rows.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.p1_04_integration_contracts.constants import (
    DATE_STATUS_PROVISIONAL_TEST,
    DATE_VALIDITY_ACTIVE,
    DATE_VALIDITY_CANCELLED,
    DATE_VALIDITY_REVOKED,
    PUBLISHED_DATE_OWNER,
    REVOCATION_NONE,
    SCHEDULE_CANCELLED,
)
from app.p1_04_integration_contracts.errors import (
    CalendarMutationDenied,
    ProjectionNotFound,
)
from app.p1_04_integration_contracts.models import (
    CalendarProjectionRow,
    KnowledgeTemplateRow,
    ProjectionHistoryRow,
)
from app.p1_04_integration_contracts.schemas import (
    AllowedPayload,
    CalendarProjectionView,
    IntegrationEnvelope,
)
from app.p1_04_integration_contracts.verification import is_withdrawal


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _payload_validity(payload: AllowedPayload) -> str:
    if not is_withdrawal(payload):
        return DATE_VALIDITY_ACTIVE
    if (payload.schedule_status, payload.revocation_status) == (
        SCHEDULE_CANCELLED,
        REVOCATION_NONE,
    ):
        return DATE_VALIDITY_CANCELLED
    return DATE_VALIDITY_REVOKED


def projected_fields(
    envelope: IntegrationEnvelope, knowledge: KnowledgeTemplateRow | None
) -> dict[str, Any]:
    """Every projection column derived from one envelope (used to write AND verify)."""
    payload = envelope.payload
    return {
        "event_local_id": envelope.event_ref.local_id,
        "tenant_id": envelope.tenant_id,
        "issuer": envelope.issuer,
        "organization_local_id": envelope.organization_ref.local_id,
        "revision_id": envelope.revision_id,
        "revision_seq": envelope.revision_seq,
        "version": envelope.version,
        "schedule_status": payload.schedule_status,
        "revocation_status": payload.revocation_status,
        "starts_at": _iso(payload.starts_at),
        "ends_at": _iso(payload.ends_at),
        "registration_deadline": (
            None
            if payload.registration_deadline is None
            else _iso(payload.registration_deadline)
        ),
        "date_status": DATE_STATUS_PROVISIONAL_TEST,
        "date_validity": _payload_validity(payload),
        "is_official_published": False,
        "published_date_owner": PUBLISHED_DATE_OWNER,
        "event_level": payload.event_level,
        "discipline": payload.discipline,
        "region": payload.region,
        "event_type": payload.event_type,
        "knowledge_template_id": knowledge.template_id if knowledge else None,
        "knowledge_version_sha": knowledge.version_sha if knowledge else None,
        "knowledge_verification_status": (
            knowledge.verification_status if knowledge else None
        ),
        "payload_sha256": envelope.payload_sha256,
        "last_envelope_id": envelope.envelope_id,
    }


def find_projection(
    session: Session, *, tenant_id: str, issuer: str, event_local_id: str
) -> CalendarProjectionRow | None:
    return session.scalar(
        select(CalendarProjectionRow).where(
            CalendarProjectionRow.tenant_id == tenant_id,
            CalendarProjectionRow.issuer == issuer,
            CalendarProjectionRow.event_local_id == event_local_id,
        )
    )


def get_projection(session: Session, event_local_id: str) -> CalendarProjectionRow:
    row = session.scalar(
        select(CalendarProjectionRow).where(
            CalendarProjectionRow.event_local_id == event_local_id
        )
    )
    if row is None:
        raise ProjectionNotFound(f"no projection for event {event_local_id!r}")
    return row


def list_projection_history(
    session: Session, event_local_id: str
) -> list[ProjectionHistoryRow]:
    rows = session.scalars(
        select(ProjectionHistoryRow)
        .where(ProjectionHistoryRow.event_local_id == event_local_id)
        .order_by(ProjectionHistoryRow.created_at.asc())
    ).all()
    return list(rows)


def projection_as_dict(row: CalendarProjectionRow) -> dict[str, Any]:
    """Consumer view: provisional marking always, dates only while they are ACTIVE."""
    data = {
        name: getattr(row, name)
        for name in CalendarProjectionView.model_fields
        if name != "invalidated_dates"
    }
    data["invalidated_dates"] = None
    if row.date_validity != DATE_VALIDITY_ACTIVE:
        dates = ("starts_at", "ends_at", "registration_deadline")
        data["invalidated_dates"] = {name: data[name] for name in dates}
        data.update(dict.fromkeys(dates))
    view = CalendarProjectionView.model_validate(data)
    return view.model_dump(mode="json")


def calendar_consumer_mutate(*_args: Any, **_kwargs: Any) -> None:
    """Explicit reject path for Calendar consumer direct mutation attempts."""
    raise CalendarMutationDenied(
        "Calendar is a read-only projection; direct mutation is forbidden"
    )


def calendar_consumer_self_publish(*_args: Any, **_kwargs: Any) -> None:
    raise CalendarMutationDenied(
        "Calendar cannot self-publish; only Event App outbox→inbox processor applies envelopes"
    )
