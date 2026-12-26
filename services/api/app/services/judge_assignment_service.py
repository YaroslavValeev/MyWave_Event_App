"""Assign judges to event heats and enforce Judge → Event → Heat access."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.roles import Role
from app.models.heat import Heat, StartListEntry
from app.models.judge_assignment import JudgeHeatAssignment
from app.models.participant import Participant
from app.models.user import User
from app.services.audit_service import append_audit
from app.services.event_service import EventServiceError, can_write_events, get_event


def _role(user: User) -> Role:
    return Role(user.role)


def event_has_heats(db: Session, event_id: int) -> bool:
    return db.scalar(select(Heat.id).where(Heat.event_id == event_id).limit(1)) is not None


def list_assignments(
    db: Session,
    *,
    event_id: int,
    actor: User,
) -> list[JudgeHeatAssignment]:
    get_event(db, event_id=event_id, actor=actor)
    stmt = select(JudgeHeatAssignment).where(JudgeHeatAssignment.event_id == event_id)
    if _role(actor) == Role.judge:
        stmt = stmt.where(JudgeHeatAssignment.judge_user_id == actor.id)
    elif not can_write_events(actor):
        raise EventServiceError("forbidden", "Insufficient role to list judge assignments", 403)
    return list(db.scalars(stmt.order_by(JudgeHeatAssignment.id)).all())


def assigned_heat_ids(db: Session, *, event_id: int, judge_user_id: int) -> set[int]:
    rows = db.scalars(
        select(JudgeHeatAssignment.heat_id).where(
            JudgeHeatAssignment.event_id == event_id,
            JudgeHeatAssignment.judge_user_id == judge_user_id,
            JudgeHeatAssignment.heat_id.is_not(None),
        )
    ).all()
    return {int(hid) for hid in rows if hid is not None}


def judge_has_event_assignment(db: Session, *, event_id: int, judge_user_id: int) -> bool:
    row = db.scalar(
        select(JudgeHeatAssignment.id).where(
            JudgeHeatAssignment.event_id == event_id,
            JudgeHeatAssignment.judge_user_id == judge_user_id,
        )
    )
    return row is not None


def assert_judge_event_access(db: Session, *, event_id: int, actor: User) -> None:
    if _role(actor) != Role.judge:
        return
    if not judge_has_event_assignment(db, event_id=event_id, judge_user_id=actor.id):
        raise EventServiceError(
            "judge_not_assigned",
            "Судья не назначен на это событие.",
            403,
        )


def assert_judge_heat_access(db: Session, *, event_id: int, heat_id: int | None, actor: User) -> None:
    if _role(actor) != Role.judge:
        return
    assert_judge_event_access(db, event_id=event_id, actor=actor)
    if heat_id is None:
        if event_has_heats(db, event_id):
            raise EventServiceError(
                "heat_required",
                "Для события с заездами укажите heat_id: оценка привязывается к заезду.",
                400,
            )
        assigned = db.scalar(
            select(JudgeHeatAssignment.id).where(
                JudgeHeatAssignment.event_id == event_id,
                JudgeHeatAssignment.judge_user_id == actor.id,
                JudgeHeatAssignment.heat_id.is_(None),
            )
        )
        if assigned is None:
            raise EventServiceError(
                "judge_not_assigned",
                "Судья не назначен на это событие.",
                403,
            )
        return
    if heat_id not in assigned_heat_ids(db, event_id=event_id, judge_user_id=actor.id):
        raise EventServiceError(
            "judge_not_assigned",
            "Судья не назначен на этот заезд.",
            403,
        )


def judge_can_see_participant_name(db: Session, *, actor: User, participant: Participant) -> bool:
    if _role(actor) != Role.judge:
        return False
    event_id = participant.event_id
    if not judge_has_event_assignment(db, event_id=event_id, judge_user_id=actor.id):
        return False
    if not event_has_heats(db, event_id):
        return True
    heat_ids = assigned_heat_ids(db, event_id=event_id, judge_user_id=actor.id)
    if not heat_ids:
        return False
    row = db.scalar(
        select(StartListEntry.id).where(
            StartListEntry.event_id == event_id,
            StartListEntry.participant_id == participant.id,
            StartListEntry.heat_id.in_(heat_ids),
        )
    )
    return row is not None


def assign_judge(
    db: Session,
    *,
    event_id: int,
    actor: User,
    heat_id: int | None,
    judge_user_id: int | None = None,
    judge_email: str | None = None,
    audit_enabled: bool = True,
) -> JudgeHeatAssignment:
    if not can_write_events(actor):
        raise EventServiceError("forbidden", "Only organizer+ can assign judges", 403)
    get_event(db, event_id=event_id, actor=actor, require_mutable=True)

    judge: User | None = None
    if judge_user_id is not None:
        judge = db.get(User, judge_user_id)
    elif judge_email:
        judge = db.scalar(
            select(User).where(func.lower(User.email) == judge_email.strip().lower())
        )
    if judge is None:
        raise EventServiceError("judge_not_found", "Judge user not found", 404)
    if _role(judge) != Role.judge:
        raise EventServiceError("invalid_judge", "Assigned user must have role judge", 400)

    has_heats = event_has_heats(db, event_id)
    if has_heats:
        if heat_id is None:
            raise EventServiceError("heat_required", "heat_id is required when event has heats", 400)
        heat = db.get(Heat, heat_id)
        if heat is None or heat.event_id != event_id:
            raise EventServiceError("invalid_heat", "Heat not found for event", 400)
    elif heat_id is not None:
        raise EventServiceError("invalid_heat", "Event has no heats", 400)

    existing_stmt = select(JudgeHeatAssignment).where(
        JudgeHeatAssignment.event_id == event_id,
        JudgeHeatAssignment.judge_user_id == judge.id,
    )
    if heat_id is None:
        existing_stmt = existing_stmt.where(JudgeHeatAssignment.heat_id.is_(None))
    else:
        existing_stmt = existing_stmt.where(JudgeHeatAssignment.heat_id == heat_id)
    existing = db.scalar(existing_stmt)
    if existing is not None:
        return existing

    row = JudgeHeatAssignment(
        event_id=event_id,
        heat_id=heat_id,
        judge_user_id=judge.id,
        assigned_by_user_id=actor.id,
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise EventServiceError("already_assigned", "Judge already assigned", 409) from exc

    append_audit(
        db,
        action="judge.assign",
        actor_user_id=actor.id,
        actor_email=actor.email,
        entity_type="judge_heat_assignment",
        entity_id=str(row.id),
        payload={
            "event_id": event_id,
            "heat_id": heat_id,
            "judge_user_id": judge.id,
        },
        enabled=audit_enabled,
    )
    db.commit()
    db.refresh(row)
    return row


def assignment_out(row: JudgeHeatAssignment) -> dict:
    return {
        "id": row.id,
        "event_id": row.event_id,
        "heat_id": row.heat_id,
        "judge_user_id": row.judge_user_id,
        "assigned_by_user_id": row.assigned_by_user_id,
        "created_at": row.created_at,
    }
