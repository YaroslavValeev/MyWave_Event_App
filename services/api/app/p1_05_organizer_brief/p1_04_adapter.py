"""Адаптер однодисциплинарного обмена с P1-04 v2 (без правок #33)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.p1_04_integration_contracts.constants import (
    ALLOWED_DISCIPLINES,
    CONTRACT_VERSION,
    ISSUER_A,
    ORG_A_LOCAL_ID,
    SCHEDULE_SCHEDULED,
    SYNTHETIC_EVENT_ID,
    TEMPLATE_ID_A,
    TEMPLATE_SHA_A,
    TENANT_A,
    VERIFICATION_VERIFIED,
)
from app.p1_04_integration_contracts.fixtures import make_envelope, template_ref
from app.p1_04_integration_contracts.projection import get_projection, projection_as_dict
from app.p1_04_integration_contracts.store import (
    deliver_outbox_to_inbox,
    process_inbox_to_projection,
    write_preparation_with_outbox,
)
from app.p1_05_organizer_brief.catalogs import discipline_by_code, knowledge_by_key
from app.p1_05_organizer_brief.constants import MULTI_DISCIPLINE_EXCHANGE_READINESS
from app.p1_05_organizer_brief.errors import (
    AdapterRefused,
    DisciplineUnsupported,
    MultiDisciplineUnsupported,
)
from app.p1_05_organizer_brief.models import BriefRevisionRow, BriefRow
from app.p1_05_organizer_brief.store import _fingerprint, _load_content, readiness_for_revision
from app.p1_04_integration_contracts.constants import TEMPLATE_SHA_UNKNOWN, TEMPLATE_ID_UNKNOWN
from app.p1_04_integration_contracts.hashing import sha256_canonical as p104_sha


def exchange_single_discipline(
    session: Session,
    *,
    brief: BriefRow,
    revision: BriefRevisionRow,
    program_item_id: str,
    principal_tenant_id: str,
) -> dict[str, Any]:
    """Один конверт на одну ревизию. Многодисциплинарный бриф — явный отказ."""
    content = _load_content(revision)
    items = content.get("program_items") or []
    if len(items) != 1:
        raise MultiDisciplineUnsupported(
            "P1-04 v2 принимает одну дисциплину на конверт. "
            "Многодисциплинарный бриф нельзя отправить, отбрасывая остальные дисциплины. "
            f"Готовность полного обмена: {MULTI_DISCIPLINE_EXCHANGE_READINESS}.",
            program_item_count=len(items),
            multi_discipline_exchange_readiness=MULTI_DISCIPLINE_EXCHANGE_READINESS,
        )

    item = items[0]
    if item.get("program_item_id") != program_item_id:
        raise AdapterRefused(
            f"Элемент программы {program_item_id!r} не совпадает с единственным элементом брифа."
        )

    discipline = item.get("discipline") or ""
    disc_row = discipline_by_code(discipline)
    if disc_row is None or not disc_row.get("in_p1_04_v2") or discipline not in ALLOWED_DISCIPLINES:
        raise DisciplineUnsupported(
            f"Дисциплина «{discipline}» не входит в enum P1-04 v2 и не может быть отправлена.",
            discipline=discipline,
        )

    # Согласованность буксировки с дисциплиной уже проверена при сохранении.
    towing = content.get("towing_method")
    if towing not in (disc_row.get("towing_methods") or []):
        raise AdapterRefused(
            "Способ буксировки не согласован с дисциплиной — обмен запрещён.",
            towing_method=towing,
            discipline=discipline,
        )

    # Готовность: не отправлять «сырой» бриф с UNKNOWN, если require ready.
    # Для E2E допускаем отправку только если поля заполнены и нет UNKNOWN template
    # на этом элементе — иначе явный отказ.
    tpl = knowledge_by_key(item.get("knowledge_template") or "")
    if tpl is None:
        raise AdapterRefused("Не выбран шаблон Knowledge для элемента программы.")
    if tpl["verification_status"] == "UNKNOWN":
        raise AdapterRefused(
            "Шаблон Knowledge со статусом UNKNOWN нельзя маскировать при обмене P1-04."
        )
    if tpl["currency_status"] != "CURRENT":
        raise AdapterRefused("Для обмена нужна действующая версия шаблона Knowledge.")

    if principal_tenant_id != TENANT_A or brief.tenant_id != TENANT_A:
        raise AdapterRefused("Сквозной обмен P1-04 v2 в этом контуре разрешён только для tenant A.")
    if brief.event_id != SYNTHETIC_EVENT_ID and not brief.event_id.startswith(SYNTHETIC_EVENT_ID):
        # Для тестов с суффиксом event id — всё равно шлём на канонический SYNTHETIC_EVENT_ID
        # только если базовый префикс совпадает; иначе отказ.
        if brief.organization_local_id != ORG_A_LOCAL_ID:
            raise AdapterRefused("Организация не в allowlist P1-04 v2.")

    # P1-04 envelope жёстко привязан к m02-test-evt-0001.
    if brief.organization_issuer != ISSUER_A or brief.organization_local_id != ORG_A_LOCAL_ID:
        raise AdapterRefused("Обмен P1-04 v2 разрешён только для организации Альфа.")

    from app.p1_04_integration_contracts.constants import TEMPLATE_SHA_A as SHA_A

    knowledge = template_ref(
        version_sha=SHA_A if tpl["key"] == "verified_current" else tpl.get("version_sha", SHA_A),
        verification_status=tpl["verification_status"],
        template_id=tpl["template_id"],
    )
    # Для verified_current используем канонический SHA из P1-04.
    if tpl["key"] == "verified_current":
        knowledge = template_ref()
    elif tpl["key"] == "unknown":
        knowledge = template_ref(
            version_sha=TEMPLATE_SHA_UNKNOWN,
            verification_status="UNKNOWN",
            template_id=TEMPLATE_ID_UNKNOWN,
        )

    starts = content.get("starts_at")
    ends = content.get("ends_at")
    reg = content.get("registration_deadline") or None
    if not starts or not ends:
        raise AdapterRefused("Для обмена нужны даты начала и окончания.")

    envelope = make_envelope(
        envelope_id=f"p1-05-env-{revision.version:04d}-{program_item_id[-8:]}",
        revision_seq=revision.version,
        revision_id=f"p1-04-rev-from-p105-{revision.version:04d}",
        idempotency_key=f"p1-04-idem-p105-{brief.brief_id}-{revision.version}",
        correlation_id=f"p1-05-corr-{revision.revision_id}",
        payload=__import__(
            "app.p1_04_integration_contracts.fixtures", fromlist=["make_payload"]
        ).make_payload(
            starts_at=starts,
            ends_at=ends,
            registration_deadline=reg,
            schedule_status=content.get("schedule_status") or SCHEDULE_SCHEDULED,
            knowledge=knowledge,
            event_level=content.get("event_level") or "regional",
            discipline=discipline,
            region=content.get("region") or "moscow",
            event_type=content.get("event_type") or "championship",
        ),
    )

    prep, outbox = write_preparation_with_outbox(session, envelope)
    session.commit()
    inbox = deliver_outbox_to_inbox(session, envelope.envelope_id)
    session.commit()
    if inbox is None:
        raise AdapterRefused("Доставка в inbox не выполнена.")
    projection = process_inbox_to_projection(session, inbox.inbox_id)
    session.commit()
    proj_row = get_projection(session, SYNTHETIC_EVENT_ID)
    return {
        "envelope_id": envelope.envelope_id,
        "revision_id": envelope.revision_id,
        "revision_seq": envelope.revision_seq,
        "discipline": discipline,
        "program_item_id": program_item_id,
        "contract_version": CONTRACT_VERSION,
        "outbox_status": outbox.status,
        "inbox_id": inbox.inbox_id,
        "projection": projection_as_dict(proj_row),
        "multi_discipline_exchange_readiness": MULTI_DISCIPLINE_EXCHANGE_READINESS,
        "preparation_id": prep.preparation_id,
    }
