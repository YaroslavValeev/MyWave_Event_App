"""FVLS Contract / eligibility / outbound API (phases B–E)."""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import AppSettings, CurrentUser, DbSession, OptionalUser
from app.api.errors import raise_api_error
from app.models.fvls_contract import EligibilityDecision
from app.models.participant import Participant
from app.schemas.fvls_integration import (
    BindingStatusUpdate,
    CancelCaseOut,
    CancelRequest,
    ContractBindingOut,
    ContractPackResponse,
    DelegationCreate,
    DelegationOut,
    EligibilityDecisionOut,
    GuardianLinkCreate,
    GuardianLinkOut,
    MediaPermitCreate,
    MediaPermitOut,
    OutboundPushResponse,
    OutboxOut,
)
from app.services.eligibility_service import evaluate_participant
from app.services.event_service import EventServiceError, get_event
from app.services.fvls_integration_service import (
    activate_guardian_link,
    cancel_event_with_cascade,
    create_delegation,
    create_guardian_link,
    ensure_contract_pack,
    issue_media_permit,
    list_contract_pack,
    push_confirmed_outbound,
    set_binding_status,
)

router = APIRouter(prefix="/events", tags=["fvls-integration"])


@router.post("/{event_id}/contract-pack", response_model=ContractPackResponse)
def post_contract_pack(
    event_id: int, db: DbSession, user: CurrentUser, settings: AppSettings
) -> ContractPackResponse:
    try:
        rows = ensure_contract_pack(
            db, event_id=event_id, actor=user, audit_enabled=settings.enable_audit_log
        )
    except EventServiceError as exc:
        raise_api_error(exc.status_code, exc.code, exc.message)
    return ContractPackResponse(
        items=[ContractBindingOut.model_validate(r) for r in rows], total=len(rows)
    )


@router.get("/{event_id}/contract-pack", response_model=ContractPackResponse)
def get_contract_pack(
    event_id: int, db: DbSession, user: OptionalUser
) -> ContractPackResponse:
    try:
        get_event(db, event_id=event_id, actor=user)
    except EventServiceError as exc:
        raise_api_error(exc.status_code, exc.code, exc.message)
    rows = list_contract_pack(db, event_id=event_id)
    return ContractPackResponse(
        items=[ContractBindingOut.model_validate(r) for r in rows], total=len(rows)
    )


@router.patch(
    "/{event_id}/contract-pack/{purpose}",
    response_model=ContractBindingOut,
)
def patch_binding(
    event_id: int,
    purpose: str,
    body: BindingStatusUpdate,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
) -> ContractBindingOut:
    try:
        row = set_binding_status(
            db,
            event_id=event_id,
            purpose=purpose,
            status=body.status,
            actor=user,
            audit_enabled=settings.enable_audit_log,
        )
    except EventServiceError as exc:
        raise_api_error(exc.status_code, exc.code, exc.message)
    return ContractBindingOut.model_validate(row)


@router.post("/{event_id}/guardian-links", response_model=GuardianLinkOut, status_code=201)
def post_guardian_link(
    event_id: int,
    body: GuardianLinkCreate,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
) -> GuardianLinkOut:
    try:
        row = create_guardian_link(
            db,
            event_id=event_id,
            minor_user_id=body.minor_user_id,
            guardian_user_id=body.guardian_user_id,
            relation=body.relation,
            actor=user,
            audit_enabled=settings.enable_audit_log,
        )
    except EventServiceError as exc:
        raise_api_error(exc.status_code, exc.code, exc.message)
    return GuardianLinkOut.model_validate(row)


@router.post(
    "/{event_id}/guardian-links/{link_id}/activate",
    response_model=GuardianLinkOut,
)
def post_activate_guardian(
    event_id: int,
    link_id: int,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
) -> GuardianLinkOut:
    try:
        get_event(db, event_id=event_id, actor=user)
        row = activate_guardian_link(
            db, link_id=link_id, actor=user, audit_enabled=settings.enable_audit_log
        )
    except EventServiceError as exc:
        raise_api_error(exc.status_code, exc.code, exc.message)
    if row.event_id != event_id:
        raise_api_error(404, "not_found", "Guardian link не найден")
    return GuardianLinkOut.model_validate(row)


@router.post(
    "/{event_id}/participants/{participant_id}/eligibility",
    response_model=EligibilityDecisionOut,
)
def post_eligibility(
    event_id: int,
    participant_id: int,
    db: DbSession,
    user: CurrentUser,
) -> EligibilityDecisionOut:
    try:
        event = get_event(db, event_id=event_id, actor=user)
    except EventServiceError as exc:
        raise_api_error(exc.status_code, exc.code, exc.message)
    participant = db.get(Participant, participant_id)
    if participant is None or participant.event_id != event_id:
        raise_api_error(404, "not_found", "Участник не найден")
    decision = evaluate_participant(db, event=event, participant=participant, persist=True)
    db.commit()
    db.refresh(decision)
    return EligibilityDecisionOut.model_validate(decision)


@router.get(
    "/{event_id}/participants/{participant_id}/eligibility",
    response_model=EligibilityDecisionOut,
)
def get_latest_eligibility(
    event_id: int,
    participant_id: int,
    db: DbSession,
    user: OptionalUser,
) -> EligibilityDecisionOut:
    try:
        get_event(db, event_id=event_id, actor=user)
    except EventServiceError as exc:
        raise_api_error(exc.status_code, exc.code, exc.message)
    row = db.scalar(
        select(EligibilityDecision)
        .where(
            EligibilityDecision.event_id == event_id,
            EligibilityDecision.participant_id == participant_id,
            EligibilityDecision.superseded_at.is_(None),
        )
        .order_by(EligibilityDecision.id.desc())
    )
    if row is None:
        raise_api_error(404, "not_found", "Решение о допуске ещё не вычислялось")
    return EligibilityDecisionOut.model_validate(row)


@router.post("/{event_id}/delegations", response_model=DelegationOut, status_code=201)
def post_delegation(
    event_id: int,
    body: DelegationCreate,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
) -> DelegationOut:
    try:
        row = create_delegation(
            db,
            event_id=event_id,
            org_name=body.org_name,
            participant_ids=body.participant_ids,
            actor=user,
            audit_enabled=settings.enable_audit_log,
        )
    except EventServiceError as exc:
        raise_api_error(exc.status_code, exc.code, exc.message)
    return DelegationOut.model_validate(row)


@router.post("/{event_id}/media-permits", response_model=MediaPermitOut, status_code=201)
def post_media_permit(
    event_id: int,
    body: MediaPermitCreate,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
) -> MediaPermitOut:
    try:
        row = issue_media_permit(
            db,
            event_id=event_id,
            holder_name=body.holder_name,
            role=body.role,
            scope=body.scope,
            contract_ref=body.contract_ref,
            actor=user,
            audit_enabled=settings.enable_audit_log,
        )
    except EventServiceError as exc:
        raise_api_error(exc.status_code, exc.code, exc.message)
    return MediaPermitOut.model_validate(row)


@router.post("/{event_id}/outbound/push", response_model=OutboundPushResponse)
def post_outbound_push(
    event_id: int,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
) -> OutboundPushResponse:
    try:
        rows = push_confirmed_outbound(
            db,
            event_id=event_id,
            actor=user,
            enable_media=settings.enable_fvls_media,
            enable_profile=settings.enable_fvls_profile,
            enable_finance=settings.enable_fvls_finance,
            audit_enabled=settings.enable_audit_log,
        )
    except EventServiceError as exc:
        raise_api_error(exc.status_code, exc.code, exc.message)
    return OutboundPushResponse(
        items=[OutboxOut.model_validate(r) for r in rows], total=len(rows)
    )


@router.post("/{event_id}/cancel-cascade", response_model=CancelCaseOut)
def post_cancel_cascade(
    event_id: int,
    body: CancelRequest,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
) -> CancelCaseOut:
    try:
        case = cancel_event_with_cascade(
            db,
            event_id=event_id,
            reason=body.reason,
            actor=user,
            audit_enabled=settings.enable_audit_log,
        )
    except EventServiceError as exc:
        raise_api_error(exc.status_code, exc.code, exc.message)
    return CancelCaseOut.model_validate(case)
