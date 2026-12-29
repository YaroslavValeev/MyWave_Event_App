"""Пример программы — демонстрация, без автоназначения заездов."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from app.p1_05_organizer_brief.labels import discipline_label


def _day(iso: str) -> str:
    if "T" in iso:
        return iso.split("T", 1)[0]
    return iso[:10]


def build_example_program(content: dict[str, Any]) -> dict[str, Any]:
    starts = content.get("starts_at") or ""
    ends = content.get("ends_at") or ""
    items_prog = content.get("program_items") or []
    if not starts or not items_prog:
        return {
            "label_ru": "Пример программы",
            "auto_assigned": False,
            "items": [],
        }
    day1 = _day(starts)
    day2 = _day(ends) if ends else day1
    try:
        d1 = date.fromisoformat(day1)
        d2 = date.fromisoformat(day2)
        if d2 < d1:
            d2 = d1
    except ValueError:
        return {"label_ru": "Пример программы", "auto_assigned": False, "items": []}

    is_training = content.get("event_type") == "training"
    items: list[dict[str, Any]] = []
    items.append(
        {
            "day": d1.isoformat(),
            "time": "09:00",
            "title_ru": "Регистрация и мандатная комиссия",
            "audience": ["athlete"],
            "highlight": False,
        }
    )
    # Квалификация / финалы только для соревнований.
    times_q = ["10:30", "13:00", "15:30", "17:00", "18:30"]
    times_f = ["10:00", "12:30", "15:00", "17:00", "18:30"]
    if not is_training:
        for i, p in enumerate(items_prog):
            name = discipline_label(p.get("discipline") or "")
            items.append(
                {
                    "day": d1.isoformat(),
                    "time": times_q[i % len(times_q)],
                    "title_ru": f"Квалификация: {name}",
                    "audience": ["athlete", "spectator"],
                    "highlight": True,
                }
            )
        final_day = d2.isoformat()
        for i, p in enumerate(items_prog):
            name = discipline_label(p.get("discipline") or "")
            items.append(
                {
                    "day": final_day,
                    "time": times_f[i % len(times_f)],
                    "title_ru": f"Финалы: {name}",
                    "audience": ["athlete", "spectator"],
                    "highlight": True,
                }
            )
        items.append(
            {
                "day": final_day,
                "time": "18:00",
                "title_ru": "Награждение",
                "audience": ["athlete", "spectator"],
                "highlight": True,
            }
        )
    else:
        for i, p in enumerate(items_prog):
            name = discipline_label(p.get("discipline") or "")
            items.append(
                {
                    "day": d1.isoformat(),
                    "time": times_q[i % len(times_q)],
                    "title_ru": f"Тренировка: {name}",
                    "audience": ["athlete"],
                    "highlight": False,
                }
            )

    return {
        "label_ru": "Пример программы",
        "auto_assigned": False,
        "note_ru": (
            "Демонстрационный пример. Заезды, время и финалы назначаются "
            "организатором отдельно и здесь не утверждаются."
        ),
        "items": items,
    }
