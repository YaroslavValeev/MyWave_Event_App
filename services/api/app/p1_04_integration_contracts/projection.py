"""Read-only Calendar projection API for P1-04.

Calendar consumer cannot mutate Event App or Knowledge state and cannot
self-publish. Only the controlled inbox processor writes projection rows.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.p1_04_integration_contracts.errors import (
    CalendarMutationDenied,
    ProjectionNotFound,
)
from app.p1_04_integration_contracts.models import (
    CalendarProjectionRow,
    ProjectionHistoryRow,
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
    return {
        "projection_id": row.projection_id,
        "event_local_id": row.event_local_id,
        "tenant_id": row.tenant_id,
        "issuer": row.issuer,
        "organization_local_id": row.organization_local_id,
        "revision_id": row.revision_id,
        "revision_seq": row.revision_seq,
        "version": row.version,
        "schedule_status": row.schedule_status,
        "revocation_status": row.revocation_status,
        "starts_at": row.starts_at,
        "ends_at": row.ends_at,
        "registration_deadline": row.registration_deadline,
        "event_level": row.event_level,
        "discipline": row.discipline,
        "region": row.region,
        "event_type": row.event_type,
        "knowledge_template_id": row.knowledge_template_id,
        "knowledge_version_sha": row.knowledge_version_sha,
        "knowledge_verification_status": row.knowledge_verification_status,
        "payload_sha256": row.payload_sha256,
        "last_envelope_id": row.last_envelope_id,
    }


def calendar_consumer_mutate(*_args: Any, **_kwargs: Any) -> None:
    """Explicit reject path for Calendar consumer direct mutation attempts."""
    raise CalendarMutationDenied(
        "Calendar is a read-only projection; direct mutation is forbidden"
    )


def calendar_consumer_self_publish(*_args: Any, **_kwargs: Any) -> None:
    raise CalendarMutationDenied(
        "Calendar cannot self-publish; only Event App outbox→inbox processor applies envelopes"
    )
