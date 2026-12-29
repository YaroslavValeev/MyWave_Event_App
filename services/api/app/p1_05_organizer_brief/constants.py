"""Синтетические константы P1-05 (безопасны для публичного репозитория)."""

from __future__ import annotations

from datetime import timedelta, timezone

from app.m02_test.constants import (
    COLLIDING_LOCAL_ID,
    CREDENTIAL_A,
    CREDENTIAL_B,
    EVENT_ID,
    ISSUER_A,
    ISSUER_B,
    ORG_A2_LOCAL_ID,
    OTHER_EVENT_ID,
    TENANT_A,
    TENANT_B,
    USER_A_LOCAL_ID,
    USER_B_LOCAL_ID,
)

CONTOUR_CODE = "M02-TEST"
SYNTHETIC_MARKER = "SYNTHETIC"

# Оба региона синтетики живут по московскому времени.
EVENT_TZ = timezone(timedelta(hours=3))
EVENT_TZ_SUFFIX = "+03:00"

STATUS_ASSUMPTION = "ASSUMPTION"
DECISION_MODE_SIMULATED = "SIMULATED"
APPROVAL_STATUS_WAIT_OWNER = "WAIT_OWNER"

APPROVAL_NOT_REQUESTED = "NOT_REQUESTED"
APPROVAL_PENDING = "PENDING"
APPROVAL_APPROVED = "APPROVED"
APPROVAL_REJECTED = "REJECTED"
APPROVAL_INVALIDATED = "INVALIDATED"

# Полный обмен многодисциплинарного брифа с P1-04 не подтверждён ни кодом, ни контрактом.
MULTI_DISCIPLINE_EXCHANGE_READINESS = "UNKNOWN"

ROLE_ORGANIZER = "organizer"
ROLE_APPROVER = "approver"
ROLE_VIEWER = "viewer"

APPROVER_A_LOCAL_ID = "u-a-p105-approver"
VIEWER_A_LOCAL_ID = "u-a-p105-viewer"
CREDENTIAL_A_APPROVER = "p1-05-synth-cred-alpha-approver-fixture-only"
CREDENTIAL_A_VIEWER = "p1-05-synth-cred-alpha-viewer-fixture-only"

ORG_A = (ISSUER_A, str(COLLIDING_LOCAL_ID), TENANT_A)
ORG_A2 = (ISSUER_A, ORG_A2_LOCAL_ID, TENANT_A)
ORG_B = (ISSUER_B, str(COLLIDING_LOCAL_ID), TENANT_B)

EVENT_A2 = "m02-test-evt-alpha2"

ORG_LABELS = {
    ORG_A: "Синтетическая организация «Альфа»",
    ORG_A2: "Синтетическая организация «Альфа-Два»",
    ORG_B: "Синтетическая организация «Бета»",
}

# Событие, по роли в котором сервер проверяет организатора этой организации.
ORG_HOME_EVENT = {ORG_A: EVENT_ID, ORG_A2: EVENT_A2, ORG_B: OTHER_EVENT_ID}

# Вход в тестовый контур: ключ доступа проверяет сервер, в списке его нет.
TEST_ACCOUNTS = {
    "alpha-organizer": {
        "label": "Организатор «Альфы»",
        "issuer": ISSUER_A,
        "tenant_id": TENANT_A,
        "local_id": USER_A_LOCAL_ID,
        "credential": CREDENTIAL_A,
    },
    "beta-organizer": {
        "label": "Организатор «Беты»",
        "issuer": ISSUER_B,
        "tenant_id": TENANT_B,
        "local_id": USER_B_LOCAL_ID,
        "credential": CREDENTIAL_B,
    },
    "alpha-viewer": {
        "label": "Наблюдатель «Альфы» (без права правки)",
        "issuer": ISSUER_A,
        "tenant_id": TENANT_A,
        "local_id": VIEWER_A_LOCAL_ID,
        "credential": CREDENTIAL_A_VIEWER,
    },
    "alpha-approver": {
        "label": "Согласующий «Альфы» (симуляция)",
        "issuer": ISSUER_A,
        "tenant_id": TENANT_A,
        "local_id": APPROVER_A_LOCAL_ID,
        "credential": CREDENTIAL_A_APPROVER,
    },
}

RULES_PREFIX = "p1-05-rules-"
VENUE_SAFETY_PREFIX = "p1-05-venue-safety-"
REQUIREMENTS_TEMPLATE_B = "p1-05-tpl-requirements-b"

CHECKLIST_REFERENCE = {
    "label": "Подготовка соревнования",
    "status_label": "На паузе · отдельный контур",
    "note": (
        "Подготовка ведётся в отдельном чек-листе организатора, "
        "связанном с этим же соревнованием. Его пункты в бриф не переносятся."
    ),
    "document": "docs/PRODUCT/CHECKLIST-01_SPEC.md",
}
