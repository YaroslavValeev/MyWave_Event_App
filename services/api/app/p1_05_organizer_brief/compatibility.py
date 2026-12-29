"""Совместимость дисциплина ↔ способ буксировки ↔ установка."""

from __future__ import annotations

from typing import Any

from app.p1_05_organizer_brief.catalogs import (
    discipline_by_code,
    installation_by_id,
    spot_by_id,
)
from app.p1_05_organizer_brief.errors import IncompatibleCombination


def check_discipline_towing(discipline: str, towing_method: str) -> str | None:
    row = discipline_by_code(discipline)
    if row is None:
        return f"Дисциплина «{discipline}» отсутствует в каталоге."
    if towing_method and towing_method not in row["towing_methods"]:
        allowed = ", ".join(
            "электротяга" if x == "cable" else "катер" for x in row["towing_methods"]
        )
        return (
            f"Дисциплина «{row['label_ru']}» не сочетается со способом буксировки "
            f"«{'электротяга' if towing_method == 'cable' else 'катер'}». "
            f"Допустимо: {allowed}."
        )
    return None


def check_installation_towing(
    *,
    installation_id: str | None,
    towing_method: str | None,
    spot_id: str | None = None,
) -> str | None:
    if not installation_id:
        return None
    inst = installation_by_id(installation_id)
    if inst is None:
        return "Выбранная установка не найдена в справочнике площадок."
    if spot_id and inst.get("spot_id") != spot_id:
        return "Установка не принадлежит выбранной площадке."
    if towing_method and inst["towing_method"] != towing_method:
        return (
            f"Установка «{inst['label_ru']}» рассчитана на "
            f"{'электротягу' if inst['towing_method'] == 'cable' else 'катер'}, "
            f"а выбран способ буксировки "
            f"«{'электротяга' if towing_method == 'cable' else 'катер'}»."
        )
    return None


def check_spot_conduct(spot_id: str | None, conduct_method: str | None) -> str | None:
    if not spot_id or not conduct_method:
        return None
    spot = spot_by_id(spot_id)
    if spot is None:
        return "Площадка не найдена в справочнике."
    if conduct_method not in spot["conduct_methods"]:
        return (
            f"Площадка «{spot['label_ru']}» не подходит для способа проведения "
            f"«{'бассейн' if conduct_method == 'pool' else 'открытая вода'}»."
        )
    return None


def assert_content_compatible(content: dict[str, Any]) -> None:
    """Блокирующие ошибки совместимости — нельзя сохранить с ними даже черновик."""
    towing = content.get("towing_method") or ""
    conduct = content.get("conduct_method") or ""
    venue_source = content.get("venue_source") or "spotmap"
    spot_id = content.get("spot_id") or ""
    installation_id = content.get("installation_id") or ""
    errors: list[str] = []

    for item in content.get("program_items") or []:
        disc = item.get("discipline") or ""
        msg = check_discipline_towing(disc, towing)
        if msg:
            errors.append(msg)

    if venue_source == "spotmap":
        msg = check_spot_conduct(spot_id or None, conduct or None)
        if msg:
            errors.append(msg)
        msg = check_installation_towing(
            installation_id=installation_id or None,
            towing_method=towing or None,
            spot_id=spot_id or None,
        )
        if msg:
            errors.append(msg)

    if errors:
        # Уникальные формулировки без повторов.
        unique = list(dict.fromkeys(errors))
        raise IncompatibleCombination(
            "Черновик не сохранён: " + " ".join(unique),
            errors=unique,
        )
