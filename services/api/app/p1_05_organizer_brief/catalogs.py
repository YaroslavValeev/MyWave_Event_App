"""Каталоги P1-05: дисциплины, правила, подсказки чекбоксов, площадки."""

from __future__ import annotations

from typing import Any

# Дисциплины: boat-коды согласованы с P1-04 v2; cable — расширяемый каталог вне v2.
DISCIPLINES: list[dict[str, Any]] = [
    {
        "code": "wakeboard_boat",
        "label_ru": "вейкборд (катер)",
        "towing_methods": ["boat"],
        "conduct_methods": ["open_water"],
        "in_p1_04_v2": True,
        "sort_order": 10,
    },
    {
        "code": "wakesurf_boat",
        "label_ru": "вейксерф (катер)",
        "towing_methods": ["boat"],
        "conduct_methods": ["open_water"],
        "in_p1_04_v2": True,
        "sort_order": 20,
    },
    {
        "code": "wakeskim",
        "label_ru": "вейкским",
        "towing_methods": ["boat"],
        "conduct_methods": ["open_water"],
        "in_p1_04_v2": True,
        "sort_order": 30,
    },
    {
        "code": "wakeboard_cable",
        "label_ru": "вейкборд (электротяга)",
        "towing_methods": ["cable"],
        "conduct_methods": ["open_water", "pool"],
        "in_p1_04_v2": False,
        "sort_order": 40,
    },
]

EVENT_TYPES = {
    "championship": "Чемпионат",
    "cup": "Кубок",
    "training": "Тренировка",
}
COMPETITION_FORMATS = {
    "individual": "Личный зачёт",
    "team": "Командный зачёт",
    "individual_team": "Лично-командный зачёт",
    "not_applicable": "Без соревновательного зачёта",
}
CONDUCT_METHODS = {"open_water": "Открытая вода", "pool": "Бассейн"}
TOWING_METHODS = {"cable": "Электротяга", "boat": "Катер"}
EVENT_LEVELS = {
    "local": "Местный",
    "regional": "Региональный",
    "national": "Национальный",
}
REGIONS = {"moscow": "Москва", "kazan": "Казань"}
OFFICIAL_STATUS = {
    "confirmed": "Официальный статус подтверждён",
    "not_confirmed": "Официальный статус не подтверждён",
    "none": "Без официального статуса",
}
JUDGING_PANELS = {
    "chief_and_three": "Главный судья и три судьи",
    "custom": "Другой состав (указать число судей)",
}
ATHLETE_FEES = {"free": "Бесплатно", "paid": "Платно"}
SPECTATOR_ENTRY = {
    "free": "Свободный вход",
    "paid": "Платный вход",
    "none": "Без зрителей",
}
SCHEDULE_STATUS = {
    "SCHEDULED": "Запланировано",
    "RESCHEDULED": "Перенесено",
    "CANCELLED": "Отменено",
    "REVOKED": "Отозвано",
}
VERIFICATION_LABELS = {
    "VERIFIED": "Источник проверен",
    "UNKNOWN": "Источник не проверен",
    "DEPRECATED": "Шаблон устарел",
}
CURRENCY_LABELS = {
    "CURRENT": "действующая версия",
    "SUPERSEDED": "заменена новой версией",
    "REVOKED": "версия отозвана",
}

# Подсказки чекбоксов (каталог). Пользовательский вариант → source=assumption.
CATEGORY_SUGGESTIONS = [
    {"code": "kids_u14", "label_ru": "Дети до 14 лет"},
    {"code": "juniors_14_18", "label_ru": "Юниоры 14–18 лет"},
    {"code": "open", "label_ru": "Открытая группа"},
    {"code": "women", "label_ru": "Женщины"},
    {"code": "men", "label_ru": "Мужчины"},
]
GENDER_DIVISION_SUGGESTIONS = [
    {"code": "mixed", "label_ru": "Смешанный зачёт"},
    {"code": "men", "label_ru": "Мужской зачёт"},
    {"code": "women", "label_ru": "Женский зачёт"},
]
ELIGIBILITY_SUGGESTIONS = [
    {"code": "entry_form", "label_ru": "Заявка участника"},
    {"code": "medical", "label_ru": "Медицинский допуск"},
    {"code": "guardian", "label_ru": "Согласие представителя для несовершеннолетних"},
]
SAFETY_SUGGESTIONS = [
    {"code": "lifeguard", "label_ru": "Спасатель на воде всё время проведения"},
    {"code": "medic", "label_ru": "Дежурство медицинского работника"},
    {"code": "lifejacket", "label_ru": "Защитный жилет обязателен"},
]
JUDGING_ROLE_SUGGESTIONS = [
    {"code": "chief", "label_ru": "Главный судья"},
    {"code": "judge", "label_ru": "Судья"},
    {"code": "secretary", "label_ru": "Секретарь"},
]

# Версии правил — только из каталога, с метаданными источника.
RULES_CATALOG = [
    {
        "rules_id": "p1-05-rules-boat-1",
        "label_ru": "Тестовая версия правил 1 (катер)",
        "applies_to_disciplines": ["wakeboard_boat", "wakesurf_boat", "wakeskim"],
        "source_label_ru": "Тестовый каталог правил",
        "verification_status": "VERIFIED",
        "currency_status": "CURRENT",
        "confirms_sport_rules": True,
    },
    {
        "rules_id": "p1-05-rules-cable-1",
        "label_ru": "Тестовая версия правил 1 (электротяга)",
        "applies_to_disciplines": ["wakeboard_cable"],
        "source_label_ru": "Тестовый каталог правил",
        "verification_status": "VERIFIED",
        "currency_status": "CURRENT",
        "confirms_sport_rules": True,
    },
    {
        "rules_id": "p1-05-rules-generic",
        "label_ru": "Общий шаблон (не подтверждает спортивные правила)",
        "applies_to_disciplines": ["*"],
        "source_label_ru": "Общий Knowledge schedule/venue",
        "verification_status": "VERIFIED",
        "currency_status": "CURRENT",
        "confirms_sport_rules": False,
    },
]

KNOWLEDGE_OPTIONS = [
    {
        "key": "verified_current",
        "template_id": "p1-04-tpl-requirements-a",
        "label_ru": "Требования к соревнованию (тестовый шаблон)",
        "verification_status": "VERIFIED",
        "currency_status": "CURRENT",
        "confirms_sport_rules": False,
        "note_ru": "Шаблон schedule/venue не подтверждает конкретные спортивные правила.",
    },
    {
        "key": "unknown",
        "template_id": "p1-04-tpl-unknown-a",
        "label_ru": "Шаблон с непроверенным источником",
        "verification_status": "UNKNOWN",
        "currency_status": "CURRENT",
        "confirms_sport_rules": False,
        "note_ru": "Источник не проверен.",
    },
    {
        "key": "superseded",
        "template_id": "p1-04-tpl-requirements-a",
        "label_ru": "Требования к соревнованию (прежняя версия)",
        "verification_status": "VERIFIED",
        "currency_status": "SUPERSEDED",
        "confirms_sport_rules": False,
        "note_ru": "Версия заменена новой.",
    },
]

# SpotMap: катерные и кабельные установки раздельно.
SPOTMAP_SPOTS: list[dict[str, Any]] = [
    {
        "spot_id": "m02-test-spot-0001",
        "label_ru": "Тестовая площадка «Северная»",
        "city_ru": "Москва",
        "conduct_methods": ["open_water"],
        "installations": [
            {
                "installation_id": "m02-test-inst-boat-0001",
                "label_ru": "Акватория для катера (северная)",
                "towing_method": "boat",
            },
            {
                "installation_id": "m02-test-inst-0002",
                "label_ru": "Кабельная установка № 2 (две дорожки)",
                "towing_method": "cable",
            },
            {
                "installation_id": "m02-test-inst-0001",
                "label_ru": "Кабельная установка № 1 (кольцевая)",
                "towing_method": "cable",
            },
        ],
    },
    {
        "spot_id": "m02-test-spot-0002",
        "label_ru": "Тестовая площадка «Озёрная»",
        "city_ru": "Москва",
        "conduct_methods": ["open_water"],
        "installations": [
            {
                "installation_id": "m02-test-inst-boat-0002",
                "label_ru": "Акватория для катера (озёрная)",
                "towing_method": "boat",
            },
            {
                "installation_id": "m02-test-inst-0003",
                "label_ru": "Кабельная установка № 1",
                "towing_method": "cable",
            },
        ],
    },
    {
        "spot_id": "m02-test-spot-0003",
        "label_ru": "Тестовый бассейн «Южный»",
        "city_ru": "Москва",
        "conduct_methods": ["pool"],
        "installations": [
            {
                "installation_id": "m02-test-inst-0004",
                "label_ru": "Дорожка бассейна с электротягой",
                "towing_method": "cable",
            },
        ],
    },
]

# Синтетические контакты, которые можно сохранить в тестовом контуре.
ALLOWED_SYNTHETIC_EMAIL_SUFFIXES = (".invalid", "@example.com", "@example.org")
ALLOWED_SYNTHETIC_PHONE_PREFIX = "+7 000 "


def discipline_by_code(code: str) -> dict[str, Any] | None:
    for row in DISCIPLINES:
        if row["code"] == code:
            return row
    return None


def rules_by_id(rules_id: str) -> dict[str, Any] | None:
    for row in RULES_CATALOG:
        if row["rules_id"] == rules_id:
            return row
    return None


def knowledge_by_key(key: str) -> dict[str, Any] | None:
    for row in KNOWLEDGE_OPTIONS:
        if row["key"] == key:
            return row
    return None


def spot_by_id(spot_id: str) -> dict[str, Any] | None:
    for row in SPOTMAP_SPOTS:
        if row["spot_id"] == spot_id:
            return row
    return None


def installation_by_id(installation_id: str) -> dict[str, Any] | None:
    for spot in SPOTMAP_SPOTS:
        for inst in spot["installations"]:
            if inst["installation_id"] == installation_id:
                return {**inst, "spot_id": spot["spot_id"]}
    return None


def public_catalogs() -> dict[str, Any]:
    return {
        "disciplines": DISCIPLINES,
        "disciplines_extensible": True,
        "event_types": EVENT_TYPES,
        "competition_formats": COMPETITION_FORMATS,
        "conduct_methods": CONDUCT_METHODS,
        "towing_methods": TOWING_METHODS,
        "event_levels": EVENT_LEVELS,
        "regions": REGIONS,
        "official_status": OFFICIAL_STATUS,
        "judging_panels": JUDGING_PANELS,
        "athlete_fees": ATHLETE_FEES,
        "spectator_entry": SPECTATOR_ENTRY,
        "schedule_status": SCHEDULE_STATUS,
        "verification_labels": VERIFICATION_LABELS,
        "currency_labels": CURRENCY_LABELS,
        "category_suggestions": CATEGORY_SUGGESTIONS,
        "gender_division_suggestions": GENDER_DIVISION_SUGGESTIONS,
        "eligibility_suggestions": ELIGIBILITY_SUGGESTIONS,
        "safety_suggestions": SAFETY_SUGGESTIONS,
        "judging_role_suggestions": JUDGING_ROLE_SUGGESTIONS,
        "rules_catalog": RULES_CATALOG,
        "knowledge_options": KNOWLEDGE_OPTIONS,
        "spotmap_spots": SPOTMAP_SPOTS,
        "multi_discipline_exchange_readiness": "UNKNOWN",
    }
