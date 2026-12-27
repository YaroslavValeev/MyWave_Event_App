"""Governing bodies, disciplines, rules packs — Stage 1 catalog."""

from __future__ import annotations

GOVERNING_BODIES: dict[str, dict[str, str]] = {
    "FVLS": {"title": "Федерация вейкспорта и водных лыж", "default_sanction": "IWWF"},
    "IWWF": {"title": "International Waterski & Wakeboard Federation"},
    "WSWS": {"title": "World Series of Wake Surfing", "affiliation": "WWA"},
    "WWA": {"title": "World Wake Association"},
    "CWSA": {"title": "Canadian Wakeboard & Ski Association", "status": "reserved"},
}

DISCIPLINES: dict[str, dict[str, str]] = {
    "wakeboard_boat": {
        "title_ru": "Вейкборд (катер)",
        "default_rules_pack": "IWWF_BOAT_EIC_2025",
    },
    # №808 Приложение С: вейкским (короткая) / вейксерф (длинная) — не EIC вейкборда.
    "wakeskim_boat_short": {
        "title_ru": "Вейкским — короткая доска (катер)",
        "minsport_code": "0640131811Я",
        "default_bracket_pack": "RU_808_APP_C_DRAFT",
        "default_rules_pack": "MANUAL_PLACE_v1",
    },
    "wakesurf_boat_long": {
        "title_ru": "Вейксерф — длинная доска (катер)",
        "minsport_code": "0640141811Я",
        "default_bracket_pack": "RU_808_APP_C_DRAFT",
        "default_rules_pack": "IWWF_WAKESURF_2026_DRAFT",
    },
    "wakeboard_cable": {
        "title_ru": "Вейкборд — электротяга",
        "default_rules_pack": "IWWF_CABLE_TI_2025",
    },
    "wakesurf_boat": {
        "title_ru": "Вейксерф",
        "default_rules_pack": "WSWS_WAKESURF_DRIVE",
    },
    "wakeskim": {"title_ru": "Вейкским", "default_rules_pack": "MANUAL_PLACE_v1"},
}

RULES_PACKS: dict[str, dict[str, object]] = {
    "IWWF_BOAT_EIC_2025": {
        "engine": "IWWF_BOAT_EIC",
        "version": "2025",
        "judges_min": 3,
        "criteria": ["execution", "intensity", "composition"],
        "min_score": 0,
        "max_score": 100,
        "score_step": 0.1,
        "placement_overrides_score": True,
        "performance_model": "wakeboard_boat_freeride_two_passes",
        "source": "IWWF Wakeboard Boat Rules 2025/2026 §§2.11.1–2.11.7, 2.12",
        "note_ru": "Freeride: два прохождения = одна оценка программы",
    },
    # №808 отдельная шкала EIC из 10 (DRAFT до ГС).
    "RU_808_BOAT_EIC_10_DRAFT": {
        "engine": "IWWF_BOAT_EIC",
        "status": "DRAFT",
        "version": "808-draft",
        "judges_min": 3,
        "criteria": ["execution", "intensity", "composition"],
        "min_score": 1,
        "max_score": 10,
        "score_step": 0.1,
        "placement_overrides_score": True,
        "performance_model": "wakeboard_boat_freeride_two_passes",
        "source": "№808 — шкала EIC 1–10 (черновик до согласования ГС)",
        "official_calc_note_ru": (
            "Расчёт и веса критериев EIC по №808 не объявляются официальными "
            "до утверждения главным судьёй."
        ),
    },
    "IWWF_CABLE_TI_2025": {
        "engine": "IWWF_CABLE_TI",
        "version": "V12-2025",
        "judges_min": 3,
        "criteria": ["technical_performance", "impression"],
        "runs": 2,
        "best_of_runs": True,
        "min_score": 1,
        "max_score": 100,
        "score_step": 0.1,
        "scorenow_alternative": True,
        "no_ties_in_group": True,
        "source": "IWWF Cable Wakeboard World Rule Book V12 2026 §§8.5–8.9, 9.5–9.9; №808 п.14.6",
    },
    "IWWF_CABLE_TI_2026_DRAFT": {
        "engine": "IWWF_CABLE_TI",
        "status": "DRAFT",
        "version": "V12-2026-draft",
        "judges_min": 3,
        "criteria": ["technical_performance", "impression"],
        "runs": 2,
        "best_of_runs": True,
        "min_score": 1,
        "max_score": 100,
        "score_step": 0.1,
        "no_ties_in_group": True,
        "source": "IWWF Cable — черновик представления критериев (отдельный id, legacy не пересчитываем)",
        "official_calc_note_ru": (
            "DRAFT: представление критериев и вес согласует главный судья. "
            "Листы IWWF_CABLE_TI_2025 не мигрируются."
        ),
    },
    "IWWF_WAKESURF_2024": {
        "engine": "IWWF_WAKESURF_SUBJECTIVE",
        "version": "2024",
        "min_score": 0,
        "max_score": 100,
        "score_step": 0.1,
        "source": "2024 OFFICIAL WAKESURF RULES",
    },
    "IWWF_WAKESURF_2026_DRAFT": {
        "engine": "IWWF_WAKESURF_EIDV_2026",
        "status": "DRAFT",
        "version": "2026-draft",
        "judges_min": 3,
        "criteria": ["execution", "intensity", "difficulty", "variety"],
        "min_score": 1,
        "max_score": 10,
        "score_step": 0.1,
        "judge_max_total": 40,
        "placement_overrides_score": True,
        "performance_model": "wakesurf_two_passes_one_score",
        "source": "IWWF Wakesurf Rules 2026 Rule 13",
        "note_ru": "DRAFT до согласования главным судьёй; не дефолт события",
    },
    "WSWS_WAKESURF_DRIVE": {
        "engine": "WSWS_DRIVE",
        "version": "drive",
        "judges_min": 3,
        "criteria": ["difficulty", "risk", "intensity", "variety", "execution"],
        "min_score": 0,
        "max_score": 100,
        "score_step": 0.1,
        "supports_judge_sheet_photo": True,
        "source": "wsws_wakesurf_rules_ru.docx",
    },
    "MANUAL_PLACE_v1": {
        "engine": "MANUAL_PLACE",
        "version": "v1",
        "supports_photo_protocol": True,
    },
}

SCORING_MODES: dict[str, dict[str, str]] = {
    "structured": {"title_ru": "Судьи в приложении"},
    "manual": {"title_ru": "Ручной ввод протокола"},
    "photo_protocol": {"title_ru": "Фото / PDF протокола"},
    "import_scorenow": {"title_ru": "Импорт Score-now"},
    "import_excel": {"title_ru": "Импорт Excel (WSWS и др.)"},
}

P0_DISCIPLINE_CODES = frozenset(
    {
        "wakeboard_boat",
        "wakeboard_cable",
        "wakesurf_boat",
        "wakeskim_boat_short",
        "wakesurf_boat_long",
        "wakeskim",
    }
)

DEFAULT_GOVERNING_BODY = "FVLS"
DEFAULT_SANCTION_BODY = "IWWF"
DEFAULT_SCORING_MODE = "photo_protocol"


def default_rules_pack_for(discipline_code: str) -> str:
    meta = DISCIPLINES.get(discipline_code)
    if meta is None:
        raise ValueError(f"unknown discipline: {discipline_code}")
    return str(meta["default_rules_pack"])


def pack_is_draft(pack: dict[str, object] | None) -> bool:
    if not pack:
        return False
    return str(pack.get("status") or "").upper() == "DRAFT"


def catalog_payload() -> dict[str, object]:
    return {
        "governing_bodies": GOVERNING_BODIES,
        "disciplines": DISCIPLINES,
        "rules_packs": RULES_PACKS,
        "scoring_modes": SCORING_MODES,
        "p0_discipline_codes": sorted(P0_DISCIPLINE_CODES),
        "defaults": {
            "governing_body": DEFAULT_GOVERNING_BODY,
            "sanction_body": DEFAULT_SANCTION_BODY,
            "scoring_mode": DEFAULT_SCORING_MODE,
        },
    }
