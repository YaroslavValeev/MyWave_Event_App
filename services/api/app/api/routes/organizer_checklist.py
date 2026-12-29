"""Organizer checklist catalog, site import and event previews."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import AppSettings, CurrentUser, DbSession, OptionalUser
from app.api.errors import raise_api_error
from app.schemas.organizer_checklist import (
    ChecklistImportConsumeOut,
    ChecklistImportCreate,
    ChecklistImportCreatedOut,
    ChecklistImportPreviewOut,
    EventPreviewOut,
    OrganizerCatalogOut,
    OrganizerChecklistCustomCreate,
    OrganizerChecklistItemOut,
    OrganizerChecklistItemUpdate,
    OrganizerChecklistOut,
)
from app.services.event_service import EventServiceError
from app.services.organizer_catalog import load_organizer_catalog
from app.services.organizer_checklist_service import (
    add_custom_item,
    build_event_preview,
    consume_import,
    create_import_session,
    ensure_organizer_checklist,
    list_organizer_items_synced,
    preview_import,
    update_organizer_item,
)

router = APIRouter(tags=["organizer-checklist"])


@router.get("/checklist-templates/organizer", response_model=OrganizerCatalogOut)
def get_organizer_catalog() -> OrganizerCatalogOut:
    catalog = load_organizer_catalog()
    return OrganizerCatalogOut.model_validate(catalog)


@router.post("/checklist-imports", response_model=ChecklistImportCreatedOut, status_code=201)
def create_checklist_import(body: ChecklistImportCreate, db: DbSession) -> ChecklistImportCreatedOut:
    try:
        session, reused = create_import_session(db, body)
    except EventServiceError as exc:
        raise_api_error(exc.status_code, exc.code, exc.message)
    return ChecklistImportCreatedOut(
        import_id=session.import_id,
        preview_path=f"/checklist-import?import_id={session.import_id}",
        expires_at=session.expires_at,
        reused=reused,
    )


@router.get("/checklist-imports/{import_id}", response_model=ChecklistImportPreviewOut)
def get_checklist_import(import_id: str, db: DbSession) -> ChecklistImportPreviewOut:
    try:
        payload = preview_import(db, import_id)
    except EventServiceError as exc:
        raise_api_error(exc.status_code, exc.code, exc.message)
    return ChecklistImportPreviewOut.model_validate(payload)


@router.post("/checklist-imports/{import_id}/consume", response_model=ChecklistImportConsumeOut)
def consume_checklist_import(
    import_id: str,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
) -> ChecklistImportConsumeOut:
    try:
        event, reused = consume_import(
            db,
            import_id=import_id,
            actor=user,
            audit_enabled=settings.enable_audit_log,
        )
    except EventServiceError as exc:
        raise_api_error(exc.status_code, exc.code, exc.message)
    return ChecklistImportConsumeOut(
        import_id=import_id,
        event_id=event.id,
        slug=event.slug,
        title=event.title,
        status=event.status,
        reused=reused,
    )


@router.get("/events/{event_id}/organizer-checklist", response_model=OrganizerChecklistOut)
def get_organizer_checklist(event_id: int, db: DbSession, user: CurrentUser) -> OrganizerChecklistOut:
    try:
        instance = ensure_organizer_checklist(db, event_id=event_id, actor=user)
        items = list_organizer_items_synced(db, event_id)
    except EventServiceError as exc:
        raise_api_error(exc.status_code, exc.code, exc.message)
    out = [OrganizerChecklistItemOut.model_validate(item) for item in items]
    return OrganizerChecklistOut(
        event_id=event_id,
        template_id=instance.template_id,
        template_version=instance.template_version,
        import_id=instance.import_id,
        items=out,
        total=len(out),
        confirmed_count=sum(1 for item in out if item.status == "confirmed"),
        wished_count=sum(1 for item in out if item.imported_wish),
    )


@router.patch(
    "/events/{event_id}/organizer-checklist/{item_pk}",
    response_model=OrganizerChecklistItemOut,
)
def patch_organizer_checklist_item(
    event_id: int,
    item_pk: int,
    body: OrganizerChecklistItemUpdate,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
) -> OrganizerChecklistItemOut:
    try:
        item = update_organizer_item(
            db,
            event_id=event_id,
            item_pk=item_pk,
            data=body,
            actor=user,
            audit_enabled=settings.enable_audit_log,
        )
    except EventServiceError as exc:
        raise_api_error(exc.status_code, exc.code, exc.message)
    return OrganizerChecklistItemOut.model_validate(item)


@router.post(
    "/events/{event_id}/organizer-checklist/custom",
    response_model=OrganizerChecklistItemOut,
    status_code=201,
)
def create_custom_organizer_item(
    event_id: int,
    body: OrganizerChecklistCustomCreate,
    db: DbSession,
    user: CurrentUser,
    settings: AppSettings,
) -> OrganizerChecklistItemOut:
    try:
        item = add_custom_item(
            db,
            event_id=event_id,
            data=body,
            actor=user,
            audit_enabled=settings.enable_audit_log,
        )
    except EventServiceError as exc:
        raise_api_error(exc.status_code, exc.code, exc.message)
    return OrganizerChecklistItemOut.model_validate(item)


@router.get("/events/{event_id}/previews/{kind}", response_model=EventPreviewOut)
def get_event_preview(
    event_id: int,
    kind: str,
    db: DbSession,
    user: OptionalUser,
) -> EventPreviewOut:
    try:
        payload = build_event_preview(db, event_id=event_id, kind=kind, actor=user)
    except EventServiceError as exc:
        raise_api_error(exc.status_code, exc.code, exc.message)
    return EventPreviewOut.model_validate(payload)
