"""Русские подписи и форматирование дат (год один раз)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from app.p1_05_organizer_brief.catalogs import (
    COMPETITION_FORMATS,
    CONDUCT_METHODS,
    EVENT_LEVELS,
    EVENT_TYPES,
    OFFICIAL_STATUS,
    REGIONS,
    SCHEDULE_STATUS,
    TOWING_METHODS,
    discipline_by_code,
)

MONTHS = (
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
)
WEEKDAYS = (
    "воскресенье",
    "понедельник",
    "вторник",
    "среда",
    "четверг",
    "пятница",
    "суббота",
)


def _parse_date(value: str | date | datetime | None) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value)
    if "T" in text:
        text = text.split("T", 1)[0]
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def fmt_date_full(value: str | date | datetime | None) -> str:
    d = _parse_date(value)
    if d is None:
        return ""
    return f"{d.day} {MONTHS[d.month - 1]} {d.year} года"


def fmt_date_weekday(value: str | date | datetime | None) -> str:
    d = _parse_date(value)
    if d is None:
        return ""
    return f"{fmt_date_full(d)}, {WEEKDAYS[d.weekday()]}"


def fmt_date_time(value: str | None, time: str | None = None) -> str:
    """«1 июня 2027 года, 00:00» — год один раз."""
    if not value:
        return ""
    if "T" in value and time is None:
        dt = value.replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(dt)
            return f"{fmt_date_full(parsed.date())}, {parsed.strftime('%H:%M')}"
        except ValueError:
            return value
    base = fmt_date_full(value)
    if not base:
        return ""
    if time:
        return f"{base}, {time}"
    return base


def fmt_range(starts_at: str | None, ends_at: str | None) -> str:
    a = _parse_date(starts_at)
    b = _parse_date(ends_at)
    if a is None:
        return ""
    if b is None or a == b:
        return fmt_date_full(a)
    if a.year == b.year and a.month == b.month:
        return f"{a.day}–{b.day} {MONTHS[a.month - 1]} {a.year} года"
    if a.year == b.year:
        return (
            f"{a.day} {MONTHS[a.month - 1]} — {b.day} {MONTHS[b.month - 1]} {a.year} года"
        )
    return f"{fmt_date_full(a)} — {fmt_date_full(b)}"


def level_label(content: dict[str, Any]) -> str:
    level = content.get("event_level") or ""
    if level == "local":
        return (
            "Муниципальный"
            if content.get("municipal_level_confirmed")
            else EVENT_LEVELS["local"]
        )
    if level == "national":
        return (
            "Всероссийский"
            if content.get("russian_profile_national_status")
            else EVENT_LEVELS["national"]
        )
    return EVENT_LEVELS.get(level, "")


def discipline_label(code: str) -> str:
    row = discipline_by_code(code)
    return row["label_ru"] if row else code


def join_ru(items: list[str]) -> str:
    items = [x for x in items if x]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " и " + items[-1]


def cap_first(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def label_maps() -> dict[str, dict[str, str]]:
    return {
        "event_type": EVENT_TYPES,
        "competition_format": COMPETITION_FORMATS,
        "conduct_method": CONDUCT_METHODS,
        "towing_method": TOWING_METHODS,
        "official_status": OFFICIAL_STATUS,
        "region": REGIONS,
        "schedule_status": SCHEDULE_STATUS,
        "event_level": EVENT_LEVELS,
    }
