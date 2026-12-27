"""CHAMP-03: независимая проверка формул №808 В/С и IWWF Appendix B (DRAFT).

Контрольные N: 3, 6, 8, 13, 29.
Снятия / DNS / DNF / DQ / перезаезды — вне размерных формул.
"""

from __future__ import annotations

import pytest

from app.domain.scoring_engines import judge_sheet_total
from app.domain.sport_rounds import (
    BracketError,
    advance_by_places,
    load_bracket_pack,
    lookup_entry,
    performance_model_for_pack,
    validate_group_sizes,
)

CONTROL_N = (3, 6, 8, 13, 29)

EXPECTED = {
    3: {
        "qualification": [3],
        "lcq": None,
        "quarterfinal": None,
        "semifinal": None,
        "final": [3],
    },
    6: {
        "qualification": [6],
        "lcq": None,
        "quarterfinal": None,
        "semifinal": None,
        "final": [6],
    },
    8: {
        "qualification": [4, 4],
        "lcq": [4],
        "quarterfinal": None,
        "semifinal": None,
        "final": [6],
    },
    13: {
        "qualification": [4, 4, 5],
        "lcq": [4],
        "quarterfinal": None,
        "semifinal": [5, 5],
        "final": [6],
    },
    29: {
        "qualification": [4, 5, 5, 5, 5, 5],
        "lcq": [6, 5],
        "quarterfinal": [5, 5, 5, 5],
        "semifinal": [6, 6],
        "final": [6],
    },
}

PACKS = (
    "RU_808_APP_B_DRAFT",
    "RU_808_APP_C_DRAFT",
    "IWWF_WAKESURF_2026_APP_B_DRAFT",
)


@pytest.mark.parametrize("pack_id", PACKS)
@pytest.mark.parametrize("n", CONTROL_N)
def test_808_and_iwwf_control_sizes(pack_id: str, n: int) -> None:
    entry = lookup_entry(pack_id, n)
    expected = EXPECTED[n]
    for stage in ("qualification", "lcq", "quarterfinal", "semifinal", "final"):
        want = expected[stage]
        got = entry.get(stage)
        if want is None:
            assert got is None
            continue
        assert got is not None
        sizes = validate_group_sizes(got)
        assert sizes == want
        assert all(1 <= s <= 6 for s in sizes)
        if stage == "qualification":
            assert sum(sizes) == n


@pytest.mark.parametrize("pack_id", PACKS)
def test_packs_are_draft(pack_id: str) -> None:
    pack = load_bracket_pack(pack_id)
    assert pack["status"] == "DRAFT"


def test_advance_by_places_not_raw_scores() -> None:
    # Группа A: места [101, 102, 103] — места, не баллы.
    # Группа B: места [201, 202, 203]
    advanced = advance_by_places([[101, 102, 103], [201, 202, 203]], top_each=2)
    assert advanced == [101, 102, 201, 202]


def test_advance_rejects_short_group() -> None:
    with pytest.raises(BracketError) as exc:
        advance_by_places([[1]], top_each=2)
    assert exc.value.code == "insufficient_ranked"


def test_dns_dnf_excluded_before_advance() -> None:
    # DNS/DNF уже отфильтрованы: в группе осталось 3 ranked из 4.
    ranked = [[10, 11, 12]]  # participant 13 был DNS
    assert advance_by_places(ranked, top_each=2) == [10, 11]


def test_wakesurf_performance_two_passes_one_score() -> None:
    model = performance_model_for_pack("IWWF_WAKESURF_2026_DRAFT")
    assert model["course_passes_per_unit"] == 2
    assert model["score_aggregation"] == "combined_single_sheet"


def test_cable_best_of_two() -> None:
    model = performance_model_for_pack("IWWF_CABLE_TI_2025")
    assert model["runs_per_round"] == 2
    assert model["score_aggregation"] == "best_of_runs"


def test_bracket_pack_app_b_does_not_imply_cable_performance() -> None:
    """№808 Приложение В — только размеры групп (катер+электротяга+ПОДА)."""
    model = performance_model_for_pack("RU_808_APP_B_DRAFT")
    assert model["model_id"] == "classical_attempts"
    assert "note_ru" in model
    boat = performance_model_for_pack("IWWF_BOAT_EIC_2025")
    assert boat["model_id"] == "wakeboard_boat_freeride_two_passes"
    assert boat["course_passes_per_unit"] == 2
    assert boat["scored_units_per_round"] == 1


def test_iwwf_wakesurf_2026_sheet_sum_not_mean() -> None:
    total = judge_sheet_total(
        "IWWF_WAKESURF_EIDV_2026",
        {"execution": 8.0, "intensity": 7.5, "difficulty": 9.0, "variety": 6.5},
        min_score=1.0,
        max_score=10.0,
    )
    assert total == 31.0


def test_lookup_unknown_n_is_explicit() -> None:
    with pytest.raises(BracketError) as exc:
        lookup_entry("RU_808_APP_B_DRAFT", 99)
    assert exc.value.code == "unsupported_n"
    assert "Не поддерживается" in exc.value.message
