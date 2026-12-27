"""Версионируемые таблицы кругов №808 В/С и IWWF Appendix B (DRAFT).

Формулы читаются из packages/shared-policy/sport_brackets/*.draft.json.
Снятия / DNS / DNF / DQ / перезаезды не входят в размерные формулы.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

ROUND_KINDS = (
    "qualification",
    "lcq",
    "quarterfinal",
    "semifinal",
    "final",
)

ROUND_KIND_LABELS_RU: dict[str, str] = {
    "qualification": "Квалификация",
    "lcq": "Последний шанс",
    "quarterfinal": "Четвертьфинал",
    "semifinal": "Полуфинал",
    "final": "Финал",
}

_PACK_FILES = {
    "RU_808_APP_B_DRAFT": "ru_808_appendix_b.draft.json",
    "RU_808_APP_C_DRAFT": "ru_808_appendix_c.draft.json",
    "IWWF_WAKESURF_2026_APP_B_DRAFT": "iwwf_wakesurf_2026_appendix_b.draft.json",
}


class BracketError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


def _brackets_dir() -> Path:
    # services/api/app/domain/sport_rounds → repository checkout top
    here = Path(__file__).resolve()
    repo = here.parents[5]
    return repo / "packages" / "shared-policy" / "sport_brackets"


@lru_cache(maxsize=16)
def load_bracket_pack(pack_id: str) -> dict[str, Any]:
    filename = _PACK_FILES.get(pack_id)
    if not filename:
        raise BracketError("unknown_bracket_pack", f"Unknown bracket pack: {pack_id}")
    path = _brackets_dir() / filename
    if not path.is_file():
        raise BracketError("bracket_pack_missing", f"Bracket file not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    # New official packs ship as DRAFT until chief judge approval.
    # Callers must not treat DRAFT as enforceable for official protocols.
    return data


def list_bracket_packs() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for pack_id in _PACK_FILES:
        pack = load_bracket_pack(pack_id)
        out.append(
            {
                "pack_id": pack_id,
                "status": pack.get("status"),
                "title_ru": pack.get("title_ru"),
                "source": pack.get("source"),
            }
        )
    return out


def lookup_entry(pack_id: str, participant_count: int) -> dict[str, Any]:
    if participant_count < 1:
        raise BracketError("invalid_count", "participant_count must be >= 1")
    pack = load_bracket_pack(pack_id)
    entries = pack.get("entries") or {}
    key = str(int(participant_count))
    if key not in entries:
        raise BracketError(
            "unsupported_n",
            f"Не поддерживается: pack {pack_id} не содержит схему кругов для N={participant_count}",
        )
    return entries[key]


def validate_group_sizes(stage: dict[str, Any] | None, *, max_size: int = 6) -> list[int]:
    if stage is None:
        return []
    groups = list(stage.get("groups") or [])
    if not groups:
        raise BracketError("empty_groups", "Stage has no groups")
    for size in groups:
        if int(size) < 1 or int(size) > max_size:
            raise BracketError(
                "group_size_out_of_range",
                f"Group size {size} outside 1..{max_size}",
            )
    declared_total = stage.get("total")
    if declared_total is not None and int(declared_total) != sum(int(g) for g in groups):
        raise BracketError(
            "group_total_mismatch",
            f"Declared total {declared_total} != sum(groups)={sum(int(g) for g in groups)}",
        )
    return [int(g) for g in groups]


def advance_by_places(
    group_places: list[list[int]],
    *,
    top_each: int,
) -> list[int]:
    """Выбрать прошедших по местам внутри каждой группы.

    group_places[i] — participant_id в порядке мест (1-е, 2-е, …) внутри группы i.
    Сырые баллы разных групп не сравниваются.
    Участники со статусами DNS/DNF/DQ/снятие должны быть уже исключены из списков.
    """
    if top_each < 1:
        raise BracketError("invalid_top_each", "top_each must be >= 1")
    advanced: list[int] = []
    for places in group_places:
        if len(places) < top_each:
            raise BracketError(
                "insufficient_ranked",
                f"Group has {len(places)} ranked athletes, need top {top_each}",
            )
        advanced.extend(places[:top_each])
    return advanced


def lcq_pool_by_places(
    group_places: list[list[int]],
    *,
    top_each: int,
) -> list[int]:
    """Не прошедшие напрямую → пул последнего шанса (места после top_each).

    Порядок: по группам, затем по месту внутри группы (худшие места последними в группе).
    """
    if top_each < 1:
        raise BracketError("invalid_top_each", "top_each must be >= 1")
    pool: list[int] = []
    for places in group_places:
        if len(places) < top_each:
            raise BracketError(
                "insufficient_ranked",
                f"Group has {len(places)} ranked athletes, need top {top_each}",
            )
        pool.extend(places[top_each:])
    return pool
