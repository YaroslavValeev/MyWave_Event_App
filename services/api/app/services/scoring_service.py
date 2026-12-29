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
    best_of_runs,
    judge_sheet_total,
    normalize_criteria_scores,
)
from app.domain.rules_catalog import RULES_PACKS, default_rules_pack_for
from app.domain.sport_rounds.performance import performance_model_for_pack
from app.domain.sport_rounds.placement_aggregate import resolve_heat_placements
from app.domain.sport_rounds.ranking import RankingError, rank_by_placement_then_score
from app.models.category import Category
from app.models.heat import Heat, StartListEntry
from app.models.judge_score import JudgeScore
from app.models.participant import Participant
from app.models.sport_round import SportRound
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

JUDGE_SCORE_ROLES = EVENT_WRITE_ROLES | frozenset({Role.judge, Role.chief_judge})

_FULL_PANEL_ENGINES = frozenset(
    {"IWWF_WAKESURF_EIDV_2026", "IWWF_CABLE_TI", "IWWF_CABLE_2026", "IWWF_BOAT_EIC"}
)


def engine_name_requires_full_panel(engine: str) -> bool:
    return engine in _FULL_PANEL_ENGINES


def _role(user: User) -> Role:
    return Role(user.role)


def can_submit_judge_score(user: User) -> bool:
    return _role(user) in JUDGE_SCORE_ROLES


def _pack_meta(pack_id: str) -> dict:
    meta = dict(RULES_PACKS.get(pack_id) or {})
    meta["id"] = pack_id
    return meta


def resolve_pack_for_event(
    db: Session,
    *,
    event_id: int,
    actor: User,
    category_id: int | None = None,
    heat_id: int | None = None,
    sport_round_id: int | None = None,
) -> tuple[str, dict]:
    """Resolve rules pack by sport round → category discipline → event profile.

    Multi-discipline events must not silently use the first profile discipline.
    """
    profile = get_rules_profile(db, event_id=event_id, actor=actor)
    packs_map: dict = {}
    profile_codes: list = []
    if profile is not None:
        packs_map = json.loads(profile.rules_packs_json or "{}")
        profile_codes = json.loads(profile.discipline_codes_json or "[]")

    # 1) Explicit sport round
    round_id = sport_round_id
    heat: Heat | None = None
    if heat_id is not None:
        heat = db.get(Heat, heat_id)
        if heat is None or heat.event_id != event_id:
            raise EventServiceError("invalid_heat", "Heat not found for event", 400)
        if round_id is None:
            round_id = heat.sport_round_id
        if category_id is None:
            category_id = heat.category_id

    if round_id is not None:
        sround = db.get(SportRound, round_id)
        if sround is None or sround.event_id != event_id:
            raise EventServiceError("sport_round_not_found", "Sport round not found for event", 404)
        pack_id = sround.rules_pack_id
        meta = _pack_meta(pack_id)
        meta["resolved_via"] = "sport_round"
        meta["sport_round_id"] = sround.id
        meta["discipline_code"] = sround.discipline_code
        return str(pack_id), meta

    # 2) Category discipline
    if category_id is not None:
        cat = db.get(Category, category_id)
        if cat is None or cat.event_id != event_id:
            raise EventServiceError("invalid_category", "Category not found for event", 400)
        disc = (cat.discipline or "").strip()
        if disc:
            pack_id = packs_map.get(disc) or default_rules_pack_for(disc)
            meta = _pack_meta(str(pack_id))
            meta["resolved_via"] = "category_discipline"
            meta["discipline_code"] = disc
            meta["category_id"] = category_id
            return str(pack_id), meta

    # 3) Event profile fallback (single or first) — only if unambiguous
    if not profile_codes:
        return "MANUAL_PLACE_v1", _pack_meta("MANUAL_PLACE_v1")
    if len(profile_codes) > 1 and category_id is None and heat_id is None:
        raise EventServiceError(
            "discipline_ambiguous",
            "В событии несколько дисциплин: укажите category_id или heat_id для выбора пакета правил.",
            400,
        )
    code = profile_codes[0]
    pack_id = packs_map.get(code) or default_rules_pack_for(code)
    meta = _pack_meta(str(pack_id))
    meta["resolved_via"] = "event_profile"
    meta["discipline_code"] = code
    return str(pack_id), meta


def resolve_engine_for_event(
    db: Session,
    *,
    event_id: int,
    actor: User,
    category_id: int | None = None,
    heat_id: int | None = None,
) -> str:
    _pack_id, meta = resolve_pack_for_event(
        db,
        event_id=event_id,
        actor=actor,
        category_id=category_id,
        heat_id=heat_id,
    )
    return str(meta.get("engine") or "MANUAL_PLACE")


def pack_scale(meta: dict) -> tuple[float, float, float]:
    min_score = float(meta.get("min_score", 0) or 0)
    max_score = float(meta.get("max_score", 100) or 100)
    score_step = float(meta.get("score_step", 0.1) or 0.1)
    return min_score, max_score, score_step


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
    rules_pack_id: str | None,
    rules_pack_version: str | None,
    judge_placement: int | None,
) -> JudgeScore:
    same_identity = (
        row.participant_id == data.participant_id
        and row.heat_id == data.heat_id
        and row.attempt_no == data.attempt_no
    )
    same_scores = _criteria_equal(row.criteria_json, criteria_norm)
    same_notes = (row.notes or None) == (data.notes or None)
    same_placement = getattr(row, "judge_placement", None) == judge_placement
    same_pack = (
        getattr(row, "rules_pack_id", None) == rules_pack_id
        and getattr(row, "rules_pack_version", None) == rules_pack_version
    )
    if same_identity and same_scores and same_notes and same_placement and same_pack:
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

    category_id = None
    if data.heat_id is not None:
        heat_row = db.get(Heat, data.heat_id)
        category_id = heat_row.category_id if heat_row else None

    pack_id, pack = resolve_pack_for_event(
        db,
        event_id=event_id,
        actor=actor,
        category_id=category_id,
        heat_id=data.heat_id,
    )
    engine = str(pack.get("engine") or "MANUAL_PLACE")
    pack_version = str(pack.get("version") or "") or None
    requested_engine = (data.engine or "").strip() or None
    if requested_engine and requested_engine != engine:
        raise EventServiceError(
            "engine_mismatch",
            "Движок оценки задаёт rule-pack круга/категории, клиент не может его подменить.",
            400,
        )
    if engine == "MANUAL_PLACE":
        raise EventServiceError(
            "engine_manual",
            "Event uses manual/photo protocol mode — use Results or ProtocolCapture",
            400,
        )

    perf = performance_model_for_pack(pack_id)
    # Strict attempt caps for packs that declare runs / best-of / strict_attempts.
    # Legacy WSWS etc. keep Stage-1 freedom up to schema max (10).
    if pack.get("best_of_runs") or pack.get("strict_attempts") or pack.get("runs"):
        max_attempt = int(
            pack.get("runs")
            or perf.get("scored_units_per_round")
            or perf.get("runs_per_round")
            or 1
        )
        if data.attempt_no < 1 or data.attempt_no > max_attempt:
            raise EventServiceError(
                "attempt_out_of_range",
                f"Для пакета {pack_id} допустимы выступления 1…{max_attempt}, получено {data.attempt_no}",
                400,
            )
    elif data.attempt_no < 1 or data.attempt_no > 10:
        raise EventServiceError(
            "attempt_out_of_range",
            f"attempt_no must be 1…10, got {data.attempt_no}",
            400,
        )

    # Место судьи в группе обязательно к агрегации, но не к первому сохранению критериев:
    # судья сначала ставит оценки, затем — рейтинг группы отдельным экраном.
    judge_placement = data.judge_placement
    if judge_placement is not None and judge_placement < 1:
        raise EventServiceError("invalid_placement", "judge_placement must be >= 1", 400)

    min_score, max_score, score_step = pack_scale(pack)
    try:
        criteria_norm = normalize_criteria_scores(
            engine,
            data.criteria,
            min_score=min_score,
            max_score=max_score,
            score_step=score_step,
        )
        total = judge_sheet_total(
            engine,
            criteria_norm,
            min_score=min_score,
            max_score=max_score,
            score_step=score_step,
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
                by_key,
                data=data,
                criteria_norm=criteria_norm,
                rules_pack_id=pack_id,
                rules_pack_version=pack_version,
                judge_placement=judge_placement,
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
        # Criteria-only resubmit must not wipe a ranking already set on the sheet.
        if judge_placement is None and getattr(existing, "judge_placement", None) is not None:
            judge_placement = int(existing.judge_placement)
        values = {
            "engine": engine,
            "heat_id": data.heat_id,
            "rules_pack_id": pack_id,
            "rules_pack_version": pack_version,
            "judge_placement": judge_placement,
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
                        by_key,
                        data=data,
                        criteria_norm=criteria_norm,
                        rules_pack_id=pack_id,
                        rules_pack_version=pack_version,
                        judge_placement=judge_placement,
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
            rules_pack_id=pack_id,
            rules_pack_version=pack_version,
            judge_placement=judge_placement,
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
                        by_key,
                        data=data,
                        criteria_norm=criteria_norm,
                        rules_pack_id=pack_id,
                        rules_pack_version=pack_version,
                        judge_placement=judge_placement,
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
            "rules_pack_id": pack_id,
            "rules_pack_version": pack_version,
            "judge_placement": judge_placement,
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
    if not can_write_events(actor) and _role(actor) != Role.chief_judge:
        raise EventServiceError("forbidden", "Only organizer+/chief_judge can aggregate panel scores", 403)

    get_event(db, event_id=event_id, actor=actor, require_mutable=True)
    has_heats = event_has_heats(db, event_id)
    if has_heats and heat_id is None:
        raise EventServiceError(
            "heat_required",
            "Для события с заездами укажите heat_id: агрегация не смешивает листы разных заездов.",
            400,
        )
    category_id = None
    if heat_id is not None:
        heat = db.get(Heat, heat_id)
        if heat is None or heat.event_id != event_id:
            raise EventServiceError("invalid_heat", "Heat not found for event", 400)
        category_id = heat.category_id

    pack_id, pack = resolve_pack_for_event(
        db,
        event_id=event_id,
        actor=actor,
        category_id=category_id,
        heat_id=heat_id,
    )
    judges_min = int(pack.get("judges_min") or 3)
    best_of = bool(pack.get("best_of_runs"))

    stmt = select(JudgeScore).where(
        JudgeScore.event_id == event_id,
        JudgeScore.participant_id == participant_id,
    )
    if heat_id is not None:
        stmt = stmt.where(JudgeScore.heat_id == heat_id)
    else:
        stmt = stmt.where(JudgeScore.heat_id.is_(None))
    if not best_of:
        stmt = stmt.where(JudgeScore.attempt_no == attempt_no)
    all_sheets = list(db.scalars(stmt).all())
    if not all_sheets:
        raise EventServiceError("no_scores", "No judge scores for this participant/attempt", 400)

    engine = all_sheets[0].engine
    # Полная коллегия обязательна для IWWF EIDV / Cable / Boat; WSWS Stage-1 — мягче.
    require_panel = bool(
        pack.get("require_full_panel")
        or pack.get("placement_overrides_score")
        or best_of
        or engine_name_requires_full_panel(engine)
    )

    def _panel_for_attempt(att: int) -> dict:
        sheets = [s for s in all_sheets if s.attempt_no == att]
        if not sheets:
            raise EventServiceError(
                "no_scores",
                f"No judge scores for attempt {att}",
                400,
            )
        try:
            return aggregate_panel(
                engine,
                [s.total for s in sheets],
                drop_extremes=(engine == "WSWS_DRIVE" and len(sheets) >= 5),
                judges_required=judges_min if require_panel else None,
            )
        except ScoringError as exc:
            raise EventServiceError(exc.code, exc.message, 400) from exc

    if best_of:
        run_attempts: list[tuple[int, float]] = []
        run_panels: dict[int, dict] = {}
        attempts = sorted({s.attempt_no for s in all_sheets})
        for att in attempts:
            panel_att = _panel_for_attempt(att)
            run_attempts.append((att, float(panel_att["panel_score"])))
            run_panels[att] = panel_att
        try:
            best = best_of_runs(run_attempts)
        except ScoringError as exc:
            raise EventServiceError(exc.code, exc.message, 400) from exc
        result_attempt = int(best["best_attempt_no"])
        panel = dict(run_panels[result_attempt])
        panel["best_of_runs"] = best
        panel_score = float(best["best_score"])
    else:
        panel = _panel_for_attempt(attempt_no)
        panel_score = float(panel["panel_score"])
        result_attempt = attempt_no

    place_out = place
    contested = False
    if bool(pack.get("placement_overrides_score")) and place_out is None and heat_id is not None:
        try:
            place_out, contested = _placement_in_heat(
                db,
                event_id=event_id,
                heat_id=heat_id,
                participant_id=participant_id,
                attempt_no=result_attempt,
                judges_min=judges_min,
            )
        except RankingError as exc:
            raise EventServiceError(exc.code, exc.message, 400) from exc

    note_parts = [
        f"panel:{engine}; pack={pack_id}; judges={panel['judge_count']}",
    ]
    if best_of:
        note_parts.append("best_of_runs")
    if contested:
        note_parts.append("place_status=contested_chief_judge")

    result_id = None
    if write_result_draft:
        result = upsert_draft_result(
            db,
            event_id=event_id,
            actor=actor,
            participant_id=participant_id,
            score=panel_score,
            place=place_out,
            heat_id=heat_id,
            attempt_no=result_attempt,
            notes="; ".join(note_parts),
            merge_by_heat=best_of,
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
        payload={
            "participant_id": participant_id,
            "rules_pack_id": pack_id,
            "place": place_out,
            **panel,
            "panel_score": panel_score,
        },
        enabled=audit_enabled,
    )
    db.commit()

    return {
        **panel,
        "panel_score": panel_score,
        "result_id": result_id,
        "place": place_out,
        "place_contested": contested,
        "rules_pack_id": pack_id,
        "detail": panel,
    }


def _placement_in_heat(
    db: Session,
    *,
    event_id: int,
    heat_id: int,
    participant_id: int,
    attempt_no: int,
    judges_min: int,
) -> tuple[int | None, bool]:
    entries = list(
        db.scalars(
            select(StartListEntry).where(
                StartListEntry.event_id == event_id,
                StartListEntry.heat_id == heat_id,
            )
        ).all()
    )
    dns_statuses = frozenset({"dns"})
    participant_ids = [e.participant_id for e in entries if e.status not in dns_statuses]
    sheets = list(
        db.scalars(
            select(JudgeScore).where(
                JudgeScore.event_id == event_id,
                JudgeScore.heat_id == heat_id,
                JudgeScore.attempt_no == attempt_no,
            )
        ).all()
    )
    scored_pids = {s.participant_id for s in sheets}
    missing = set(participant_ids) - scored_pids
    if missing:
        raise RankingError(
            "athletes_not_complete",
            f"Не все спортсмены имеют листы судей в группе: {sorted(missing)}",
        )
    completed = set(participant_ids)

    placements_by_participant: dict[int, list[int]] = {}
    placements_by_judge: dict[int, dict[int, int]] = {}
    for s in sheets:
        if s.judge_placement is None:
            continue
        placements_by_participant.setdefault(s.participant_id, []).append(int(s.judge_placement))
        placements_by_judge.setdefault(s.judge_user_id, {})[s.participant_id] = int(s.judge_placement)

    resolved = resolve_heat_placements(
        participant_ids=participant_ids,
        placements_by_participant=placements_by_participant,
        placements_by_judge=placements_by_judge,
        judges_required=judges_min,
        completed_participant_ids=completed,
    )
    row = resolved.get(participant_id)
    if row is None:
        raise RankingError("participant_not_in_heat", "Участник не в группе для расчёта места")
    return row.get("place"), bool(row.get("contested"))


def rank_heat_by_placement(
    db: Session,
    *,
    event_id: int,
    heat_id: int,
    attempt_no: int = 1,
) -> list[dict]:
    """Rank athletes in a heat: judge placement overrides score (Rule 13)."""
    sheets = list(
        db.scalars(
            select(JudgeScore).where(
                JudgeScore.event_id == event_id,
                JudgeScore.heat_id == heat_id,
                JudgeScore.attempt_no == attempt_no,
            )
        ).all()
    )
    by_part: dict[int, list[JudgeScore]] = {}
    for s in sheets:
        by_part.setdefault(s.participant_id, []).append(s)
    rows: list[dict] = []
    for pid, group in by_part.items():
        scores = [float(s.total) for s in group]
        places = [s.judge_placement for s in group if s.judge_placement is not None]
        rows.append(
            {
                "id": pid,
                "score": round(sum(scores) / len(scores), 3) if scores else 0.0,
                "placement": int(round(sum(places) / len(places))) if places else None,
            }
        )
    return rank_by_placement_then_score(rows)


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
        "rules_pack_id": getattr(row, "rules_pack_id", None),
        "rules_pack_version": getattr(row, "rules_pack_version", None),
        "judge_placement": getattr(row, "judge_placement", None),
        "criteria": criteria,
        "total": row.total,
        "notes": row.notes,
        "version": int(getattr(row, "version", 1) or 1),
        "idempotency_key": getattr(row, "idempotency_key", None),
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }
