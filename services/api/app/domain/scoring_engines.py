"""Scoring engines — pure calculation (no DB).

Engines aligned with packages/shared-policy/rules_catalog.yaml:
- WSWS_DRIVE
- IWWF_CABLE_TI
- IWWF_BOAT_EIC
- MANUAL_PLACE (passthrough)
"""

from __future__ import annotations

from statistics import mean
from typing import Any

ENGINE_CRITERIA: dict[str, tuple[str, ...]] = {
    "WSWS_DRIVE": ("difficulty", "risk", "intensity", "variety", "execution"),
    "IWWF_CABLE_TI": ("technical_performance", "impression"),
    "IWWF_BOAT_EIC": ("execution", "intensity", "composition"),
    "MANUAL_PLACE": (),
    "IWWF_WAKESURF_SUBJECTIVE": ("overall",),
    # DRAFT: IWWF Wakesurf 2026 Rule 13 — 4 criteria × 1–10, max 40. Not auto-selected.
    "IWWF_WAKESURF_EIDV_2026": ("execution", "intensity", "difficulty", "variety"),
}

CRITERIA_LABELS_RU: dict[str, str] = {
    "difficulty": "Сложность",
    "risk": "Риск",
    "intensity": "Интенсивность",
    "variety": "Разнообразие",
    "execution": "Исполнение",
    "technical_performance": "Техника",
    "impression": "Впечатление",
    "composition": "Композиция",
    "overall": "Общая оценка",
}

CRITERIA_HINTS_RU: dict[str, str] = {
    "execution": "Качество выполнения трюков и приземлений",
    "intensity": "Сила, скорость и давление в проходе",
    "difficulty": "Сложность выбранных элементов",
    "variety": "Разнообразие трюков в программе",
    "risk": "Риск и смелость связок (WSWS)",
    "technical_performance": "Техника исполнения (Cable TI)",
    "impression": "Общее впечатление от выступления",
    "composition": "Композиция программы (Boat EIC)",
    "overall": "Общая субъективная оценка",
}


class ScoringError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


def criteria_for_engine(engine: str) -> tuple[str, ...]:
    if engine not in ENGINE_CRITERIA:
        raise ScoringError("unknown_engine", f"Unknown scoring engine: {engine}")
    return ENGINE_CRITERIA[engine]


def _assert_score_step(value: float, *, step: float, key: str) -> None:
    if step <= 0:
        return
    # Allow float noise around multiples of step (e.g. 0.1).
    scaled = round(value / step)
    if abs(value - scaled * step) > 1e-6:
        raise ScoringError(
            "criteria_step",
            f"{key} must use step {step:g} (got {value})",
        )


def normalize_criteria_scores(
    engine: str,
    criteria: dict[str, float],
    *,
    min_score: float = 0.0,
    max_score: float = 100.0,
    score_step: float = 0.1,
) -> dict[str, float]:
    expected = criteria_for_engine(engine)
    if not expected:
        raise ScoringError("manual_engine", "MANUAL_PLACE does not accept criteria scores")
    missing = [c for c in expected if c not in criteria]
    if missing:
        raise ScoringError("missing_criteria", f"Missing criteria: {', '.join(missing)}")
    out: dict[str, float] = {}
    for key in expected:
        value = float(criteria[key])
        if value < min_score or value > max_score:
            raise ScoringError(
                "criteria_out_of_range",
                f"{key} must be between {min_score} and {max_score}",
            )
        _assert_score_step(value, step=score_step, key=key)
        out[key] = round(value, 3)
    return out


def judge_sheet_total(
    engine: str,
    criteria: dict[str, float],
    *,
    min_score: float = 0.0,
    max_score: float = 100.0,
    score_step: float = 0.1,
) -> float:
    """One judge sheet total. Scale comes from the event rule-pack.

    IWWF_WAKESURF_EIDV_2026: сумма 4 критериев (макс. 40), не среднее.
    IWWF_CABLE_TI / Boat EIC: среднее критериев.
    """
    norms = normalize_criteria_scores(
        engine,
        criteria,
        min_score=min_score,
        max_score=max_score,
        score_step=score_step,
    )
    if not norms:
        return 0.0
    if engine == "IWWF_WAKESURF_EIDV_2026":
        return round(sum(norms.values()), 3)
    return round(mean(norms.values()), 3)


def aggregate_panel(
    engine: str,
    judge_totals: list[float],
    *,
    drop_extremes: bool = False,
    judges_required: int | None = None,
) -> dict[str, Any]:
    """Aggregate multiple judges into panel score."""
    if not judge_totals:
        raise ScoringError("no_judges", "At least one judge score is required")
    totals = [round(float(t), 3) for t in judge_totals]
    if judges_required is not None and len(totals) < judges_required:
        raise ScoringError(
            "panel_incomplete",
            f"Нужна полная коллегия: {judges_required} судей, сейчас {len(totals)}",
        )
    used = list(totals)
    dropped: list[float] = []
    if drop_extremes and len(used) >= 5:
        ordered = sorted(used)
        dropped = [ordered[0], ordered[-1]]
        used = ordered[1:-1]
    panel = round(mean(used), 3)
    return {
        "engine": engine,
        "judge_count": len(totals),
        "judge_totals": totals,
        "used_totals": used,
        "dropped_totals": dropped,
        "panel_score": panel,
        "judges_required": judges_required,
    }


def best_of_runs(run_attempts: list[tuple[int, float]]) -> dict[str, Any]:
    """Pick best score; returns factual attempt_no (not list index)."""
    if not run_attempts:
        raise ScoringError("no_runs", "At least one run score is required")
    entries = [(int(att), round(float(score), 3)) for att, score in run_attempts]
    best_att, best_score = max(entries, key=lambda row: (row[1], -row[0]))
    run_scores = [score for _att, score in sorted(entries, key=lambda row: row[0])]
    return {
        "run_scores": run_scores,
        "run_attempts": [{"attempt_no": att, "score": score} for att, score in entries],
        "best_score": best_score,
        "best_attempt_no": best_att,
        # Legacy key — equals attempt_no, not list index.
        "best_run_index": best_att,
    }


def engine_meta(engine: str, pack: dict[str, Any] | None = None) -> dict[str, Any]:
    from app.domain.sport_rounds.performance import performance_model_for_pack

    criteria = list(criteria_for_engine(engine))
    pack = pack or {}
    min_score = float(pack.get("min_score", 0) or 0)
    max_score = float(pack.get("max_score", 100) or 100)
    score_step = float(pack.get("score_step", 0.1) or 0.1)
    pack_id = pack.get("id")
    perf = performance_model_for_pack(str(pack_id) if pack_id else None)
    scored_units = int(perf.get("scored_units_per_round") or perf.get("runs_per_round") or 1)
    placement = bool(
        pack.get("placement_overrides_score")
        or engine in {"IWWF_WAKESURF_EIDV_2026"}
    )
    return {
        "engine": engine,
        "criteria": criteria,
        "criteria_labels_ru": {c: CRITERIA_LABELS_RU.get(c, c) for c in criteria},
        "criteria_hints_ru": {c: CRITERIA_HINTS_RU.get(c, "") for c in criteria},
        "aggregation": "mean_of_judge_totals",
        "drop_extremes_if_judges_ge": 5 if engine == "WSWS_DRIVE" else None,
        "best_of_runs": bool(pack.get("best_of_runs"))
        or engine in {"IWWF_CABLE_TI", "IWWF_CABLE_2026"},
        "placement_overrides_score": placement,
        "sheet_total_mode": "sum" if engine == "IWWF_WAKESURF_EIDV_2026" else "mean",
        "min_score": min_score,
        "max_score": max_score,
        "score_step": score_step,
        "judges_min": int(pack.get("judges_min") or 3),
        "rules_pack": pack_id,
        "pack_status": pack.get("status"),
        "rules_pack_version": pack.get("version") or pack.get("bracket_version"),
        "scale_source": pack.get("source") or "rules_catalog",
        "scale_note": (
            f"Шкала {min_score:g}–{max_score:g} из rule-pack события, "
            "не универсальная замена спортивного регламента."
        ),
        "performance_model_id": perf.get("model_id"),
        "ui_label_ru": perf.get("ui_label_ru"),
        "scored_units_per_round": scored_units,
        "course_passes_per_unit": int(perf.get("course_passes_per_unit") or 1),
        "max_attempt_no": scored_units,
        "training_scale": str(pack.get("status") or "").upper() == "DRAFT",
        "official_calc_note_ru": pack.get("official_calc_note_ru"),
    }
