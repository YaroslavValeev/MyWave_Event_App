"""Is one processed revision still good enough to be approved or executed?

Computed live on every call and never cached, so a new revision, a revoked
Knowledge source or a conflicting replay takes effect immediately.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.p1_04_integration_contracts.constants import (
    INBOX_PROCESSED,
    REVOCATION_NONE,
    SCHEDULE_RESCHEDULED,
    SCHEDULE_SCHEDULED,
)
from app.p1_04_integration_contracts.errors import (
    RevisionNotEligible,
    RevisionNotProcessed,
    RevisionSuperseded,
)
from app.p1_04_integration_contracts.knowledge import resolve_template_ref
from app.p1_04_integration_contracts.models import (
    CalendarProjectionRow,
    InboxRow,
    KnowledgeTemplateRow,
    PreparationRow,
)
from app.p1_04_integration_contracts.projection import find_projection, projected_fields
from app.p1_04_integration_contracts.schemas import IntegrationEnvelope, TypedRef
from app.p1_04_integration_contracts.verification import verify_inbox_message


@dataclass(frozen=True)
class EligibleRevision:
    envelope: IntegrationEnvelope
    projection: CalendarProjectionRow
    knowledge: KnowledgeTemplateRow
    processed_at: datetime | None


def assert_revision_eligible(
    session: Session, event_ref: TypedRef, revision_id: str
) -> EligibleRevision:
    """Raise a typed denial unless ``revision_id`` is the live, applied revision.

    The delivery deadline is not re-applied: it limits transport, and this
    message has already been applied within it.
    """
    in_event = (
        InboxRow.tenant_id == event_ref.tenant_id,
        InboxRow.issuer == event_ref.issuer,
        InboxRow.event_local_id == event_ref.local_id,
    )
    inbox = session.scalar(
        select(InboxRow).where(*in_event, InboxRow.revision_id == revision_id)
    )
    if inbox is None:
        raise RevisionNotProcessed(f"revision {revision_id!r} was never delivered")
    if inbox.status != INBOX_PROCESSED:
        raise RevisionNotProcessed(f"revision {revision_id!r} is {inbox.status}")
    envelope = verify_inbox_message(session, inbox)

    latest_seq = session.scalar(
        select(func.max(PreparationRow.revision_seq)).where(
            PreparationRow.tenant_id == event_ref.tenant_id,
            PreparationRow.issuer == event_ref.issuer,
            PreparationRow.event_local_id == event_ref.local_id,
        )
    )
    if latest_seq != envelope.revision_seq:
        raise RevisionSuperseded(
            f"revision_seq={envelope.revision_seq} is behind Event App seq={latest_seq}"
        )

    payload = envelope.payload
    if (
        payload.schedule_status not in {SCHEDULE_SCHEDULED, SCHEDULE_RESCHEDULED}
        or payload.revocation_status != REVOCATION_NONE
    ):
        raise RevisionNotEligible("revision is cancelled or revoked by its own payload")
    if payload.knowledge_template_ref is None:
        raise RevisionNotEligible("revision has no Knowledge requirements")
    knowledge = resolve_template_ref(session, payload.knowledge_template_ref)

    projection = find_projection(
        session,
        tenant_id=event_ref.tenant_id,
        issuer=event_ref.issuer,
        event_local_id=event_ref.local_id,
    )
    expected = projected_fields(envelope, knowledge)
    if projection is None or any(
        getattr(projection, column) != value for column, value in expected.items()
    ):
        raise RevisionNotEligible("Calendar projection does not match the revision")
    return EligibleRevision(
        envelope=envelope,
        projection=projection,
        knowledge=knowledge,
        processed_at=inbox.processed_at,
    )
