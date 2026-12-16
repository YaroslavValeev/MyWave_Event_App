"""Stub contract pack template for an event (phase B)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PackItem:
    purpose: str
    title_ru: str
    required_for_eligibility: bool
    default_status: str = "draft"


# Media / commercial items are in the pack but never gate sport eligibility (ADR-0018).
EVENT_CONTRACT_PACK: tuple[PackItem, ...] = (
    PackItem("sport_participation", "Спортивное участие / регламент", True),
    PackItem("medical_processing", "Обработка медицинских данных допуска", True),
    PackItem("guardian_participation", "Согласие законного представителя (миноры)", True),
    PackItem("equipment_branding", "Экипировка и символика", False),
    PackItem("media_rights", "Права на освещение мероприятия", False),
    PackItem("photo_accreditation", "Аккредитация фото/видео/вещание", False),
)


def pack_purposes() -> list[str]:
    return [p.purpose for p in EVENT_CONTRACT_PACK]
