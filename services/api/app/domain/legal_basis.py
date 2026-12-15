"""Eligibility legal_basis_code catalog v0.1 (owner-approved 2026-11-07)."""

from __future__ import annotations

from typing import TypedDict


class LegalBasisMeta(TypedDict):
    title_ru: str
    blocks_sport_eligibility: bool


LEGAL_BASIS_CODES: dict[str, LegalBasisMeta] = {
    "REG_ENTRY_CLOSED": {
        "title_ru": "Регистрация/заявка закрыта регламентом события",
        "blocks_sport_eligibility": True,
    },
    "REG_AGE_CATEGORY": {
        "title_ru": "Не подходит возраст/категория по регламенту",
        "blocks_sport_eligibility": True,
    },
    "MED_REQUIRED_MISSING": {
        "title_ru": "Нет действующего меддопуска при требовании регламента",
        "blocks_sport_eligibility": True,
    },
    "MED_EXPIRED": {
        "title_ru": "Медсправка просрочена на дату старта",
        "blocks_sport_eligibility": True,
    },
    "GUARD_CONSENT_MISSING": {
        "title_ru": "Несовершеннолетний без согласия законного представителя",
        "blocks_sport_eligibility": True,
    },
    "GUARD_CONSENT_REVOKED": {
        "title_ru": "Согласие законного представителя отозвано",
        "blocks_sport_eligibility": True,
    },
    "ORG_REFUSED_WITH_BASIS": {
        "title_ru": "Отказ организатора с письменным основанием",
        "blocks_sport_eligibility": True,
    },
    "SANCTION_DQ": {
        "title_ru": "Дисквалификация / санкция по протоколу",
        "blocks_sport_eligibility": True,
    },
    "EVENT_CANCELLED": {
        "title_ru": "Мероприятие отменено",
        "blocks_sport_eligibility": True,
    },
    "DOC_SPORT_CONSENT_MISSING": {
        "title_ru": "Нет обязательного спортивного согласия/регламентного допуска",
        "blocks_sport_eligibility": True,
    },
    "MEDIA_AD_CONSENT_MISSING": {
        "title_ru": "Нет рекламного согласия (только ограничение медиа)",
        "blocks_sport_eligibility": False,
    },
    "MEDIA_PROGRAM_OPT_OUT": {
        "title_ru": "Нет подписки на медиапрограмму",
        "blocks_sport_eligibility": False,
    },
    "MEDIA_COMMERCIAL_IMAGE_OPT_OUT": {
        "title_ru": "Нет необязательного commercial image license",
        "blocks_sport_eligibility": False,
    },
    "PUBLISH_NAME_OPT_OUT": {
        "title_ru": "Нет согласия на публикацию ФИО — маскируем имя, допуск сохраняем",
        "blocks_sport_eligibility": False,
    },
}

LEGAL_BASIS_VERSION = "v0.1"


def legal_basis_payload() -> dict[str, object]:
    return {
        "version": LEGAL_BASIS_VERSION,
        "codes": LEGAL_BASIS_CODES,
        "total": len(LEGAL_BASIS_CODES),
    }


def blocks_eligibility(code: str) -> bool:
    meta = LEGAL_BASIS_CODES.get(code)
    if meta is None:
        raise KeyError(code)
    return bool(meta["blocks_sport_eligibility"])
