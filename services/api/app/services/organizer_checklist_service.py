"""Event-owned organizer checklist instance and site import handoff."""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.category import Category
from app.models.event import Event, EventStatus
from app.models.organizer_checklist import (
    ChecklistImportSession,
    EventOrganizerChecklist,
    EventOrganizerChecklistItem,
)
from app.models.participant import Participant
from app.models.result import Result
from app.models.user import User
from app.schemas.event import EventCreate
from app.schemas.organizer_checklist import (
    ChecklistImportCreate,
    OrganizerChecklistCustomCreate,
    OrganizerChecklistItemUpdate,
)
from app.services.audit_service import append_audit
from app.services.event_service import EventServiceError, can_write_events, create_event, get_event
from app.services.organizer_catalog import (
    CATALOG_ID,
    CATALOG_VERSION,
    load_organizer_catalog,
)

IMPORT_TTL_HOURS = 24
WISH_COMMENT = (
    "Исходное пожелание с бесплатного чек-листа сайта. "
    "Галочка на сайте не подтверждает выполнение."
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def create_import_session(db: Session, data: ChecklistImportCreate) -> tuple[ChecklistImportSession, bool]:
    catalog = load_organizer_catalog()
    if data.template_id != CATALOG_ID or data.template_version != catalog["version"]:
        raise EventServiceError("unknown_template", "Неизвестная версия каталога чек-листа", 400)

    known_ids = {item["id"] for item in catalog["items"]}
    unknown = [item_id for item_id in data.wished_item_ids if item_id not in known_ids]
    if unknown:
        raise EventServiceError("unknown_item", "Переданы неизвестные пункты чек-листа", 400)

    existing = db.scalar(
        select(ChecklistImportSession).where(
            ChecklistImportSession.idempotency_key == data.idempotency_key
        )
    )
    if existing is not None:
        return existing, True

    session = ChecklistImportSession(
        import_id=secrets.token_urlsafe(24),
        idempotency_key=data.idempotency_key,
        template_id=data.template_id,
        template_version=data.template_version,
        wished_item_ids_json=json.dumps(data.wished_item_ids, ensure_ascii=False),
        source=data.source or "site_checklist",
        expires_at=_utcnow() + timedelta(hours=IMPORT_TTL_HOURS),
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session, False


def get_import_session(db: Session, import_id: str) -> ChecklistImportSession:
    session = db.scalar(
        select(ChecklistImportSession).where(ChecklistImportSession.import_id == import_id)
    )
    if session is None:
        raise EventServiceError("not_found", "Импорт не найден", 404)
    if session.consumed_event_id is None and _as_aware(session.expires_at) < _utcnow():
        raise EventServiceError("import_expired", "Срок действия импорта истёк", 410)
    return session


def preview_import(db: Session, import_id: str) -> dict:
    session = get_import_session(db, import_id)
    wished = set(json.loads(session.wished_item_ids_json or "[]"))
    catalog = load_organizer_catalog()
    items = [
        {
            "id": item["id"],
            "title": item["title"],
            "section_title": item["section_title"],
            "priority": item["priority"],
            "wished": item["id"] in wished,
        }
        for item in catalog["items"]
    ]
    return {
        "import_id": session.import_id,
        "template_id": session.template_id,
        "template_version": session.template_version,
        "item_count": len(items),
        "wished_count": sum(1 for item in items if item["wished"]),
        "expires_at": session.expires_at,
        "consumed_event_id": session.consumed_event_id,
        "items": items,
    }


def consume_import(
    db: Session,
    *,
    import_id: str,
    actor: User,
    audit_enabled: bool = True,
) -> tuple[Event, bool]:
    if not can_write_events(actor):
        raise EventServiceError(
            "forbidden",
            "Создать черновик соревнования может организатор или администратор",
            403,
        )
    session = get_import_session(db, import_id)
    if session.consumed_event_id is not None:
        event = db.get(Event, session.consumed_event_id)
        if event is None:
            raise EventServiceError("not_found", "Связанное событие не найдено", 404)
        return event, True

    slug = f"checklist-draft-{session.import_id[:10].lower().replace('_', 'x').replace('-', 'y')}"
    try:
        event = create_event(
            db,
            data=EventCreate(
                slug=slug,
                title="Черновик соревнования из чек-листа",
                description=(
                    "Создано из бесплатного чек-листа организатора на сайте MyWave. "
                    "Отметки сайта импортированы как исходные пожелания."
                ),
                status=EventStatus.draft,
            ),
            actor=actor,
            audit_enabled=audit_enabled,
        )
    except EventServiceError as exc:
        if exc.code != "slug_taken":
            raise
        event = db.scalar(select(Event).where(Event.slug == slug))
        if event is None:
            raise
    _seed_instance(
        db,
        event_id=event.id,
        template_id=session.template_id,
        template_version=session.template_version,
        import_id=session.import_id,
        wished_ids=set(json.loads(session.wished_item_ids_json or "[]")),
    )
    session.consumed_event_id = event.id
    session.consumed_by_user_id = actor.id
    session.consumed_at = _utcnow()
    append_audit(
        db,
        action="checklist.import.consume",
        actor_user_id=actor.id,
        actor_email=actor.email,
        entity_type="event",
        entity_id=str(event.id),
        payload={"import_id": session.import_id, "template_version": session.template_version},
        enabled=audit_enabled,
    )
    db.commit()
    db.refresh(event)
    return event, False


def ensure_organizer_checklist(
    db: Session,
    *,
    event_id: int,
    actor: User,
) -> EventOrganizerChecklist:
    get_event(db, event_id=event_id, actor=actor)
    instance = db.scalar(
        select(EventOrganizerChecklist).where(EventOrganizerChecklist.event_id == event_id)
    )
    if instance is None:
        instance = _seed_instance(
            db,
            event_id=event_id,
            template_id=CATALOG_ID,
            template_version=CATALOG_VERSION,
            import_id=None,
            wished_ids=set(),
        )
        db.commit()
        db.refresh(instance)
    return instance


def list_organizer_items(db: Session, event_id: int) -> list[EventOrganizerChecklistItem]:
    return list(
        db.scalars(
            select(EventOrganizerChecklistItem)
            .where(EventOrganizerChecklistItem.event_id == event_id)
            .order_by(EventOrganizerChecklistItem.sort_order, EventOrganizerChecklistItem.id)
        ).all()
    )


def update_organizer_item(
    db: Session,
    *,
    event_id: int,
    item_pk: int,
    data: OrganizerChecklistItemUpdate,
    actor: User,
    audit_enabled: bool = True,
) -> EventOrganizerChecklistItem:
    if not can_write_events(actor):
        raise EventServiceError("forbidden", "Insufficient role to update checklist", 403)
    get_event(db, event_id=event_id, actor=actor, require_mutable=True)
    item = db.get(EventOrganizerChecklistItem, item_pk)
    if item is None or item.event_id != event_id:
        raise EventServiceError("not_found", "Checklist item not found", 404)

    if data.status is not None:
        if data.status == "not_applicable" and not (data.not_applicable_reason or item.not_applicable_reason):
            raise EventServiceError(
                "reason_required",
                "Для статуса «Не применимо» нужно обоснование",
                400,
            )
        item.status = data.status
        if data.status != "not_applicable":
            item.not_applicable_reason = data.not_applicable_reason
    if data.assignee is not None:
        item.assignee = data.assignee
    if data.due_at is not None:
        item.due_at = data.due_at
    if data.comment is not None:
        item.comment = data.comment
    if data.evidence is not None:
        item.evidence = data.evidence
    if data.not_applicable_reason is not None:
        item.not_applicable_reason = data.not_applicable_reason
    item.updated_by_user_id = actor.id
    append_audit(
        db,
        action="organizer_checklist.update",
        actor_user_id=actor.id,
        actor_email=actor.email,
        entity_type="event_organizer_checklist_item",
        entity_id=str(item.id),
        payload={"event_id": event_id, "item_id": item.item_id, "status": item.status},
        enabled=audit_enabled,
    )
    db.commit()
    db.refresh(item)
    return item


def add_custom_item(
    db: Session,
    *,
    event_id: int,
    data: OrganizerChecklistCustomCreate,
    actor: User,
    audit_enabled: bool = True,
) -> EventOrganizerChecklistItem:
    if not can_write_events(actor):
        raise EventServiceError("forbidden", "Insufficient role to update checklist", 403)
    get_event(db, event_id=event_id, actor=actor, require_mutable=True)
    ensure_organizer_checklist(db, event_id=event_id, actor=actor)
    existing = list_organizer_items(db, event_id)
    item = EventOrganizerChecklistItem(
        event_id=event_id,
        item_id=f"custom-{secrets.token_hex(6)}",
        title=data.title.strip(),
        description=data.description,
        section_title=data.section_title or "Свои пункты",
        priority="base",
        status="not_started",
        comment=data.comment,
        is_custom=True,
        sort_order=(existing[-1].sort_order + 1) if existing else 1000,
        updated_by_user_id=actor.id,
    )
    db.add(item)
    append_audit(
        db,
        action="organizer_checklist.custom_add",
        actor_user_id=actor.id,
        actor_email=actor.email,
        entity_type="event",
        entity_id=str(event_id),
        payload={"title": item.title},
        enabled=audit_enabled,
    )
    db.commit()
    db.refresh(item)
    return item


def build_event_preview(db: Session, *, event_id: int, kind: str, actor: User | None) -> dict:
    event = get_event(db, event_id=event_id, actor=actor)
    if kind not in {"official", "sport", "spectator"}:
        raise EventServiceError("unknown_preview", "Неизвестный тип предпросмотра", 400)

    categories = list(
        db.scalars(select(Category).where(Category.event_id == event_id).order_by(Category.id)).all()
    )
    participants = list(
        db.scalars(
            select(Participant).where(
                Participant.event_id == event_id,
                Participant.status.in_(("accepted", "registered")),
            )
        ).all()
    )
    results = list(db.scalars(select(Result).where(Result.event_id == event_id)).all())
    published_results = [row for row in results if row.status == "published"]
    verified_or_published = [row for row in results if row.status in {"verified", "published"}]

    base = {
        "event_id": event.id,
        "title": event.title,
        "status": event.status,
        "city": event.city,
        "venue": event.venue,
        "disciplines": event.disciplines,
        "starts_at": event.starts_at.isoformat() if event.starts_at else None,
        "ends_at": event.ends_at.isoformat() if event.ends_at else None,
        "categories": [{"code": c.code, "title": c.title, "discipline": c.discipline} for c in categories],
    }

    if kind == "official":
        payload = {
            **base,
            "draft_regulation": {
                "title": f"Положение: {event.title}",
                "status": "draft",
                "note": "Черновик. Не является утверждённым официальным документом.",
            },
            "program": "Черновик программы формируется из паспорта события и категорий.",
            "applications": "Шаблон заявок доступен после открытия регистрации.",
            "letters": "Шаблоны писем готовятся в кабинете организатора.",
            "protocol_templates": "Шаблоны протоколов.",
            "final_protocol_available": bool(verified_or_published) and event.status == "completed",
            "final_protocol_note": (
                "Итоговый протокол формируется только по утверждённым результатам."
            ),
        }
        return {"kind": kind, "event_id": event.id, "title": event.title, "status": event.status, "public_safe": False, "payload": payload}

    if kind == "sport":
        payload = {
            **base,
            "athletes": [
                {
                    "full_name": p.full_name,
                    "club": p.club,
                    "category_id": p.category_id,
                    "status": p.status,
                }
                for p in participants
            ],
            "requirements": "Регистрация, допуск и расписание берутся из кабинета события.",
            "results": [
                {
                    "participant_id": r.participant_id,
                    "status": r.status,
                    "score": r.score,
                    "place": getattr(r, "place", None),
                }
                for r in results
                if r.status != "void"
            ],
        }
        return {"kind": kind, "event_id": event.id, "title": event.title, "status": event.status, "public_safe": False, "payload": payload}

    payload = {
        "title": event.title,
        "city": event.city,
        "venue": event.venue,
        "disciplines": event.disciplines,
        "starts_at": event.starts_at.isoformat() if event.starts_at else None,
        "ends_at": event.ends_at.isoformat() if event.ends_at else None,
        "promo": event.description,
        "program": [{"code": c.code, "title": c.title} for c in categories],
        "participants": [
            {"display_name": p.full_name, "club": p.club}
            for p in participants
        ],
        "published_results": [
            {"participant_id": r.participant_id, "score": r.score, "place": getattr(r, "place", None)}
            for r in published_results
        ],
        "hidden": [
            "medical",
            "contacts",
            "closed_tariffs",
            "documents",
            "unpublished_results",
        ],
    }
    return {"kind": kind, "event_id": event.id, "title": event.title, "status": event.status, "public_safe": True, "payload": payload}


def _seed_instance(
    db: Session,
    *,
    event_id: int,
    template_id: str,
    template_version: str,
    import_id: str | None,
    wished_ids: set[str],
) -> EventOrganizerChecklist:
    instance = EventOrganizerChecklist(
        event_id=event_id,
        template_id=template_id,
        template_version=template_version,
        import_id=import_id,
    )
    db.add(instance)
    for item in load_organizer_catalog()["items"]:
        wished = item["id"] in wished_ids
        db.add(
            EventOrganizerChecklistItem(
                event_id=event_id,
                item_id=item["id"],
                title=item["title"],
                description=item.get("description") or None,
                section_title=item.get("section_title"),
                priority=item.get("priority") or "base",
                status="not_started",
                comment=WISH_COMMENT if wished else None,
                imported_wish=wished,
                is_custom=False,
                sort_order=int(item.get("sort_order") or 0),
            )
        )
    db.flush()
    return instance
