"""Operational venue catalog (MVP). Federal IDs link via ExternalRef later."""

from __future__ import annotations

VENUES: dict[str, dict[str, str]] = {
    "venue_nizhny_kaban_kazan": {
        "title_ru": "Озеро Нижний Кабан, Казань",
        "city": "Казань",
    },
    "venue_moscow_tbd": {
        "title_ru": "Москва (площадка уточняется)",
        "city": "Москва",
    },
}


def venue_payload() -> dict[str, object]:
    return {"venues": VENUES, "total": len(VENUES)}


def resolve_venue_title(venue_id: str | None) -> str | None:
    if not venue_id:
        return None
    meta = VENUES.get(venue_id)
    if meta is None:
        return None
    return str(meta["title_ru"])
