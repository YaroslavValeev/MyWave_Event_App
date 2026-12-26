"""Structured judge scoring → panel aggregate → result draft."""

from __future__ import annotations

import json

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.roles import EVENT_WRITE_ROLES, Role
from app.domain.scoring_engines import (
    ScoringError,
    aggregate_panel,
    judge_sheet_total,
    normalize_criteria_scores,
)
from app.domain.rules_catalog import RULES_PACKS, default_rules_pack_for
from app.models.heat import Heat, StartListEntry
from app.models.judge_score import JudgeScore
from app.models.participant import Participant
from app.models.user import User
from app.schemas.scoring import JudgeScoreSubmit
from app.services.audit_service import append_audit
from app.services.event_service import EventServiceError, can_write_events, get_event
from app.services.judge_assignment_service import (
    assert_judge_event_access,
    assert_judge_heat_access,
    assigned_heat_ids,
    event_has_heats,
)
from app.services.result_service import upsert_draft_result
from app.services.rules_profile_service import get_rules_profile

JUDGE_SCORE_ROLES = EVENT_WRITE_ROLES | frozenset({Role.judge})


def _role(user: User) -> Role:
    return Role(user.role)


def can_submit_judge_score(user: User) -> bool:
    return _role(user) in JUDGE_SCORE_ROLES


def resolve_pack_for_event(db: Session, *, event_id: int, actor: User) -> tuple[str, dict]:
    profile = get_rules_profile(db, event_id=event_id, actor=actor)
    if profile is None:
        return "MANUAL_PLACE_v1", dict(RULES_PACKS.get("MANUAL_PLACE_v1") or {})
    packs = json.loads(profile.rules_packs_json or "{}")
    codes = json.loads(profile.discipline_codes_json or "[]")
    if not codes:
        return "MANUAL_PLACE_v1", dict(RULES_PACKS.get("MANUAL_PLACE_v1") or {})
    # Primary discipline = first selected
    pack_id = packs.get(codes[0]) or default_rules_pack_for(codes[0])
    meta = dict(RULES_PACKS.get(pack_id) or {})
    meta["id"] = pack_id
    return str(pack_id), meta


def resolve_engine_for_event(db: Session, *, event_id: int, actor: User) -> str:
    _pack_id, meta = resolve_pack_for_event(db, event_id=event_id, actor=actor)
    return str(meta.get("engine") or "MANUAL_PLACE")


def pack_scale(meta: dict) -> tuple[float, float]:
    min_score = float(meta.get("min_score", 0) or 0)
    max_score = float(meta.get("max_score", 100) or 100)
    return min_score, max_score


def _criteria_equal(stored_json: str, incoming: dict[str, float]) -> bool:
    try:
        stored = json.loads(stored_json or "{}")
    except json.JSONDecodeError:
        stored = {}
    if not isinstance(stored, dict):
        return False
    if set(stored) != set(incoming):
        return False
    for key, value in incoming.items():
        try:
            if float(stored[key]) != float(value):
                return False
        except (TypeError, ValueError):
            return False
    return True


def _idempotent_replay_or_conflict(
    row: JudgeScore,
    *,
    data: JudgeScoreSubmit,
    criteria_norm: dict[str, float],
) -> JudgeScore:
    same_identity = (
        row.participant_id == data.participant_id
        and row.heat_id == data.heat_id
        and row.attempt_no == data.attempt_no
    )
    same_scores = _criteria_equal(row.criteria_json, criteria_norm)
    same_notes = (row.notes or None) == (data.notes or None)
    if same_identity and same_scores and same_notes:
        return row
    raise EventServiceError(
        "idempotency_conflict",
        (
            "Повтор с тем же Idempotency-Key, но другими данными листа. "
            "Первая версия сохранена, тихой перезаписи нет."
        ),
        409,
    )


def _find_sheet(
    db: Session,
    *,
    event_id: int,
    participant_id: int,
    judge_user_id: int,
    attempt_no: int,
    heat_id: int | None,
) -> JudgeScore | None:
    stmt = select(JudgeScore).where(
        JudgeScore.event_id == event_id,
        JudgeScore.participant_id == participant_id,
        JudgeScore.judge_user_id == judge_user_id,
        JudgeScore.attempt_no == attempt_no,
    )
    if heat_id is not None:
        stmt = stmt.where(JudgeScore.heat_id == heat_id)
    else:
        stmt = stmt.where(JudgeScore.heat_id.is_(None))
    return db.scalar(stmt)


def list_judge_scores(
    db: Session,
    *,
    event_id: int,
    actor: User,
    participant_id: int | None = None,
    heat_id: int | None = None,
) -> list[JudgeScore]:
    get_event(db, event_id=event_id, actor=actor)
    if _role(actor) == Role.judge:
        assert_judge_event_access(db, event_id=event_id, actor=actor)
        if heat_id is not None:
            assert_judge_heat_access(db, event_id=event_id, heat_id=heat_id, actor=actor)
    stmt = select(JudgeScore).where(JudgeScore.event_id == event_id)
    if participant_id is not None:
        stmt = stmt.where(JudgeScore.participant_id == participant_id)
    if heat_id is not None:
        stmt = stmt.where(JudgeScore.heat_id == heat_id)
    if _role(actor) == Role.judge:
        stmt = stmt.where(JudgeScore.judge_user_id == actor.id)
        heat_ids = assigned_heat_ids(db, event_id=event_id, judge_user_id=actor.id)
        if event_has_heats(db, event_id):
            if not heat_ids:
                return []
            stmt = stmt.where(JudgeScore.heat_id.in_(heat_ids))
    return list(db.scalars(stmt.order_by(JudgeScore.id.desc())).all())


def submit_judge_score(
    db: Session,
    *,
    event_id: int,
    actor: User,
    data: JudgeScoreSubmit,
    audit_enabled: bool = True,
) -> JudgeScore:
    if not can_submit_judge_score(actor):
        raise EventServiceError("forbidden", "Insufficient role to submit judge scores", 403)

    get_event(db, event_id=event_id, actor=actor, require_mutable=True)
    part = db.get(Participant, data.participant_id)
    if part is None or part.event_id != event_id:
        raise EventServiceError("invalid_participant", "Participant not found for event", 400)

    has_heats = event_has_heats(db, event_id)
    if has_heats and data.heat_id is None:
        raise EventServiceError(
            "heat_required",
            "Для события с заездами укажите heat_id: оценка привязывается к заезду.",
            400,
        )
    if data.heat_id is not None:
        heat = db.get(Heat, data.heat_id)
        if heat is None or heat.event_id != event_id:
            raise EventServiceError("invalid_heat", "Heat not found for event", 400)
        entry = db.scalar(
            select(StartListEntry).where(
                StartListEntry.heat_id == data.heat_id,
                StartListEntry.participant_id == data.participant_id,
            )
        )
        if entry is None:
            raise EventServiceError(
                "athlete_not_in_heat",
                "Спортсмен не входит в стартовый список этого заезда.",
                400,
            )
        if entry.status in {"dns", "dnf"}:
            raise EventServiceError(
                "athlete_not_scorable",
                "Нельзя оценивать спортсмена со статусом DNS/DNF.",
                400,
            )
    assert_judge_heat_access(db, event_id=event_id, heat_id=data.heat_id, actor=actor)

    idem = (data.idempotency_key or "").strip() or None

    _pack_id, pack = resolve_pack_for_event(db, event_id=event_id, actor=actor)
    engine = str(pack.get("engine") or "MANUAL_PLACE")
    requested_engine = (data.engine or "").strip() or None
    if requested_engine and requested_engine != engine:
        raise EventServiceError(
            "engine_mismatch",
            "Движок оценки задаёт rule-pack события, клиент не может его подменить.",
            400,
        )
    if engine == "MANUAL_PLACE":
        raise EventServiceError(
            "engine_manual",
            "Event uses manual/photo protocol mode — use Results or ProtocolCapture",
            400,
        )

    min_score, max_score = pack_scale(pack)
    try:
        criteria_norm = normalize_criteria_scores(
            engine,
            data.criteria,
            min_score=min_score,
            max_score=max_score,
        )
        total = judge_sheet_total(
            engine,
            criteria_norm,
            min_score=min_score,
            max_score=max_score,
        )
    except ScoringError as exc:
        raise EventServiceError(exc.code, exc.message, 400) from exc

    if idem:
        by_key = db.scalar(
            select(JudgeScore).where(
                JudgeScore.event_id == event_id,
                JudgeScore.judge_user_id == actor.id,
                JudgeScore.idempotency_key == idem,
            )
        )
        if by_key is not None:
            return _idempotent_replay_or_conflict(
                by_key, data=data, criteria_norm=criteria_norm
            )

    existing = _find_sheet(
        db,
        event_id=event_id,
        participant_id=data.participant_id,
        judge_user_id=actor.id,
        attempt_no=data.attempt_no,
        heat_id=data.heat_id,
    )
    if existing is not None:
        server_version = int(existing.version or 1)
        if data.expected_version is None:
            raise EventServiceError(
                "version_required",
                (
                    f"Для обновления листа нужен expected_version={server_version}. "
                    "Повтор без версии не перезаписывает оценку."
                ),
                409,
            )
        if data.expected_version != server_version:
            raise EventServiceError(
                "version_conflict",
                (
                    f"Конфликт версии оценки: сервер v{server_version}, "
                    f"клиент ожидал v{data.expected_version}. "
                    "Обновите лист и повторите без silent overwrite."
                ),
                409,
            )
        values = {
            "engine": engine,
            "heat_id": data.heat_id,
            "criteria_json": json.dumps(criteria_norm, ensure_ascii=False),
            "total": total,
            "notes": data.notes,
            "version": server_version + 1,
        }
        # Keep the latest accepted operation key so a lost HTTP response can
        # be retried with the same Idempotency-Key without a second version bump.
        if idem:
            values["idempotency_key"] = idem
        try:
            result = db.execute(
                update(JudgeScore)
                .where(JudgeScore.id == existing.id, JudgeScore.version == server_version)
                .values(**values)
            )
            db.flush()
        except IntegrityError:
            db.rollback()
            if idem:
                by_key = db.scalar(
                    select(JudgeScore).where(
                        JudgeScore.event_id == event_id,
                        JudgeScore.judge_user_id == actor.id,
                        JudgeScore.idempotency_key == idem,
                    )
                )
                if by_key is not None:
                    return _idempotent_replay_or_conflict(
                        by_key, data=data, criteria_norm=criteria_norm
                    )
            raise EventServiceError(
                "sheet_conflict",
                "Одновременная запись листа отклонена. Оценка не потеряна молча.",
                409,
            )
        db.expire_all()
        row = db.get(JudgeScore, existing.id)
        wrote_ours = (
            row is not None
            and int(row.version or 1) == server_version + 1
            and _criteria_equal(row.criteria_json, criteria_norm)
            and float(row.total) == float(total)
        )
        if result.rowcount == 0 or not wrote_ours:
            db.rollback()
            current = db.get(JudgeScore, existing.id)
            current_version = int(current.version or 1) if current is not None else server_version
            raise EventServiceError(
                "version_conflict",
                (
                    f"Конфликт версии оценки: сервер v{current_version}, "
                    f"клиент ожидал v{data.expected_version}. "
                    "Одновременное обновление не перезаписывает чужую оценку."
                ),
                409,
            )
    else:
        row = JudgeScore(
            event_id=event_id,
            participant_id=data.participant_id,
            heat_id=data.heat_id,
            judge_user_id=actor.id,
            attempt_no=data.attempt_no,
            engine=engine,
            criteria_json=json.dumps(criteria_norm, ensure_ascii=False),
            total=total,
            notes=data.notes,
            version=1,
            idempotency_key=idem,
        )
        db.add(row)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            if idem:
                by_key = db.scalar(
                    select(JudgeScore).where(
                        JudgeScore.event_id == event_id,
                        JudgeScore.judge_user_id == actor.id,
                        JudgeScore.idempotency_key == idem,
                    )
                )
                if by_key is not None:
                    return _idempotent_replay_or_conflict(
                        by_key, data=data, criteria_norm=criteria_norm
                    )
            raced = _find_sheet(
                db,
                event_id=event_id,
                participant_id=data.participant_id,
                judge_user_id=actor.id,
                attempt_no=data.attempt_no,
                heat_id=data.heat_id,
            )
            if raced is not None:
                raise EventServiceError(
                    "version_conflict",
                    (
                        f"Лист уже создан другим запросом (сервер v{int(raced.version or 1)}). "
                        "Повторите с expected_version, без silent overwrite."
                    ),
                    409,
                )
            raise EventServiceError(
                "sheet_conflict",
                "Одновременная запись листа отклонена. Оценка не потеряна молча.",
                409,
            )

    append_audit(
        db,
        action="judge_score.submit",
        actor_user_id=actor.id,
        actor_email=actor.email,
        entity_type="judge_score",
        entity_id=str(row.id),
        payload={
            "participant_id": data.participant_id,
            "engine": engine,
            "total": total,
            "attempt_no": data.attempt_no,
            "version": row.version,
            "idempotency_key": idem,
        },
        enabled=audit_enabled,
    )
    db.commit()
    db.refresh(row)
    return row


def aggregate_to_result(
    db: Session,
    *,
    event_id: int,
    actor: User,
    participant_id: int,
    heat_id: int | None = None,
    attempt_no: int = 1,
    write_result_draft: bool = True,
    place: int | None = None,
    audit_enabled: bool = True,
) -> dict:
    if not can_write_events(actor):
        raise EventServiceError("forbidden", "Only organizer+ can aggregate panel scores", 403)

    get_event(db, event_id=event_id, actor=actor, require_mutable=True)
    has_heats = event_has_heats(db, event_id)
    if has_heats and heat_id is None:
        raise EventServiceError(
            "heat_required",
            "Для события с заездами укажите heat_id: агрегация не смешивает листы разных заездов.",
            400,
        )
    if heat_id is not None:
        heat = db.get(Heat, heat_id)
        if heat is None or heat.event_id != event_id:
            raise EventServiceError("invalid_heat", "Heat not found for event", 400)
    stmt = select(JudgeScore).where(
        JudgeScore.event_id == event_id,
        JudgeScore.participant_id == participant_id,
        JudgeScore.attempt_no == attempt_no,
    )
    if heat_id is not None:
        stmt = stmt.where(JudgeScore.heat_id == heat_id)
    else:
        stmt = stmt.where(JudgeScore.heat_id.is_(None))
    sheets = list(db.scalars(stmt).all())
    if not sheets:
        raise EventServiceError("no_scores", "No judge scores for this participant/attempt", 400)

    engine = sheets[0].engine
    try:
        panel = aggregate_panel(
            engine,
            [s.total for s in sheets],
            drop_extremes=(engine == "WSWS_DRIVE" and len(sheets) >= 5),
        )
    except ScoringError as exc:
        raise EventServiceError(exc.code, exc.message, 400) from exc

    result_id = None
    if write_result_draft:
        result = upsert_draft_result(
            db,
            event_id=event_id,
            actor=actor,
            participant_id=participant_id,
            score=panel["panel_score"],
            place=place,
            heat_id=heat_id,
            attempt_no=attempt_no,
            notes=f"panel:{engine}; judges={panel['judge_count']}",
            audit_enabled=audit_enabled,
        )
        result_id = result.id

    append_audit(
        db,
        action="judge_score.aggregate",
        actor_user_id=actor.id,
        actor_email=actor.email,
        entity_type="result" if result_id else "event",
        entity_id=str(result_id or event_id),
        payload={"participant_id": participant_id, **panel},
        enabled=audit_enabled,
    )
    db.commit()

    return {**panel, "result_id": result_id, "detail": panel}


def score_out(row: JudgeScore) -> dict:
    try:
        criteria = json.loads(row.criteria_json or "{}")
    except json.JSONDecodeError:
        criteria = {}
    return {
        "id": row.id,
        "event_id": row.event_id,
        "participant_id": row.participant_id,
        "heat_id": row.heat_id,
        "judge_user_id": row.judge_user_id,
        "attempt_no": row.attempt_no,
        "engine": row.engine,
        "criteria": criteria,
        "total": row.total,
        "notes": row.notes,
        "version": int(getattr(row, "version", 1) or 1),
        "idempotency_key": getattr(row, "idempotency_key", None),
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }
