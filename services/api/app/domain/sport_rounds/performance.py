"""Модели выступления / попытки / прохождения по дисциплинам (CHAMP-03).

Разведение понятий (не путать в коде и UI):
- sport round (SportRound) — спортивный круг (квалификация / LCQ / ¼ / ½ / финал);
- Heat — стартовая группа внутри круга (не сам круг);
- Run.attempt_no — универсальный слот выступления/попытки/программы в БД;
  смысл задаёт performance model, а не имя колонки;
- course pass — прохождение трассы; отдельной таблицы нет, только в модели
  (например 2 прохождения → 1 оцениваемая программа вейксерфа).

Bracket-пакет (размеры групп) ≠ scoring/performance pack. Нельзя брать модель
выступления из pack размеров групп, если в нём несколько дисциплин.
"""

from __future__ import annotations

from typing import Any

PERFORMANCE_MODELS: dict[str, dict[str, Any]] = {
    "wakesurf_two_passes_one_score": {
        "unit": "scored_program",
        "course_passes_per_unit": 2,
        "scored_units_per_round": 1,
        "score_aggregation": "combined_single_sheet",
        "ui_label_ru": "Программа (2 прохождения)",
        "attempt_no_meaning": "номер оцениваемой программы в круге",
        "sources": [
            "IWWF Wakesurf 2026 Rule 13a",
            "№808 п.3.4 / Приложение С: два прохождения по трассе (катер-доска)",
        ],
    },
    "wakeboard_cable_best_of_two": {
        "unit": "run",
        "course_passes_per_unit": 1,
        "scored_units_per_round": 2,
        "runs_per_round": 2,
        "score_aggregation": "best_of_runs",
        "ui_label_ru": "Выступление (лучшее из 2)",
        "attempt_no_meaning": "номер выступления в круге",
        "sources": [
            "IWWF Cable Wakeboard World Rule Book V12 2026 §§8.5, 9.5",
        ],
    },
    "wakeboard_boat_freeride_two_passes": {
        "unit": "scored_program",
        "course_passes_per_unit": 2,
        "scored_units_per_round": 1,
        "score_aggregation": "combined_single_sheet",
        "ui_label_ru": "Программа Freeride (2 прохождения)",
        "attempt_no_meaning": "номер оцениваемой программы в круге",
        "sources": [
            "IWWF Wakeboard Boat 2026 §§2.11.1–2.11.7, 2.12 (Freeride: two passes → one score)",
            "№808 Приложение В — размеры групп; шкала EIC 1–10 — pack RU_808_BOAT_EIC_10_DRAFT",
        ],
        "note_ru": "Стандартный формат Freeride: два прохождения = одна оценка",
    },
    "classical_attempts": {
        "unit": "attempt",
        "course_passes_per_unit": 1,
        "scored_units_per_round": 1,
        "score_aggregation": "discipline_specific",
        "ui_label_ru": "Попытка",
        "attempt_no_meaning": "номер попытки по правилам дисциплины",
        "sources": [
            "№808: прыжки (типично 3 попытки), слалом/фигурное — прохождения трассы",
        ],
    },
}

# Только scoring / discipline packs. Bracket packs (RU_808_APP_B и т.п.) сюда
# не кладём: App B покрывает катер + электротягу + ПОДА сразу.
PACK_PERFORMANCE: dict[str, str] = {
    "RU_808_APP_C_DRAFT": "wakesurf_two_passes_one_score",
    "IWWF_WAKESURF_2026_APP_B_DRAFT": "wakesurf_two_passes_one_score",
    "IWWF_WAKESURF_2026_DRAFT": "wakesurf_two_passes_one_score",
    "IWWF_WAKESURF_2024": "wakesurf_two_passes_one_score",
    "WSWS_WAKESURF_DRIVE": "wakesurf_two_passes_one_score",
    "IWWF_CABLE_TI_2025": "wakeboard_cable_best_of_two",
    "IWWF_CABLE_2026_DRAFT": "wakeboard_cable_best_of_two",
    "IWWF_BOAT_EIC_2025": "wakeboard_boat_freeride_two_passes",
    "RU_808_BOAT_EIC_10_DRAFT": "wakeboard_boat_freeride_two_passes",
}


def performance_model_for_pack(pack_id: str | None) -> dict[str, Any]:
    """Resolve performance model. Unknown / bracket-only packs → classical_attempts."""
    key = PACK_PERFORMANCE.get(pack_id or "", "classical_attempts")
    model = dict(PERFORMANCE_MODELS[key])
    model["model_id"] = key
    model["rules_pack_id"] = pack_id
    if pack_id == "RU_808_APP_B_DRAFT":
        model["note_ru"] = (
            "RU_808_APP_B_DRAFT задаёт только размеры групп. "
            "Модель выступления берите из scoring pack дисциплины "
            "(IWWF_BOAT_EIC_2025 / IWWF_CABLE_TI_2025), не из bracket pack."
        )
    return model
