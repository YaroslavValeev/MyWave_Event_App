"""Модели выступления / попытки / прохождения по дисциплинам (CHAMP-03).

attempt_no в Run/JudgeScore сохраняется: универсально удалять нельзя
(классика: прыжки, слалом и т.п.). Дисциплинарная семантика задаётся pack.
"""

from __future__ import annotations

from typing import Any

PERFORMANCE_MODELS: dict[str, dict[str, Any]] = {
    "wakesurf_two_passes_one_score": {
        "unit": "scored_program",
        "course_passes_per_unit": 2,
        "score_aggregation": "combined_single_sheet",
        "ui_label_ru": "Программа (2 прохождения)",
        "attempt_no_meaning": "номер оцениваемой программы в круге",
        "sources": [
            "IWWF Wakesurf 2026 Rule 13a",
            "№808: два прохождения по трассе для катер-доска",
        ],
    },
    "wakeboard_cable_best_of_two": {
        "unit": "run",
        "runs_per_round": 2,
        "score_aggregation": "best_of_runs",
        "ui_label_ru": "Выступление (лучшее из 2)",
        "attempt_no_meaning": "номер выступления в круге",
        "sources": [
            "IWWF Cable Wakeboard World Rule Book V12 2026 §§8.5, 9.5",
        ],
    },
    "classical_attempts": {
        "unit": "attempt",
        "score_aggregation": "discipline_specific",
        "ui_label_ru": "Попытка",
        "attempt_no_meaning": "номер попытки по правилам дисциплины",
        "sources": [
            "№808: прыжки (3 попытки), слалом/фигурное — прохождения",
        ],
    },
}

PACK_PERFORMANCE: dict[str, str] = {
    "RU_808_APP_C_DRAFT": "wakesurf_two_passes_one_score",
    "IWWF_WAKESURF_2026_APP_B_DRAFT": "wakesurf_two_passes_one_score",
    "IWWF_WAKESURF_2026_DRAFT": "wakesurf_two_passes_one_score",
    "IWWF_CABLE_TI_2025": "wakeboard_cable_best_of_two",
    "IWWF_CABLE_2026_DRAFT": "wakeboard_cable_best_of_two",
    "RU_808_APP_B_DRAFT": "wakeboard_cable_best_of_two",
}


def performance_model_for_pack(pack_id: str | None) -> dict[str, Any]:
    key = PACK_PERFORMANCE.get(pack_id or "", "classical_attempts")
    model = dict(PERFORMANCE_MODELS[key])
    model["model_id"] = key
    model["rules_pack_id"] = pack_id
    return model
