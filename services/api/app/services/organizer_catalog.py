"""Load the versioned organizer checklist catalog."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.config import get_settings

CATALOG_ID = "organizer-checklist"
CATALOG_VERSION = "2026.12.1"
ALLOWED_STATUSES = (
    "not_started",
    "in_progress",
    "in_review",
    "confirmed",
    "not_applicable",
)
STATUS_LABELS = {
    "not_started": "Не начато",
    "in_progress": "В работе",
    "in_review": "На проверке",
    "confirmed": "Подтверждено",
    "not_applicable": "Не применимо",
}


def catalog_path() -> Path:
    return get_settings().repo_root / "packages" / "shared-schema" / "organizer-checklist.v1.json"


@lru_cache
def load_organizer_catalog() -> dict[str, Any]:
    path = catalog_path()
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("catalog_id") != CATALOG_ID:
        raise RuntimeError("Unexpected organizer catalog id")
    if int(data.get("item_count") or 0) != 73 or len(data.get("items") or []) != 73:
        raise RuntimeError("Organizer catalog must contain 73 items")
    return data


def catalog_item_map() -> dict[str, dict[str, Any]]:
    return {item["id"]: item for item in load_organizer_catalog()["items"]}
