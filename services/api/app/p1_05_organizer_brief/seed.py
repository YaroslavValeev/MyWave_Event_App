"""Сиды контура P1-05: M02 + Knowledge + каталоги + роли."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.m02_test.constants import (
    COLLIDING_LOCAL_ID,
    ISSUER_A,
    ORG_A2_LOCAL_ID,
    TENANT_A,
)
from app.m02_test.models import EventRoleRow, MembershipRow, SyntheticAccountRow
from app.m02_test.seed import user_ref
from app.p1_03a_approval_gate.live_auth import seed_m02_gate_contour
from app.p1_04_integration_contracts.fixtures import prepare_session
from app.p1_04_integration_contracts.knowledge import add_source, add_template_version
from app.p1_04_integration_contracts.schemas import TypedRef
from app.p1_05_organizer_brief.catalogs import DISCIPLINES
from app.p1_05_organizer_brief.constants import (
    APPROVER_A_LOCAL_ID,
    CREDENTIAL_A_APPROVER,
    CREDENTIAL_A_VIEWER,
    EVENT_A2,
    ORG_A,
    ORG_A2,
    ORG_B,
    ORG_HOME_EVENT,
    REQUIREMENTS_TEMPLATE_B,
    VIEWER_A_LOCAL_ID,
)
from app.p1_05_organizer_brief.models import DisciplineRow
from app.p1_04_integration_contracts.constants import (
    CURRENCY_CURRENT,
    ISSUER_B,
    SYNTHETIC_MARKER,
    TENANT_B,
    VERIFICATION_VERIFIED,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def seed_disciplines(session: Session) -> None:
    for row in DISCIPLINES:
        if session.get(DisciplineRow, row["code"]) is not None:
            continue
        session.add(
            DisciplineRow(
                code=row["code"],
                label=row["label_ru"],
                towing_methods_json=json.dumps(row["towing_methods"], ensure_ascii=False),
                conduct_methods_json=json.dumps(row["conduct_methods"], ensure_ascii=False),
                in_p1_04_v2=bool(row["in_p1_04_v2"]),
                sort_order=int(row["sort_order"]),
            )
        )
    session.flush()


def seed_extra_actors(session: Session, *, now: datetime | None = None) -> None:
    moment = now or _utcnow()
    past = moment - timedelta(days=30)
    future = moment + timedelta(days=365)
    extras = (
        (VIEWER_A_LOCAL_ID, CREDENTIAL_A_VIEWER, "viewer"),
        (APPROVER_A_LOCAL_ID, CREDENTIAL_A_APPROVER, "organizer"),
    )
    for local_id, credential, role in extras:
        actor = user_ref(ISSUER_A, TENANT_A, local_id)
        account = (
            session.query(SyntheticAccountRow)
            .filter(
                SyntheticAccountRow.actor_issuer == actor.issuer,
                SyntheticAccountRow.actor_local_id == actor.normalized_local_id(),
                SyntheticAccountRow.actor_tenant_id == actor.tenant_id,
            )
            .one_or_none()
        )
        if account is None:
            session.add(
                SyntheticAccountRow(
                    actor_issuer=actor.issuer,
                    actor_entity_type=actor.entity_type,
                    actor_local_id=actor.normalized_local_id(),
                    actor_tenant_id=actor.tenant_id,
                    credential=credential,
                )
            )
        membership = (
            session.query(MembershipRow)
            .filter(
                MembershipRow.actor_local_id == actor.normalized_local_id(),
                MembershipRow.actor_tenant_id == actor.tenant_id,
                MembershipRow.organization_local_id == str(COLLIDING_LOCAL_ID),
                MembershipRow.status == "active",
            )
            .first()
        )
        if membership is None:
            session.add(
                MembershipRow(
                    actor_issuer=actor.issuer,
                    actor_entity_type=actor.entity_type,
                    actor_local_id=actor.normalized_local_id(),
                    actor_tenant_id=actor.tenant_id,
                    organization_issuer=ISSUER_A,
                    organization_local_id=str(COLLIDING_LOCAL_ID),
                    organization_tenant_id=TENANT_A,
                    tenant_id=TENANT_A,
                    status="active",
                    valid_from=past,
                    valid_to=future,
                )
            )
        er = (
            session.query(EventRoleRow)
            .filter(
                EventRoleRow.actor_local_id == actor.normalized_local_id(),
                EventRoleRow.event_id == ORG_HOME_EVENT[ORG_A],
                EventRoleRow.role == role,
            )
            .first()
        )
        if er is None:
            session.add(
                EventRoleRow(
                    actor_issuer=actor.issuer,
                    actor_entity_type=actor.entity_type,
                    actor_local_id=actor.normalized_local_id(),
                    actor_tenant_id=actor.tenant_id,
                    event_id=ORG_HOME_EVENT[ORG_A],
                    role=role,
                    tenant_id=TENANT_A,
                    valid_from=past,
                    valid_to=future,
                )
            )
    # Org A2 home event role for Alpha-Two organizer (already has EVENT_ID role in M02 seed;
    # add EVENT_A2 so switching org still has manage_event on a home event).
    from app.m02_test.constants import USER_A2_LOCAL_ID

    actor_a2 = user_ref(ISSUER_A, TENANT_A, USER_A2_LOCAL_ID)
    if (
        session.query(EventRoleRow)
        .filter(
            EventRoleRow.actor_local_id == actor_a2.normalized_local_id(),
            EventRoleRow.event_id == EVENT_A2,
        )
        .first()
        is None
    ):
        session.add(
            EventRoleRow(
                actor_issuer=actor_a2.issuer,
                actor_entity_type=actor_a2.entity_type,
                actor_local_id=actor_a2.normalized_local_id(),
                actor_tenant_id=actor_a2.tenant_id,
                event_id=EVENT_A2,
                role="organizer",
                tenant_id=TENANT_A,
                valid_from=past,
                valid_to=future,
            )
        )
    session.flush()


def seed_tenant_b_knowledge(session: Session) -> None:
    """Отдельный шаблон tenant B, чтобы Бете можно было заполнять бриф."""
    if session.get(
        __import__(
            "app.p1_04_integration_contracts.models", fromlist=["KnowledgeSourceRow"]
        ).KnowledgeSourceRow,
        "p1-05-know-src-b",
    ) is not None:
        return
    from app.p1_04_integration_contracts.models import KnowledgeSourceRow

    if session.get(KnowledgeSourceRow, "p1-05-know-src-b") is not None:
        return
    source_ref = TypedRef(
        issuer=ISSUER_B,
        entity_type="knowledge_source_id",
        local_id="p1-05-src-requirements-b",
        tenant_id=TENANT_B,
    )
    add_source(
        session,
        source_ref,
        row_id="p1-05-know-src-b",
        verification_status=VERIFICATION_VERIFIED,
    )
    add_template_version(
        session,
        TypedRef(
            issuer=ISSUER_B,
            entity_type="template_id",
            local_id=REQUIREMENTS_TEMPLATE_B,
            tenant_id=TENANT_B,
        ),
        {"title": "synthetic-requirements-b", "items": ["schedule", "venue"]},
        row_id="p1-05-know-row-b",
        source_row_id="p1-05-know-src-b",
        verification_status=VERIFICATION_VERIFIED,
        currency_status=CURRENCY_CURRENT,
    )




def seed_alpha_cross_org_membership(session: Session, *, now: datetime | None = None) -> None:
    """В демо один организатор «Альфы» может перейти в «Альфа-Два» при подтверждённом членстве."""
    from app.m02_test.constants import USER_A_LOCAL_ID

    moment = now or _utcnow()
    past = moment - timedelta(days=30)
    future = moment + timedelta(days=365)
    actor = user_ref(ISSUER_A, TENANT_A, USER_A_LOCAL_ID)
    exists = (
        session.query(MembershipRow)
        .filter(
            MembershipRow.actor_local_id == actor.normalized_local_id(),
            MembershipRow.organization_local_id == ORG_A2_LOCAL_ID,
            MembershipRow.status == "active",
        )
        .first()
    )
    if exists is None:
        session.add(
            MembershipRow(
                actor_issuer=actor.issuer,
                actor_entity_type=actor.entity_type,
                actor_local_id=actor.normalized_local_id(),
                actor_tenant_id=actor.tenant_id,
                organization_issuer=ISSUER_A,
                organization_local_id=ORG_A2_LOCAL_ID,
                organization_tenant_id=TENANT_A,
                tenant_id=TENANT_A,
                status="active",
                valid_from=past,
                valid_to=future,
            )
        )
    er = (
        session.query(EventRoleRow)
        .filter(
            EventRoleRow.actor_local_id == actor.normalized_local_id(),
            EventRoleRow.event_id == EVENT_A2,
            EventRoleRow.role == "organizer",
        )
        .first()
    )
    if er is None:
        session.add(
            EventRoleRow(
                actor_issuer=actor.issuer,
                actor_entity_type=actor.entity_type,
                actor_local_id=actor.normalized_local_id(),
                actor_tenant_id=actor.tenant_id,
                event_id=EVENT_A2,
                role="organizer",
                tenant_id=TENANT_A,
                valid_from=past,
                valid_to=future,
            )
        )
    session.flush()


def seed_p1_05_contour(session: Session) -> None:
    seed_m02_gate_contour(session)
    prepare_session(session)
    seed_disciplines(session)
    seed_extra_actors(session)
    seed_alpha_cross_org_membership(session)
    seed_tenant_b_knowledge(session)
    session.flush()


def fixture_content(*, multi: bool = True) -> dict:
    """Демо-фикстура: катер + boat-дисциплины + boat-установка (исправление Dot #3)."""
    program = [
        {
            "program_item_id": "m02-test-prog-0001",
            "discipline": "wakeboard_boat",
            "categories": [
                {"code": "kids_u14", "label_ru": "Дети до 14 лет", "source": "catalog"},
                {"code": "juniors_14_18", "label_ru": "Юниоры 14–18 лет", "source": "catalog"},
                {"code": "open", "label_ru": "Открытая группа", "source": "catalog"},
            ],
            "gender_divisions": [
                {"code": "mixed", "label_ru": "Смешанный зачёт", "source": "catalog"}
            ],
            "rules_id": "p1-05-rules-boat-1",
            "knowledge_template": "verified_current",
        }
    ]
    if multi:
        program.extend(
            [
                {
                    "program_item_id": "m02-test-prog-0002",
                    "discipline": "wakesurf_boat",
                    "categories": [
                        {
                            "code": "juniors_14_18",
                            "label_ru": "Юниоры 14–18 лет",
                            "source": "catalog",
                        },
                        {"code": "open", "label_ru": "Открытая группа", "source": "catalog"},
                    ],
                    "gender_divisions": [],
                    "rules_id": "p1-05-rules-boat-1",
                    "knowledge_template": "verified_current",
                },
                {
                    "program_item_id": "m02-test-prog-0003",
                    "discipline": "wakeskim",
                    "categories": [
                        {"code": "open", "label_ru": "Открытая группа", "source": "catalog"}
                    ],
                    "gender_divisions": [],
                    "rules_id": "p1-05-rules-boat-1",
                    "knowledge_template": "verified_current",
                },
            ]
        )
    return {
        "event_title": "Тестовый чемпионат Москвы по катерным дисциплинам",
        "event_type": "championship",
        "competition_format": "individual",
        "conduct_method": "open_water",
        "towing_method": "boat",
        "event_level": "regional",
        "municipal_level_confirmed": False,
        "russian_profile_national_status": False,
        "official_status": "not_confirmed",
        "region": "moscow",
        "org_contact_email": "org-test@example.invalid",
        "org_contact_phone": "+7 000 000-00-00",
        "program_items": program,
        "program_note": "Два соревновательных дня: квалификация и финалы по каждой дисциплине.",
        "starts_at": "2027-06-26T09:00:00+03:00",
        "ends_at": "2027-06-27T20:00:00+03:00",
        "registration_deadline": "2027-06-01T00:00:00+03:00",
        "schedule_status": "SCHEDULED",
        "venue_source": "spotmap",
        "spot_id": "m02-test-spot-0001",
        "installation_id": "m02-test-inst-boat-0001",
        "venue_manual_name": "",
        "venue_manual_address": "",
        "venue_safety_confirmed": True,
        "eligibility_docs": [
            {"code": "entry_form", "label_ru": "Заявка участника", "source": "catalog"},
            {"code": "medical", "label_ru": "Медицинский допуск", "source": "catalog"},
            {
                "code": "guardian",
                "label_ru": "Согласие представителя для несовершеннолетних",
                "source": "catalog",
            },
        ],
        "minors_allowed": True,
        "guardian_consent_note": (
            "Участникам младше 18 лет нужно письменное согласие родителя "
            "или законного представителя."
        ),
        "safety_measures": [
            {
                "code": "lifeguard",
                "label_ru": "Спасатель на воде всё время проведения",
                "source": "catalog",
            },
            {
                "code": "medic",
                "label_ru": "Дежурство медицинского работника",
                "source": "catalog",
            },
            {
                "code": "lifejacket",
                "label_ru": "Защитный жилет обязателен",
                "source": "catalog",
            },
        ],
        "responsible_person": "Тестовый ответственный организатор (синтетическая роль)",
        "judging_panel": "chief_and_three",
        "judges_count": None,
        "judging_roles": [
            {"code": "chief", "label_ru": "Главный судья", "source": "catalog"},
            {"code": "judge", "label_ru": "Судья", "source": "catalog"},
        ],
        "athlete_fee": "paid",
        "athlete_fee_amount": 1500,
        "spectator_entry": "free",
        "spectator_ticket_price": None,
        "spectator_zones": "Зрительская зона на берегу и трибуна у финишной вышки",
        "how_to_get": (
            "От тестовой станции метро — автобус до остановки «Тестовая пристань», "
            "далее 5 минут пешком."
        ),
        "resources_note": "Катера, раздевалки, пункт проката защитного снаряжения.",
    }
