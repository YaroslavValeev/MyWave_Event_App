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
    """Chief judge for event = appointment in officials (not global role alone)."""
    try:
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


def _ranked_group_places(
    db: Session,
    *,
    event_id: int,
    sport_round_id: int,
) -> list[list[int]]:
    """Approved places per heat of a sport round (ordered by place)."""
    from app.models.heat import Heat
    from app.models.result import Result

    heats = list(
        db.scalars(
            select(Heat)
            .where(Heat.event_id == event_id, Heat.sport_round_id == sport_round_id)
            .order_by(Heat.heat_number, Heat.id)
        ).all()
    )
    if not heats:
        raise EventServiceError("no_heats", "В исходном круге нет стартовых групп", 400)

    approved_statuses = frozenset({"verified", "published"})
    group_places: list[list[int]] = []
    for heat in heats:
        rows = list(
            db.scalars(
                select(Result)
                .where(
                    Result.event_id == event_id,
                    Result.heat_id == heat.id,
                    Result.status.in_(tuple(approved_statuses)),
                )
                .order_by(Result.place.asc().nulls_last(), Result.id)
            ).all()
        )
        ranked: list[int] = []
        for res in rows:
            if res.place is None:
                raise EventServiceError(
                    "place_not_approved",
                    f"Участник {res.participant_id}: место не утверждено в группе {heat.code}",
                    400,
                )
            ranked.append(res.participant_id)
        group_places.append(ranked)
    return group_places


def _find_qualification_round(
    db: Session,
    *,
    event_id: int,
    category_id: int,
    bracket_pack_id: str | None,
) -> SportRound | None:
    rows = list(
        db.scalars(
            select(SportRound)
            .where(
                SportRound.event_id == event_id,
                SportRound.category_id == category_id,
                SportRound.round_kind == "qualification",
            )
            .order_by(SportRound.id.desc())
        ).all()
    )
    if not rows:
        return None
    if bracket_pack_id:
        for row in rows:
            if (row.bracket_pack_id or "") == bracket_pack_id:
                return row
    return rows[0]


def form_next_round_from_approved_places(
    db: Session,
    *,
    event_id: int,
    actor: User,
    source_sport_round_id: int,
    target_round_kind: str,
    code: str,
    title_ru: str,
    rules_pack_id: str,
    bracket_pack_id: str,
    participant_count: int,
    extra_participant_ids: list[int] | None = None,
    audit_enabled: bool = True,
) -> dict:
    """Create next sport round + heats/start lists from verified places in source round.

    LCQ path:
    - qualification → lcq: пул = не прошедшие напрямую (после top_each).
    - lcq → semifinal/final: победители LCQ + прямые из квалификации, без дублей.
    """
    from app.domain.sport_rounds.brackets import (
        BracketError,
        advance_by_places,
        lookup_entry,
        lcq_pool_by_places,
        validate_group_sizes,
    )
    from app.models.heat import Heat
    from app.services.heat_service import add_start_list_entry, create_heat

    if target_round_kind not in ROUND_KINDS:
        raise EventServiceError("invalid_round_kind", f"Unknown target round {target_round_kind}", 400)

    source = get_sport_round(db, event_id=event_id, sport_round_id=source_sport_round_id, actor=actor)
    source_kind = source.round_kind
    try:
        entry = lookup_entry(bracket_pack_id, participant_count)
    except BracketError as exc:
        raise EventServiceError(exc.code, exc.message, 400) from exc

    group_places = _ranked_group_places(db, event_id=event_id, sport_round_id=source_sport_round_id)

    # --- qualification → LCQ (non-advancers) ---
    if target_round_kind == "lcq":
        if source_kind != "qualification":
            raise EventServiceError(
                "advance_target_mismatch",
                "Последний шанс формируется только из квалификации",
                400,
            )
        lcq_stage = entry.get("lcq")
        if not lcq_stage:
            raise EventServiceError("target_stage_missing", "В пакете нет этапа последнего шанса", 400)
        source_stage = entry.get("qualification") or {}
        adv = source_stage.get("advance") or {}
        top_each = int(adv.get("top_each") or 0)
        if top_each < 1:
            raise EventServiceError("advance_not_defined", "Нет top_each для квалификации", 400)
        try:
            advanced = lcq_pool_by_places(group_places, top_each=top_each)
        except BracketError as exc:
            raise EventServiceError(exc.code, exc.message, 400) from exc
        if not advanced:
            raise EventServiceError("lcq_pool_empty", "Пул последнего шанса пуст", 400)

    # --- LCQ → next stage: merge direct advancers + LCQ winners ---
    elif source_kind == "lcq":
        lcq_stage = entry.get("lcq") or {}
        adv = lcq_stage.get("advance") or {}
        if not adv:
            raise EventServiceError(
                "advance_not_defined",
                f"Для круга lcq нет правила advance в пакете {bracket_pack_id}",
                400,
            )
        if adv.get("to") != target_round_kind:
            raise EventServiceError(
                "advance_target_mismatch",
                f"Пакет ведёт в {adv.get('to')}, запрошен {target_round_kind}",
                400,
            )
        top_each = int(adv.get("top_each") or 0)
        try:
            lcq_winners = advance_by_places(group_places, top_each=top_each)
        except BracketError as exc:
            raise EventServiceError(exc.code, exc.message, 400) from exc

        qual = _find_qualification_round(
            db,
            event_id=event_id,
            category_id=source.category_id,
            bracket_pack_id=bracket_pack_id,
        )
        if qual is None:
            raise EventServiceError(
                "qualification_missing",
                "Не найдена квалификация той же категории для слияния с LCQ",
                400,
            )
        qual_stage = entry.get("qualification") or {}
        qual_adv = qual_stage.get("advance") or {}
        qual_top = int(qual_adv.get("top_each") or 0)
        if qual_top < 1:
            raise EventServiceError("advance_not_defined", "Нет top_each квалификации", 400)
        if qual_adv.get("to") != target_round_kind:
            raise EventServiceError(
                "advance_target_mismatch",
                f"Квалификация ведёт в {qual_adv.get('to')}, запрошен {target_round_kind}",
                400,
            )
        qual_places = _ranked_group_places(db, event_id=event_id, sport_round_id=qual.id)
        try:
            direct = advance_by_places(qual_places, top_each=qual_top)
        except BracketError as exc:
            raise EventServiceError(exc.code, exc.message, 400) from exc

        advanced = list(direct)
        for pid in lcq_winners:
            if pid in advanced:
                raise EventServiceError(
                    "lcq_duplicate",
                    f"Участник {pid} уже прошёл напрямую и не может быть из LCQ",
                    400,
                )
            advanced.append(pid)
        if extra_participant_ids:
            for pid in extra_participant_ids:
                if pid not in advanced:
                    advanced.append(pid)

    # --- standard advance (qualification → semi/final without LCQ merge) ---
    else:
        source_stage = entry.get(source_kind)
        if not source_stage or not source_stage.get("advance"):
            raise EventServiceError(
                "advance_not_defined",
                f"Для круга {source_kind} нет правила advance в пакете {bracket_pack_id}",
                400,
            )
        adv = source_stage["advance"]
        top_each = int(adv.get("top_each") or 0)
        if adv.get("to") != target_round_kind:
            raise EventServiceError(
                "advance_target_mismatch",
                f"Пакет ведёт в {adv.get('to')}, запрошен {target_round_kind}",
                400,
            )
        try:
            advanced = advance_by_places(group_places, top_each=top_each)
        except BracketError as exc:
            raise EventServiceError(exc.code, exc.message, 400) from exc
        if extra_participant_ids:
            for pid in extra_participant_ids:
                if pid not in advanced:
                    advanced.append(pid)

    if len(advanced) != len(set(advanced)):
        raise EventServiceError("duplicate_seed", "В посеве есть дубли участников", 400)

    target = create_sport_round(
        db,
        event_id=event_id,
        actor=actor,
        category_id=source.category_id,
        round_kind=target_round_kind,
        code=code,
        title_ru=title_ru,
        rules_pack_id=rules_pack_id,
        bracket_pack_id=bracket_pack_id,
        lcq_enabled=True if target_round_kind == "lcq" else None,
        audit_enabled=audit_enabled,
    )

    target_stage = entry.get(target_round_kind)
    if not target_stage:
        raise EventServiceError("target_stage_missing", f"Нет этапа {target_round_kind} в пакете", 400)
    try:
        group_sizes = validate_group_sizes(target_stage)
    except BracketError as exc:
        raise EventServiceError(exc.code, exc.message, 400) from exc
    if sum(group_sizes) < len(advanced):
        raise EventServiceError(
            "seed_overflow",
            f"Прошло {len(advanced)} участников, группы вмещают {sum(group_sizes)}",
            400,
        )

    created_heats: list[Heat] = []
    offset = 0
    for gi, size in enumerate(group_sizes, start=1):
        if offset >= len(advanced):
            break
        chunk = advanced[offset : offset + size]
        offset += len(chunk)
        heat = create_heat(
            db,
            event_id=event_id,
            actor=actor,
            code=f"{code}-g{gi}",
            title=f"{title_ru} — группа {gi}",
            category_id=source.category_id,
            sport_round_id=target.id,
            heat_number=gi,
            audit_enabled=audit_enabled,
        )
        created_heats.append(heat)
        for order, pid in enumerate(chunk, start=1):
            add_start_list_entry(
                db,
                event_id=event_id,
                heat_id=heat.id,
                actor=actor,
                participant_id=pid,
                start_order=order,
                audit_enabled=False,
                commit=False,
            )
    db.commit()

    return {
        "source_sport_round_id": source_sport_round_id,
        "target_sport_round": target,
        "advanced_participant_ids": advanced,
        "heats": created_heats,
    }
