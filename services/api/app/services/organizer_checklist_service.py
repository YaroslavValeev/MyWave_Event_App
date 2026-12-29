"""Event-owned organizer checklist instance and site import handoff."""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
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
from app.domain.consent import PURPOSE_PUBLISH
from app.services.audit_service import append_audit
from app.services.consent_service import has_active_consent
from app.services.event_service import EventServiceError, can_write_events, create_event, get_event
from app.services.organizer_catalog import (
    CATALOG_ID,
    CATALOG_VERSION,
    load_organizer_catalog,
)
from app.services.organizer_checklist_auto import sync_auto_confirm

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

    existing = _session_by_idempotency_key(db, data.idempotency_key)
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
    try:
        db.commit()
    except IntegrityError:
        # Parallel retry with the same key: keep one import bound to one future event.
        db.rollback()
        raced = _session_by_idempotency_key(db, data.idempotency_key)
        if raced is None:
            raise
        return raced, True
    db.refresh(session)
    return session, False


def _session_by_idempotency_key(db: Session, idempotency_key: str) -> ChecklistImportSession | None:
    return db.scalar(
        select(ChecklistImportSession).where(
            ChecklistImportSession.idempotency_key == idempotency_key
        )
    )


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
    require_organizer_staff(
        actor,
        unauthorized_message="Создать черновик соревнования можно только после входа",
        forbidden_message="Создать черновик соревнования может организатор или администратор",
    )
    last_error: Exception | None = None
    for _attempt in range(8):
        try:
            return _consume_import_once(
                db,
                import_id=import_id,
                actor=actor,
                audit_enabled=audit_enabled,
            )
        except (IntegrityError, OperationalError) as exc:
            last_error = exc
            db.rollback()
            session = get_import_session(db, import_id)
            bound = _event_bound_to_import(db, session)
            if bound is not None:
                return bound, True
    if last_error is not None:
        raise last_error
    raise EventServiceError("conflict", "Не удалось завершить импорт чек-листа", 409)


def _consume_import_once(
    db: Session,
    *,
    import_id: str,
    actor: User,
    audit_enabled: bool,
) -> tuple[Event, bool]:
    session = get_import_session(db, import_id)
    bound = _event_bound_to_import(db, session)
    if bound is not None:
        return bound, True

    slug = _draft_slug(session.import_id)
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
    # Re-read after event create: a parallel consume may already have bound this import.
    session = get_import_session(db, import_id)
    bound = _event_bound_to_import(db, session)
    if bound is not None and bound.id != event.id:
        return bound, True
    session.consumed_event_id = event.id
    if session.consumed_by_user_id is None:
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
    reused = session.consumed_by_user_id != actor.id
    return event, reused


def _draft_slug(import_id: str) -> str:
    return f"checklist-draft-{import_id[:10].lower().replace('_', 'x').replace('-', 'y')}"


def _event_bound_to_import(db: Session, session: ChecklistImportSession) -> Event | None:
    if session.consumed_event_id is not None:
        event = db.get(Event, session.consumed_event_id)
        if event is None:
            raise EventServiceError("not_found", "Связанное событие не найдено", 404)
        return event
    instance = db.scalar(
        select(EventOrganizerChecklist).where(EventOrganizerChecklist.import_id == session.import_id)
    )
    if instance is None:
        return None
    event = db.get(Event, instance.event_id)
    if event is None:
        return None
    session.consumed_event_id = event.id
    db.flush()
    return event


def require_organizer_staff(
    actor: User | None,
    *,
    unauthorized_message: str,
    forbidden_message: str,
) -> User:
    if actor is None:
        raise EventServiceError("unauthorized", unauthorized_message, 401)
    if not can_write_events(actor):
        raise EventServiceError("forbidden", forbidden_message, 403)
    return actor


def ensure_organizer_checklist(
    db: Session,
    *,
    event_id: int,
    actor: User,
) -> EventOrganizerChecklist:
    require_organizer_staff(
        actor,
        unauthorized_message="Внутренний чек-лист организатора доступен только после входа",
        forbidden_message="Внутренний чек-лист организатора доступен организатору или администратору",
    )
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


def list_organizer_items_synced(db: Session, event_id: int) -> list[EventOrganizerChecklistItem]:
    """Load items and apply server-side auto-confirm (revoke when SoT changes)."""
    items = list_organizer_items(db, event_id)
    if sync_auto_confirm(db, event_id=event_id, items=items):
        items = list_organizer_items(db, event_id)
    return items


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
    if kind in {"official", "sport"}:
        require_organizer_staff(
            actor,
            unauthorized_message="Внутренний предпросмотр доступен только после входа организатора",
            forbidden_message="Внутренний предпросмотр доступен организатору или администратору",
        )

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
            _spectator_participant_card(participant)
            for participant in participants
            if _may_publish_spectator_name(db, participant)
        ],
        "published_results": [
            {
                "participant_id": r.participant_id,
                "score": r.score,
                "place": getattr(r, "place", None),
            }
            for r in published_results
            if _result_name_may_be_public(db, r, participants)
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


def _may_publish_spectator_name(db: Session, participant: Participant) -> bool:
    if not participant.user_id:
        return False
    return has_active_consent(db, user_id=participant.user_id, purpose=PURPOSE_PUBLISH)


def _spectator_participant_card(participant: Participant) -> dict:
    return {
        "display_name": participant.full_name,
        "club": participant.club,
    }


def _result_name_may_be_public(db: Session, result: Result, participants: list[Participant]) -> bool:
    participant = next((row for row in participants if row.id == result.participant_id), None)
    if participant is None:
        return False
    return _may_publish_spectator_name(db, participant)


def _seed_instance(
    db: Session,
    *,
    event_id: int,
    template_id: str,
    template_version: str,
    import_id: str | None,
    wished_ids: set[str],
) -> EventOrganizerChecklist:
    existing = db.scalar(
        select(EventOrganizerChecklist).where(EventOrganizerChecklist.event_id == event_id)
    )
    if existing is not None:
        return existing
    if import_id:
        by_import = db.scalar(
            select(EventOrganizerChecklist).where(EventOrganizerChecklist.import_id == import_id)
        )
        if by_import is not None:
            return by_import
    instance = EventOrganizerChecklist(
        event_id=event_id,
        template_id=template_id,
        template_version=template_version,
        import_id=import_id,
    )
    try:
        with db.begin_nested():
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
    except IntegrityError:
        existing = db.scalar(
            select(EventOrganizerChecklist).where(EventOrganizerChecklist.event_id == event_id)
        )
        if existing is not None:
            return existing
        if import_id:
            by_import = db.scalar(
                select(EventOrganizerChecklist).where(EventOrganizerChecklist.import_id == import_id)
            )
            if by_import is not None:
                return by_import
        raise
    return instance
