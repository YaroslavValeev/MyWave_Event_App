"""FVLS Contract phases B–E: pack, guardian, delegation, outbox, cancel."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.contract_pack import EVENT_CONTRACT_PACK
from app.models.event import Event, EventStatus
from app.models.fvls_contract import (
    CancelCase,
    ContractBinding,
    Delegation,
    DelegationMember,
    GuardianLink,
    IntegrationOutbox,
    MediaPermit,
)
from app.models.participant import Participant
from app.models.user import User
from app.services.audit_service import append_audit
from app.services.eligibility_service import evaluate_participant
from app.services.event_service import EventServiceError, assert_event_mutable, can_write_events, get_event


def ensure_contract_pack(
    db: Session,
    *,
    event_id: int,
    actor: User,
    audit_enabled: bool = True,
) -> list[ContractBinding]:
    if not can_write_events(actor):
        raise EventServiceError("forbidden", "Недостаточно прав для contract pack", 403)
    event = get_event(db, event_id=event_id, actor=actor)
    assert_event_mutable(event)

    rows: list[ContractBinding] = []
    for item in EVENT_CONTRACT_PACK:
        existing = db.scalar(
            select(ContractBinding).where(
                ContractBinding.event_id == event_id,
                ContractBinding.purpose == item.purpose,
            )
        )
        if existing is None:
            existing = ContractBinding(
                event_id=event_id,
                purpose=item.purpose,
                contract_ref=f"stub:{item.purpose}:{event_id}",
                status=item.default_status,
                version="v1",
                required_for_eligibility=item.required_for_eligibility,
            )
            db.add(existing)
            db.flush()
        rows.append(existing)

    append_audit(
        db,
        action="event.contract_pack_ensured",
        actor_user_id=actor.id,
        actor_email=actor.email,
        entity_type="event",
        entity_id=str(event_id),
        payload={"count": len(rows)},
        enabled=audit_enabled,
    )
    db.commit()
    for r in rows:
        db.refresh(r)
    return rows


def list_contract_pack(db: Session, *, event_id: int) -> list[ContractBinding]:
    return list(
        db.scalars(
            select(ContractBinding)
            .where(ContractBinding.event_id == event_id)
            .order_by(ContractBinding.id)
        ).all()
    )


def set_binding_status(
    db: Session,
    *,
    event_id: int,
    purpose: str,
    status: str,
    actor: User,
    audit_enabled: bool = True,
) -> ContractBinding:
    if status not in {"draft", "signed", "void"}:
        raise EventServiceError("invalid_status", "status: draft|signed|void", 400)
    if not can_write_events(actor):
        raise EventServiceError("forbidden", "Недостаточно прав", 403)
    event = get_event(db, event_id=event_id, actor=actor)
    assert_event_mutable(event)
    row = db.scalar(
        select(ContractBinding).where(
            ContractBinding.event_id == event_id,
            ContractBinding.purpose == purpose,
        )
    )
    if row is None:
        raise EventServiceError("not_found", "Contract binding не найден", 404)
    row.status = status
    db.add(row)
    append_audit(
        db,
        action="event.contract_binding_status",
        actor_user_id=actor.id,
        actor_email=actor.email,
        entity_type="contract_binding",
        entity_id=str(row.id),
        payload={"purpose": purpose, "status": status},
        enabled=audit_enabled,
    )
    db.commit()
    db.refresh(row)
    return row


def create_guardian_link(
    db: Session,
    *,
    event_id: int,
    minor_user_id: int,
    guardian_user_id: int,
    relation: str,
    actor: User,
    audit_enabled: bool = True,
) -> GuardianLink:
    if not can_write_events(actor) and actor.id not in {minor_user_id, guardian_user_id}:
        raise EventServiceError("forbidden", "Недостаточно прав для guardian link", 403)
    get_event(db, event_id=event_id, actor=actor)
    if minor_user_id == guardian_user_id:
        raise EventServiceError("invalid_guardian", "Представитель не может быть самим минором", 400)

    row = db.scalar(
        select(GuardianLink).where(
            GuardianLink.event_id == event_id,
            GuardianLink.minor_user_id == minor_user_id,
            GuardianLink.guardian_user_id == guardian_user_id,
        )
    )
    if row is None:
        row = GuardianLink(
            event_id=event_id,
            minor_user_id=minor_user_id,
            guardian_user_id=guardian_user_id,
            relation=relation or "parent",
            status="pending",
        )
        db.add(row)
    else:
        row.relation = relation or row.relation
        if row.status == "revoked":
            row.status = "pending"
        db.add(row)
    db.flush()
    append_audit(
        db,
        action="event.guardian_link_created",
        actor_user_id=actor.id,
        actor_email=actor.email,
        entity_type="guardian_link",
        entity_id=str(row.id),
        payload={"minor_user_id": minor_user_id, "guardian_user_id": guardian_user_id},
        enabled=audit_enabled,
    )
    db.commit()
    db.refresh(row)
    return row


def activate_guardian_link(
    db: Session,
    *,
    link_id: int,
    actor: User,
    audit_enabled: bool = True,
) -> GuardianLink:
    row = db.get(GuardianLink, link_id)
    if row is None:
        raise EventServiceError("not_found", "Guardian link не найден", 404)
    if actor.id != row.guardian_user_id and not can_write_events(actor):
        raise EventServiceError("forbidden", "Только представитель или staff", 403)
    row.status = "active"
    db.add(row)
    append_audit(
        db,
        action="event.guardian_link_activated",
        actor_user_id=actor.id,
        actor_email=actor.email,
        entity_type="guardian_link",
        entity_id=str(row.id),
        payload={},
        enabled=audit_enabled,
    )
    db.commit()
    db.refresh(row)
    return row


def create_delegation(
    db: Session,
    *,
    event_id: int,
    org_name: str,
    participant_ids: list[int],
    actor: User,
    audit_enabled: bool = True,
) -> Delegation:
    if not can_write_events(actor):
        raise EventServiceError("forbidden", "Недостаточно прав для делегации", 403)
    event = get_event(db, event_id=event_id, actor=actor)
    assert_event_mutable(event)
    delegation = Delegation(
        event_id=event_id,
        org_name=org_name.strip(),
        status="submitted",
        created_by_user_id=actor.id,
    )
    db.add(delegation)
    db.flush()
    for pid in participant_ids:
        p = db.get(Participant, pid)
        if p is None or p.event_id != event_id:
            raise EventServiceError("invalid_participant", f"Участник {pid} не в событии", 400)
        db.add(
            DelegationMember(
                delegation_id=delegation.id,
                participant_id=pid,
                role_in_delegation="athlete",
            )
        )
    append_audit(
        db,
        action="event.delegation_created",
        actor_user_id=actor.id,
        actor_email=actor.email,
        entity_type="delegation",
        entity_id=str(delegation.id),
        payload={"org_name": org_name, "members": participant_ids},
        enabled=audit_enabled,
    )
    db.commit()
    db.refresh(delegation)
    return delegation


def issue_media_permit(
    db: Session,
    *,
    event_id: int,
    holder_name: str,
    role: str,
    scope: str,
    contract_ref: str | None,
    actor: User,
    audit_enabled: bool = True,
) -> MediaPermit:
    if not can_write_events(actor):
        raise EventServiceError("forbidden", "Недостаточно прав для media permit", 403)
    get_event(db, event_id=event_id, actor=actor)
    if role not in {"photo", "camera", "broadcast"}:
        raise EventServiceError("invalid_role", "role: photo|camera|broadcast", 400)
    permit = MediaPermit(
        event_id=event_id,
        holder_name=holder_name.strip(),
        role=role,
        scope=scope or "venue",
        contract_ref=contract_ref,
        status="issued",
    )
    db.add(permit)
    db.flush()
    append_audit(
        db,
        action="event.media_permit_issued",
        actor_user_id=actor.id,
        actor_email=actor.email,
        entity_type="media_permit",
        entity_id=str(permit.id),
        payload={"role": role, "holder_name": holder_name},
        enabled=audit_enabled,
    )
    db.commit()
    db.refresh(permit)
    return permit


def enqueue_outbox(
    db: Session,
    *,
    system: str,
    event_id: int | None,
    kind: str,
    payload: dict,
    settings_flag_enabled: bool,
) -> IntegrationOutbox:
    key = f"{system}:{kind}:{event_id}:{uuid.uuid4().hex[:12]}"
    status = "queued" if settings_flag_enabled else "stub"
    row = IntegrationOutbox(
        system=system,
        event_id=event_id,
        kind=kind,
        payload_json=json.dumps(payload, ensure_ascii=False),
        status=status,
        idempotency_key=key,
    )
    db.add(row)
    db.flush()
    return row


def push_confirmed_outbound(
    db: Session,
    *,
    event_id: int,
    actor: User,
    enable_media: bool,
    enable_profile: bool,
    enable_finance: bool,
    audit_enabled: bool = True,
) -> list[IntegrationOutbox]:
    if not can_write_events(actor):
        raise EventServiceError("forbidden", "Недостаточно прав для outbound", 403)
    get_event(db, event_id=event_id, actor=actor)
    rows: list[IntegrationOutbox] = []
    rows.append(
        enqueue_outbox(
            db,
            system="fvls_media",
            event_id=event_id,
            kind="media.rights_package",
            payload={"event_id": event_id, "source": "champ"},
            settings_flag_enabled=enable_media,
        )
    )
    rows.append(
        enqueue_outbox(
            db,
            system="fvls_athlete_profile",
            event_id=event_id,
            kind="profile.results_push",
            payload={"event_id": event_id, "only": "published"},
            settings_flag_enabled=enable_profile,
        )
    )
    rows.append(
        enqueue_outbox(
            db,
            system="fvls_finance",
            event_id=event_id,
            kind="finance.expense_confirmed",
            payload={"event_id": event_id, "only": "confirmed"},
            settings_flag_enabled=enable_finance,
        )
    )
    append_audit(
        db,
        action="event.outbound_enqueued",
        actor_user_id=actor.id,
        actor_email=actor.email,
        entity_type="event",
        entity_id=str(event_id),
        payload={"count": len(rows)},
        enabled=audit_enabled,
    )
    db.commit()
    for r in rows:
        db.refresh(r)
    return rows


def cancel_event_with_cascade(
    db: Session,
    *,
    event_id: int,
    reason: str,
    actor: User,
    audit_enabled: bool = True,
) -> CancelCase:
    if not can_write_events(actor):
        raise EventServiceError("forbidden", "Недостаточно прав для отмены", 403)
    event = get_event(db, event_id=event_id, actor=actor)
    if event.status == EventStatus.cancelled.value:
        existing = db.scalar(select(CancelCase).where(CancelCase.event_id == event_id))
        if existing:
            return existing

    event.status = EventStatus.cancelled.value
    db.add(event)

    for binding in db.scalars(
        select(ContractBinding).where(ContractBinding.event_id == event_id)
    ).all():
        if binding.status != "void":
            binding.status = "void"
            db.add(binding)

    for permit in db.scalars(select(MediaPermit).where(MediaPermit.event_id == event_id)).all():
        permit.status = "revoked"
        db.add(permit)

    for link in db.scalars(select(GuardianLink).where(GuardianLink.event_id == event_id)).all():
        if link.status == "pending":
            link.status = "revoked"
            db.add(link)

    case = db.scalar(select(CancelCase).where(CancelCase.event_id == event_id))
    if case is None:
        case = CancelCase(
            event_id=event_id,
            reason=reason.strip() or "Отмена мероприятия",
            cascade_status="closed",
            created_by_user_id=actor.id,
            closed_at=datetime.now(timezone.utc),
        )
        db.add(case)
    else:
        case.reason = reason.strip() or case.reason
        case.cascade_status = "closed"
        case.closed_at = datetime.now(timezone.utc)
        db.add(case)

    enqueue_outbox(
        db,
        system="fvls_contracts",
        event_id=event_id,
        kind="contracts.cancel_cascade",
        payload={"event_id": event_id, "reason": reason},
        settings_flag_enabled=False,
    )

    # Refresh eligibility for roster after cancel.
    for participant in db.scalars(
        select(Participant).where(Participant.event_id == event_id)
    ).all():
        evaluate_participant(db, event=event, participant=participant, persist=True)

    append_audit(
        db,
        action="event.cancel_cascade",
        actor_user_id=actor.id,
        actor_email=actor.email,
        entity_type="event",
        entity_id=str(event_id),
        payload={"reason": reason},
        enabled=audit_enabled,
    )
    db.commit()
    db.refresh(case)
    return case
