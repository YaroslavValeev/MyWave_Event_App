"""Синтетические контакты: только заглушки, без реальных PII."""

from __future__ import annotations

import re

from app.p1_05_organizer_brief.catalogs import (
    ALLOWED_SYNTHETIC_EMAIL_SUFFIXES,
    ALLOWED_SYNTHETIC_PHONE_PREFIX,
)
from app.p1_05_organizer_brief.errors import ContentRejected

_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_PHONE_DIGITS = re.compile(r"\d+")
# Имена автоматически надёжно не детектируются — это отмечено в отчёте.
_CONTACT_LIKE = re.compile(
    r"([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|\+7[\s-]?\d[\d\s-]{8,})",
    re.IGNORECASE,
)


def is_allowed_synthetic_email(value: str) -> bool:
    if not value:
        return True
    if not _EMAIL_RE.match(value):
        return False
    lower = value.lower()
    return any(lower.endswith(sfx) or sfx in lower for sfx in ALLOWED_SYNTHETIC_EMAIL_SUFFIXES)


def is_allowed_synthetic_phone(value: str) -> bool:
    if not value:
        return True
    if value.startswith(ALLOWED_SYNTHETIC_PHONE_PREFIX):
        return True
    # Запретить «похожие на реальные» номера.
    digits = "".join(_PHONE_DIGITS.findall(value))
    if digits.startswith("7") and len(digits) >= 11 and not digits.startswith("7000"):
        return False
    if digits.startswith("8") and len(digits) >= 11:
        return False
    return value.startswith("+7 000") or value.startswith("+7000")


def assert_synthetic_contacts(email: str | None, phone: str | None) -> None:
    email = (email or "").strip()
    phone = (phone or "").strip()
    if email and not is_allowed_synthetic_email(email):
        raise ContentRejected(
            "В тестовом контуре допустимы только синтетические адреса "
            "(например, org-test@example.invalid).",
            field="org_contact_email",
        )
    if phone and not is_allowed_synthetic_phone(phone):
        raise ContentRejected(
            "В тестовом контуре допустимы только синтетические телефоны "
            "(например, +7 000 000-00-00).",
            field="org_contact_phone",
        )


def redact_contacts(text: str) -> str:
    """Для зрительского представления: скрыть похожие на контакты фрагменты."""
    if not text:
        return text
    return _CONTACT_LIKE.sub("[скрыто]", text)
