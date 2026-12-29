"""Серверное хранилище неизменяемых версий брифа и снимков положения."""

from __future__ import annotations

import secrets
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.m02_test.authz import AuthzDenied, find_active_membership, find_event_role
from app.m02_test.principal import SyntheticPrincipal
from app.p1_05_organizer_brief.compatibility import assert_content_compatible
from app.p1_05_organizer_brief.constants import (
    APPROVAL_APPROVED,
    APPROVAL_INVALIDATED,
    APPROVAL_NOT_REQUESTED,
    APPROVAL_PENDING,
    APPROVAL_STATUS_WAIT_OWNER,
    DECISION_MODE_SIMULATED,
    MULTI_DISCIPLINE_EXCHANGE_READINESS,
    ORG_HOME_EVENT,
    ORG_LABELS,
    ROLE_ORGANIZER,
)
from app.p1_05_organizer_brief.errors import (
    AccessForbidden,
    ApprovalStateError,
    BriefNotFound,
    ContentRejected,
    NotReadyForApproval,
    VersionConflict,
    VersionRequired,
)
from app.p1_05_organizer_brief.hashing import canonical_json, sha256_canonical
from app.p1_05_organizer_brief.models import (
    ApprovalRequestRow,
    BriefRevisionRow,
    BriefRow,
    PreviewAckRow,
    RegulationSnapshotRow,
)
from app.p1_05_organizer_brief.schemas import BriefContent
from app.p1_05_organizer_brief.synthetic import assert_synthetic_contacts
from app.p1_05_organizer_brief.validation import compute_readiness
from app.p1_05_organizer_brief.views import build_all_views, build_official_view


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _org_key(principal: SyntheticPrincipal) -> tuple[str, str, str]:
    return (
        principal.organization_issuer,
        principal.organization_local_id,
        principal.tenant_id,
    )


def organizer_label(principal: SyntheticPrincipal) -> str:
    return ORG_LABELS.get(_org_key(principal), "Организация")


def require_organizer(session: Session, principal: SyntheticPrincipal) -> None:
    try:
        find_active_membership(
            session,
            principal.actor,
            organization_tenant_id=principal.tenant_id,
            organization_issuer=principal.organization_issuer,
            organization_local_id=principal.organization_local_id,
        )
    except AuthzDenied as exc:
        raise AccessForbidden(exc.message) from exc
    home = ORG_HOME_EVENT.get(_org_key(principal))
    if home is None:
        raise AccessForbidden("Организация не входит в тестовый контур.")
    try:
        find_event_role(
            session,
            principal.actor,
            event_id=home,
            tenant_id=principal.tenant_id,
            action="manage_event",
        )
    except AuthzDenied as exc:
        raise AccessForbidden(exc.message) from exc


def _new_id(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(8)}"


def _assign_program_ids(content: dict[str, Any]) -> dict[str, Any]:
    items = []
    for idx, item in enumerate(content.get("program_items") or [], start=1):
        row = dict(item)
        if not row.get("program_item_id"):
            row["program_item_id"] = f"m02-test-prog-{idx:04d}-{secrets.token_hex(2)}"
        items.append(row)
    return {**content, "program_items": items}


def _normalize_content(raw: dict[str, Any] | BriefContent | None) -> dict[str, Any]:
    if raw is None:
        data = BriefContent().to_store_dict()
    elif isinstance(raw, BriefContent):
        data = raw.to_store_dict()
    else:
        data = BriefContent.model_validate(raw).to_store_dict()
    assert_synthetic_contacts(data.get("org_contact_email"), data.get("org_contact_phone"))
    assert_content_compatible(data)
    return _assign_program_ids(data)


def _latest_revision(session: Session, brief_id: str) -> BriefRevisionRow | None:
    return session.scalar(
        select(BriefRevisionRow)
        .where(BriefRevisionRow.brief_id == brief_id)
        .order_by(BriefRevisionRow.version.desc())
        .limit(1)
    )


def _get_brief_for_org(
    session: Session, brief_id: str, principal: SyntheticPrincipal
) -> BriefRow:
    row = session.get(BriefRow, brief_id)
    if row is None:
        raise BriefNotFound()
    if (
        row.tenant_id != principal.tenant_id
        or row.organization_issuer != principal.organization_issuer
        or row.organization_local_id != principal.organization_local_id
    ):
        raise BriefNotFound()
    return row


def _load_content(revision: BriefRevisionRow) -> dict[str, Any]:
    import json

    return json.loads(revision.content_json)


def _approval_status(session: Session, brief_id: str, revision: BriefRevisionRow, fingerprint: str) -> str:
    req = session.scalar(
        select(ApprovalRequestRow)
        .where(ApprovalRequestRow.brief_id == brief_id)
        .order_by(ApprovalRequestRow.created_at.desc())
        .limit(1)
    )
    if req is None:
        return APPROVAL_NOT_REQUESTED
    if req.revision_id != revision.revision_id or req.readiness_fingerprint != fingerprint:
        return APPROVAL_INVALIDATED
    return APPROVAL_PENDING


def _preview_acked(session: Session, revision_id: str, fingerprint: str) -> bool:
    row = session.scalar(
        select(PreviewAckRow).where(
            PreviewAckRow.revision_id == revision_id,
            PreviewAckRow.readiness_fingerprint == fingerprint,
        )
    )
    return row is not None


def _fingerprint(content: dict[str, Any], knowledge_marker: str = "") -> str:
    return sha256_canonical({"content": content, "knowledge": knowledge_marker})


def readiness_for_revision(
    session: Session,
    brief: BriefRow,
    revision: BriefRevisionRow,
    principal: SyntheticPrincipal,
) -> dict[str, Any]:
    content = _load_content(revision)
    fp = _fingerprint(content)
    preview = _preview_acked(session, revision.revision_id, fp)
    approval = _approval_status(session, brief.brief_id, revision, fp)
    ready = compute_readiness(content, preview_acked=preview, approval_status=approval)
    ready["fingerprint"] = fp
    ready["multi_discipline_exchange"]["readiness"] = MULTI_DISCIPLINE_EXCHANGE_READINESS
    return ready


def brief_payload(
    session: Session,
    brief: BriefRow,
    revision: BriefRevisionRow,
    principal: SyntheticPrincipal,
) -> dict[str, Any]:
    content = _load_content(revision)
    ready = readiness_for_revision(session, brief, revision, principal)
    views = build_all_views(
        content,
        organizer_label_ru=organizer_label(principal),
        version=revision.version,
    )
    return {
        "brief_id": brief.brief_id,
        "event_id": brief.event_id,
        "tenant_id": brief.tenant_id,
        "organization": {
            "issuer": brief.organization_issuer,
            "local_id": brief.organization_local_id,
            "tenant_id": brief.tenant_id,
            "label_ru": organizer_label(principal),
        },
        "revision_id": revision.revision_id,
        "version": revision.version,
        "etag": f'W/"p1-05-{brief.brief_id}-v{revision.version}"',
        "content": content,
        "content_sha256": revision.content_sha256,
        "readiness": ready,
        "previews": views,
        "created_at": revision.created_at.isoformat(),
    }


def create_brief(
    session: Session,
    principal: SyntheticPrincipal,
    *,
    content: dict[str, Any] | BriefContent | None = None,
    event_id: str | None = None,
) -> dict[str, Any]:
    require_organizer(session, principal)
    data = _normalize_content(content)
    home = ORG_HOME_EVENT[_org_key(principal)]
    brief_id = _new_id("p1-05-brief")
    event = event_id or home
    # Уникальность события в организации: если уже есть бриф — создаём с суффиксом.
    existing = session.scalar(
        select(BriefRow).where(
            BriefRow.tenant_id == principal.tenant_id,
            BriefRow.event_id == event,
            BriefRow.organization_issuer == principal.organization_issuer,
            BriefRow.organization_local_id == principal.organization_local_id,
        )
    )
    if existing is not None:
        event = f"{event}-{secrets.token_hex(3)}"
    now = _utcnow()
    brief = BriefRow(
        brief_id=brief_id,
        event_id=event,
        tenant_id=principal.tenant_id,
        organization_issuer=principal.organization_issuer,
        organization_local_id=principal.organization_local_id,
        created_at=now,
    )
    session.add(brief)
    session.flush()
    revision = _append_revision(
        session,
        brief,
        content=data,
        version=1,
        actor_local_id=principal.actor.normalized_local_id(),
        now=now,
    )
    session.flush()
    return brief_payload(session, brief, revision, principal)


def _append_revision(
    session: Session,
    brief: BriefRow,
    *,
    content: dict[str, Any],
    version: int,
    actor_local_id: str,
    now: datetime,
) -> BriefRevisionRow:
    revision_id = f"p1-05-brief-rev-{version:04d}-{secrets.token_hex(3)}"
    content_json = canonical_json(content)
    content_sha = sha256_canonical(content)
    revision = BriefRevisionRow(
        revision_id=revision_id,
        brief_id=brief.brief_id,
        version=version,
        content_json=content_json,
        content_sha256=content_sha,
        created_by=actor_local_id,
        created_at=now,
    )
    session.add(revision)
    session.flush()
    official = build_official_view(
        content,
        organizer_label_ru=ORG_LABELS.get(
            (brief.organization_issuer, brief.organization_local_id, brief.tenant_id),
            "Организация",
        ),
        version=version,
    ).model_dump(mode="json")
    snap = RegulationSnapshotRow(
        revision_id=revision_id,
        is_draft=True,
        document_json=canonical_json(official),
        document_sha256=sha256_canonical(official),
        created_at=now,
    )
    session.add(snap)
    session.flush()
    return revision


def save_brief(
    session: Session,
    principal: SyntheticPrincipal,
    brief_id: str,
    *,
    expected_version: int | None,
    content: dict[str, Any] | BriefContent,
    if_match: str | None = None,
) -> dict[str, Any]:
    require_organizer(session, principal)
    if expected_version is None and not if_match:
        raise VersionRequired()
    brief = _get_brief_for_org(session, brief_id, principal)
    latest = _latest_revision(session, brief.brief_id)
    if latest is None:
        raise BriefNotFound()
    current_version = latest.version
    if if_match:
        expected_from_etag = None
        if "v" in if_match:
            try:
                expected_from_etag = int(if_match.rstrip('"').rsplit("v", 1)[-1])
            except ValueError:
                expected_from_etag = None
        if expected_from_etag is not None and expected_from_etag != current_version:
            raise VersionConflict(current_version=current_version)
    if expected_version is not None and expected_version != current_version:
        raise VersionConflict(
            "Черновик уже изменён в другом окне. Загрузите последнюю версию и повторите правки.",
            current_version=current_version,
        )
    data = _normalize_content(content)
    # Сохранить идентификаторы program_item_id из предыдущей версии, если совпала дисциплина.
    prev = _load_content(latest)
    prev_ids = {
        (p.get("discipline"), i): p.get("program_item_id")
        for i, p in enumerate(prev.get("program_items") or [])
    }
    merged_items = []
    for i, item in enumerate(data.get("program_items") or []):
        row = dict(item)
        key = (row.get("discipline"), i)
        if key in prev_ids and prev_ids[key]:
            row["program_item_id"] = prev_ids[key]
        merged_items.append(row)
    data["program_items"] = merged_items

    new_sha = sha256_canonical(data)
    if new_sha == latest.content_sha256:
        return brief_payload(session, brief, latest, principal)

    revision = _append_revision(
        session,
        brief,
        content=data,
        version=current_version + 1,
        actor_local_id=principal.actor.normalized_local_id(),
        now=_utcnow(),
    )
    session.flush()
    payload = brief_payload(session, brief, revision, principal)
    payload["changed"] = True
    payload["previous_version"] = current_version
    return payload


def get_brief(
    session: Session, principal: SyntheticPrincipal, brief_id: str
) -> dict[str, Any]:
    require_organizer(session, principal)
    brief = _get_brief_for_org(session, brief_id, principal)
    latest = _latest_revision(session, brief.brief_id)
    if latest is None:
        raise BriefNotFound()
    return brief_payload(session, brief, latest, principal)


def list_briefs(session: Session, principal: SyntheticPrincipal) -> list[dict[str, Any]]:
    require_organizer(session, principal)
    rows = session.scalars(
        select(BriefRow).where(
            BriefRow.tenant_id == principal.tenant_id,
            BriefRow.organization_issuer == principal.organization_issuer,
            BriefRow.organization_local_id == principal.organization_local_id,
        )
    ).all()
    out = []
    for brief in rows:
        latest = _latest_revision(session, brief.brief_id)
        if latest is None:
            continue
        content = _load_content(latest)
        out.append(
            {
                "brief_id": brief.brief_id,
                "event_id": brief.event_id,
                "version": latest.version,
                "revision_id": latest.revision_id,
                "event_title": content.get("event_title") or "",
                "etag": f'W/"p1-05-{brief.brief_id}-v{latest.version}"',
            }
        )
    return out


def get_revision(
    session: Session, principal: SyntheticPrincipal, brief_id: str, revision_id: str
) -> dict[str, Any]:
    require_organizer(session, principal)
    brief = _get_brief_for_org(session, brief_id, principal)
    revision = session.get(BriefRevisionRow, revision_id)
    if revision is None or revision.brief_id != brief.brief_id:
        raise BriefNotFound()
    return brief_payload(session, brief, revision, principal)


def ack_previews(
    session: Session,
    principal: SyntheticPrincipal,
    brief_id: str,
    *,
    revision_id: str,
    readiness_fingerprint: str,
) -> dict[str, Any]:
    require_organizer(session, principal)
    brief = _get_brief_for_org(session, brief_id, principal)
    revision = session.get(BriefRevisionRow, revision_id)
    if revision is None or revision.brief_id != brief.brief_id:
        raise BriefNotFound()
    content = _load_content(revision)
    fp = _fingerprint(content)
    if readiness_fingerprint != fp:
        raise ContentRejected(
            "Отметка просмотра устарела: данные брифа изменились. Обновите предпросмотры.",
            code_detail="fingerprint_mismatch",
        )
    existing = session.scalar(
        select(PreviewAckRow).where(
            PreviewAckRow.revision_id == revision_id,
            PreviewAckRow.readiness_fingerprint == fp,
        )
    )
    if existing is None:
        session.add(
            PreviewAckRow(
                ack_id=_new_id("p1-05-ack"),
                revision_id=revision_id,
                readiness_fingerprint=fp,
                actor_local_id=principal.actor.normalized_local_id(),
                created_at=_utcnow(),
            )
        )
        session.flush()
    return brief_payload(session, brief, revision, principal)


def request_approval(
    session: Session,
    principal: SyntheticPrincipal,
    brief_id: str,
    *,
    revision_id: str,
    readiness_fingerprint: str,
) -> dict[str, Any]:
    require_organizer(session, principal)
    brief = _get_brief_for_org(session, brief_id, principal)
    revision = session.get(BriefRevisionRow, revision_id)
    if revision is None or revision.brief_id != brief.brief_id:
        raise BriefNotFound()
    payload = brief_payload(session, brief, revision, principal)
    ready = payload["readiness"]
    if readiness_fingerprint != ready["fingerprint"]:
        raise ContentRejected("Отпечаток готовности устарел. Обновите страницу.")
    if not ready.get("can_request_approval"):
        raise NotReadyForApproval(
            "Запросить согласование пока нельзя.",
            readiness=ready,
        )
    existing = session.scalar(
        select(ApprovalRequestRow).where(
            ApprovalRequestRow.revision_id == revision_id,
            ApprovalRequestRow.readiness_fingerprint == ready["fingerprint"],
        )
    )
    if existing is not None:
        raise ApprovalStateError("Запрос на согласование уже подготовлен для этой версии.")
    session.add(
        ApprovalRequestRow(
            approval_id=_new_id("p1-05-appr"),
            brief_id=brief.brief_id,
            revision_id=revision_id,
            readiness_fingerprint=ready["fingerprint"],
            decision_mode=DECISION_MODE_SIMULATED,
            status=APPROVAL_STATUS_WAIT_OWNER,
            requested_by=principal.actor.normalized_local_id(),
            created_at=_utcnow(),
        )
    )
    session.flush()
    return brief_payload(session, brief, revision, principal)


def load_revision_content(revision: BriefRevisionRow) -> dict[str, Any]:
    return _load_content(revision)


def content_fingerprint(content: dict[str, Any]) -> str:
    return _fingerprint(content)
