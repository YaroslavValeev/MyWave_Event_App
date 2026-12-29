"""Heat-wide placement resolution (IWWF Rule 13 — no rounded mean as final place)."""

from __future__ import annotations

from typing import Any

from app.domain.sport_rounds.ranking import RankingError


def resolve_heat_placements(
    *,
    participant_ids: list[int],
    placements_by_participant: dict[int, list[int]],
    placements_by_judge: dict[int, dict[int, int]],
    judges_required: int,
    completed_participant_ids: set[int],
) -> dict[int, dict[str, Any]]:
    """Assign final places from full judge rankings in one heat/group.

    Uses sum of judge placements (lower wins). Ties on sum → contested (place=None).
    Does not round average placements to int.
    """
    if not participant_ids:
        return {}

    pending = [pid for pid in participant_ids if pid not in completed_participant_ids]
    if pending:
        raise RankingError(
            "athletes_not_complete",
            f"Не все спортсмены завершили выступление в группе: ожидаются {pending}",
        )

    for pid in participant_ids:
        places = placements_by_participant.get(pid) or []
        if len(places) < judges_required:
            raise RankingError(
                "incomplete_panel",
                f"Участник {pid}: недостаточно мест судей ({len(places)}/{judges_required})",
            )

    expected = len(participant_ids)
    for judge_id, by_pid in placements_by_judge.items():
        if len(by_pid) != expected:
            raise RankingError(
                "incomplete_judge_ranking",
                f"Судья {judge_id} выставил места не всем спортсменам группы",
            )
        values = [by_pid[pid] for pid in participant_ids]
        if len(set(values)) != expected:
            raise RankingError(
                "judge_ranking_not_unique",
                f"Судья {judge_id}: места в группе должны быть уникальны 1…{expected}",
            )
        if sorted(values) != list(range(1, expected + 1)):
            raise RankingError(
                "judge_ranking_incomplete",
                f"Судья {judge_id}: ожидается перестановка 1…{expected}",
            )

    metrics: list[tuple[int, int, float]] = []
    for pid in participant_ids:
        places = placements_by_participant[pid]
        placement_sum = int(sum(places))
        avg_score_proxy = float(sum(places)) / len(places)
        metrics.append((pid, placement_sum, avg_score_proxy))

    metrics.sort(key=lambda row: (row[1], row[2], row[0]))

    sums_seen: dict[int, list[int]] = {}
    for pid, psum, _ in metrics:
        sums_seen.setdefault(psum, []).append(pid)

    out: dict[int, dict[str, Any]] = {}
    rank = 0
    i = 0
    while i < len(metrics):
        pid, psum, avg = metrics[i]
        group = [m for m in metrics if m[1] == psum]
        tie_ids = [g[0] for g in group]
        contested = len(tie_ids) > 1
        rank += 1
        if contested:
            for tid, _, _avg in group:
                out[tid] = {
                    "place": None,
                    "contested": True,
                    "placement_sum": psum,
                    "mean_placement": _avg,
                    "rank": rank,
                }
        else:
            out[pid] = {
                "place": rank,
                "contested": False,
                "placement_sum": psum,
                "mean_placement": avg,
                "rank": rank,
            }
        i += len(group)

    return out