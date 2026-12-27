"""Group ranking helpers (CHAMP-03.1).

IWWF Wakesurf Rule 13: judge placement overrides numeric score.
Cable: no ties within a heat/group after panel aggregation.
"""

from __future__ import annotations

from typing import Any


class RankingError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


def rank_by_placement_then_score(
    rows: list[dict[str, Any]],
    *,
    placement_key: str = "placement",
    score_key: str = "score",
    id_key: str = "id",
) -> list[dict[str, Any]]:
    """Lower placement wins; if placement missing, fall back to higher score.

    Returns rows annotated with `rank` (1-based). Does not invent ties when
    placement is present and unique.
    """
    if not rows:
        return []

    def sort_key(row: dict[str, Any]) -> tuple:
        place = row.get(placement_key)
        score = float(row.get(score_key) or 0)
        rid = row.get(id_key)
        if place is None:
            # No placement: higher score first, then stable id
            return (1, -score, rid if rid is not None else 0)
        return (0, int(place), -score, rid if rid is not None else 0)

    ordered = sorted(rows, key=sort_key)
    out: list[dict[str, Any]] = []
    for idx, row in enumerate(ordered, start=1):
        item = dict(row)
        item["rank"] = idx
        out.append(item)
    return out


def assert_placement_overrides_score_example() -> list[dict[str, Any]]:
    """Doc/test helper: lower average score but better judge place → higher rank."""
    return rank_by_placement_then_score(
        [
            {"id": "A", "placement": 2, "score": 36.0},
            {"id": "B", "placement": 1, "score": 31.0},  # wins despite lower score
        ]
    )


def assert_no_panel_ties(
    panel_scores: list[tuple[Any, float]],
    *,
    tolerance: float = 1e-9,
) -> None:
    """Cable / №808: ties inside a group are not allowed after panel score."""
    seen: list[float] = []
    for _pid, score in panel_scores:
        for prev in seen:
            if abs(float(score) - float(prev)) <= tolerance:
                raise RankingError(
                    "tie_not_allowed",
                    "Ничья внутри группы не допускается: судьи должны развести места.",
                )
        seen.append(float(score))
