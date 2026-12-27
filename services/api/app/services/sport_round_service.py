"""SportRound CRUD + integrity checks (CHAMP-03.1)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.roles import EVENT_WRITE_ROLES, Role
from app.models.category import Category
from app.models.sport_round import SportRound
from app.models.user import User
from app.services.audit_service import append_audit
from app.services.event_service import EventServiceError, can_write_events, get_event

ROUND_KINDS = frozenset(
    {"qualification", "lcq", "quarterfinal", "semifinal", "final"}
)
ROUND_STATUSES = frozenset({"planned", "ready", "live", "completed", "cancelled"})


def _role(user: User) -> Role:
    return Role(user.role)


def list_sport_rounds(
    db: Session,
    *,
    event_id: int,
    actor: User | None,
    category_id: int | None = None,
) -> list[SportRound]:
    get_event(db, event_id=event_id, actor=actor)
    stmt = (
        select(SportRound)
        .where(SportRound.event_id == event_id)
        .order_by(SportRound.sort_order, SportRound.id)
    )
    if category_id is not None:
        stmt = stmt.where(SportRound.category_id == category_id)
    return list(db.scalars(stmt).all())


def get_sport_round(
    db: Session,
    *,
    event_id: int,
    sport_round_id: int,
    actor: User | None,
) -> SportRound:
    get_event(db, event_id=event_id, actor=actor)
    row = db.get(SportRound, sport_round_id)
    if row is None or row.event_id != event_id:
        raise EventServiceError("sport_round_not_found", "Sport round not found for event", 404)
    return row


def assert_sport_round_belongs(
    db: Session,
    *,
    event_id: int,
    sport_round_id: int,
    category_id: int | None = None,
) -> SportRound:
    """Validate sport_round exists and matches event (+ optional category)."""
    row = db.get(SportRound, sport_round_id)
    if row is None:
        raise EventServiceError("sport_round_not_found", "Sport round not found", 404)
    if row.event_id != event_id:
        raise EventServiceError(
            "sport_round_wrong_event",
            "Sport round belongs to another event",
            400,
        )
    if category_id is not None and row.category_id != category_id:
        raise EventServiceError(
            "sport_round_wrong_category",
            "Sport round belongs to another category",
            400,
        )
    return row


def create_sport_round(
    db: Session,
    *,
    event_id: int,
    actor: User,
    category_id: int,
    round_kind: str,
    code: str,
    title_ru: str,
    rules_pack_id: str,
    discipline_code: str | None = None,
    sort_order: int = 0,
    bracket_pack_id: str | None = None,
    bracket_version: str | None = None,
    lcq_enabled: bool | None = None,
    notes: str | None = None,
    audit_enabled: bool = True,
) -> SportRound:
    if not can_write_events(actor):
        raise EventServiceError("forbidden", "Insufficient role to manage sport rounds", 403)
    get_event(db, event_id=event_id, actor=actor, require_mutable=True)

    if round_kind not in ROUND_KINDS:
        raise EventServiceError(
            "invalid_round_kind",
            f"round_kind must be one of {sorted(ROUND_KINDS)}",
            400,
        )

    cat = db.get(Category, category_id)
    if cat is None or cat.event_id != event_id:
        raise EventServiceError("invalid_category", "Category not found for event", 400)

    disc = (discipline_code or cat.discipline or "").strip() or None

    row = SportRound(
        event_id=event_id,
        category_id=category_id,
        discipline_code=disc,
        round_kind=round_kind,
        code=code.strip()[:64],
        title_ru=title_ru.strip()[:255],
        sort_order=sort_order,
        status="planned",
        rules_pack_id=rules_pack_id.strip()[:64],
        bracket_pack_id=(bracket_pack_id or None),
        bracket_version=(bracket_version or None),
        lcq_enabled=lcq_enabled,
        notes=notes,
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise EventServiceError(
            "code_taken",
            "Sport round code already exists for this category",
            409,
        ) from exc

    append_audit(
        db,
        action="sport_round.create",
        actor_user_id=actor.id,
        actor_email=actor.email,
        entity_type="sport_round",
        entity_id=str(row.id),
        payload={
            "event_id": event_id,
            "category_id": category_id,
            "round_kind": round_kind,
            "code": row.code,
            "rules_pack_id": row.rules_pack_id,
        },
        enabled=audit_enabled,
    )
    db.commit()
    db.refresh(row)
    return row


def get_bracket_plan(*, pack_id: str, participant_count: int) -> dict:
    """Resolve bracket entry for N or return unsupported payload for UI/API."""
    from app.domain.sport_rounds.brackets import BracketError, load_bracket_pack, lookup_entry

    pack = load_bracket_pack(pack_id)
    invariants = pack.get("invariants") or {}
    notes = list(pack.get("notes") or [])
    try:
        entry = lookup_entry(pack_id, participant_count)
    except BracketError as exc:
        if exc.code == "unsupported_n":
            return {
                "pack_id": pack_id,
                "participant_count": participant_count,
                "supported": False,
                "message_ru": f"Не поддерживается: нет схемы кругов для N={participant_count}",
                "lcq_decision_owner": invariants.get("lcq_decision_owner", "chief_judge"),
                "lcq_optional": bool(invariants.get("lcq_optional", True)),
                "entry": None,
                "notes": notes,
            }
        raise EventServiceError(exc.code, exc.message, 400) from exc
    return {
        "pack_id": pack_id,
        "participant_count": participant_count,
        "supported": True,
        "message_ru": "Схема кругов найдена (пакет DRAFT — решение ГС по LCQ отдельно).",
        "lcq_decision_owner": invariants.get("lcq_decision_owner", "chief_judge"),
        "lcq_optional": bool(invariants.get("lcq_optional", True)),
        "entry": entry,
        "notes": notes,
    }


def is_chief_judge_for_event(db: Session, *, event_id: int, actor: User) -> bool:
    """Chief judge = Role.chief_judge OR Official linked to user with chief position."""
    try:
        if _role(actor) == Role.chief_judge:
            return True
        if _role(actor) == Role.platform_admin:
            return True
    except ValueError:
        pass

    from app.models.official import Official

    rows = list(
        db.scalars(select(Official).where(Official.event_id == event_id, Official.user_id == actor.id)).all()
    )
    for off in rows:
        pos = (off.position or "").strip().lower()
        if "chief_judge" in pos or "главн" in pos and "суд" in pos:
            return True
    return False
