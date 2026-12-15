"""ExternalRef CRUD and Event calendar/venue linking (phase A)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.venues_catalog import resolve_venue_title
from app.models.event import Event
from app.models.external_ref import ExternalRef
from app.models.user import User
from app.services.audit_service import append_audit
from app.services.event_service import EventServiceError, assert_event_mutable, can_write_events, get_event

SYSTEM_FVLS_CALENDAR = "fvls_calendar"
ENTITY_EVENT = "event"


def upsert_external_ref(
    db: Session,
    *,
    system: str,
    external_id: str,
    entity_type: str,
    entity_id: int,
    label: str | None = None,
) -> ExternalRef:
    row = db.scalar(
        select(ExternalRef).where(
            ExternalRef.system == system,
            ExternalRef.external_id == external_id,
            ExternalRef.entity_type == entity_type,
            ExternalRef.entity_id == entity_id,
        )
    )
    if row is None:
        row = ExternalRef(
            system=system,
            external_id=external_id,
            entity_type=entity_type,
            entity_id=entity_id,
            label=label,
        )
        db.add(row)
    else:
        if label is not None:
            row.label = label
        db.add(row)
    db.flush()
    return row


def list_external_refs_for_event(db: Session, *, event_id: int) -> list[ExternalRef]:
    return list(
        db.scalars(
            select(ExternalRef)
            .where(ExternalRef.entity_type == ENTITY_EVENT, ExternalRef.entity_id == event_id)
            .order_by(ExternalRef.system, ExternalRef.id)
        ).all()
    )


def link_event_calendar(
    db: Session,
    *,
    event_id: int,
    calendar_event_id: str,
    actor: User,
    audit_enabled: bool = True,
) -> Event:
    if not can_write_events(actor):
        raise EventServiceError("forbidden", "Недостаточно прав для связи с календарём", 403)
    event = get_event(db, event_id=event_id, actor=actor)
    assert_event_mutable(event)
    cid = calendar_event_id.strip()
    if not cid:
        raise EventServiceError("invalid_calendar_id", "calendar_event_id пуст", 400)

    event.calendar_event_id = cid
    db.add(event)
    upsert_external_ref(
        db,
        system=SYSTEM_FVLS_CALENDAR,
        external_id=cid,
        entity_type=ENTITY_EVENT,
        entity_id=event.id,
        label="FVLS Digital Calendar",
    )
    append_audit(
        db,
        action="event.calendar_linked",
        actor_user_id=actor.id,
        actor_email=actor.email,
        entity_type=ENTITY_EVENT,
        entity_id=str(event.id),
        payload={"calendar_event_id": cid},
        enabled=audit_enabled,
    )
    db.commit()
    db.refresh(event)
    return event


def apply_venue_id(event: Event, venue_id: str | None) -> None:
    """Set venue_id; fill display venue from catalog when empty."""
    if venue_id is None:
        return
    vid = venue_id.strip()
    if not vid:
        event.venue_id = None
        return
    event.venue_id = vid
    title = resolve_venue_title(vid)
    if title and not event.venue:
        event.venue = title
