"""Проверка шагов и причины готовности (честные статусы Dot #4)."""

from __future__ import annotations

from typing import Any

from app.p1_05_organizer_brief.catalogs import (
    knowledge_by_key,
    rules_by_id,
    spot_by_id,
)
from app.p1_05_organizer_brief.compatibility import (
    check_discipline_towing,
    check_installation_towing,
    check_spot_conduct,
)
from app.p1_05_organizer_brief.labels import discipline_label


def _lines_from_options(items: list[dict[str, Any]] | None) -> list[str]:
    out = []
    for item in items or []:
        label = (item.get("label_ru") or "").strip()
        if label:
            out.append(label)
    return out


def is_training(content: dict[str, Any]) -> bool:
    return content.get("event_type") == "training"


def _bad_iso_dt(value: str) -> bool:
    if not value:
        return True
    try:
        from datetime import datetime

        datetime.fromisoformat(value.replace("Z", "+00:00"))
        return False
    except ValueError:
        return True


def validate_content(content: dict[str, Any]) -> list[dict[str, Any]]:
    """Список ошибок: step, field, msg, blocks."""
    E: list[dict[str, Any]] = []

    def add(step: int, field: str, msg: str, blocks: bool = True) -> None:
        E.append({"step": step, "field": field, "msg": msg, "blocks": blocks})

    title = (content.get("event_title") or "").strip()
    if not title:
        add(1, "event_title", "Укажите название мероприятия.")
    elif len(title) < 5:
        add(1, "event_title", "Название слишком короткое: нужно не меньше 5 символов.")
    if not content.get("event_type"):
        add(1, "event_type", "Выберите тип мероприятия.")
    if not content.get("competition_format"):
        add(
            1,
            "competition_format",
            "Выберите соревновательный формат или «Без соревновательного зачёта»."
            if is_training(content)
            else "Выберите соревновательный формат.",
        )
    if not content.get("conduct_method"):
        add(1, "conduct_method", "Выберите способ проведения: открытая вода или бассейн.")
    if not content.get("towing_method"):
        add(1, "towing_method", "Выберите способ буксировки: электротяга или катер.")
    if not content.get("event_level"):
        add(1, "event_level", "Выберите уровень мероприятия.")
    if not content.get("official_status"):
        add(1, "official_status", "Укажите, есть ли у мероприятия официальный статус.")
    if not content.get("region"):
        add(1, "region", "Выберите регион.")
    email = (content.get("org_contact_email") or "").strip()
    if email and "@" not in email:
        add(
            1,
            "org_contact_email",
            "Проверьте адрес почты: нужен вид «имя@пример.рф» или тестовая заглушка.",
            False,
        )

    items = content.get("program_items") or []
    if not items:
        add(2, "program_items", "Выберите дисциплину — от неё зависят категории и правила.")
    towing = content.get("towing_method") or ""
    for i, item in enumerate(items):
        disc = item.get("discipline") or ""
        nm = discipline_label(disc) or f"элемент {i + 1}"
        compat = check_discipline_towing(disc, towing)
        if compat:
            add(2, f"disc-{i}", compat)
        if not _lines_from_options(item.get("categories")):
            add(2, f"cat-{i}", f"Укажите категории для дисциплины «{nm}».")
        if not item.get("rules_id"):
            add(2, f"rules-{i}", f"Выберите версию правил из каталога для дисциплины «{nm}».")
        else:
            rules = rules_by_id(item["rules_id"])
            if rules is None:
                add(2, f"rules-{i}", f"Версия правил для «{nm}» не найдена в каталоге.")
            elif (
                "*" not in rules["applies_to_disciplines"]
                and disc not in rules["applies_to_disciplines"]
            ):
                add(2, f"rules-{i}", f"Версия правил не подходит для дисциплины «{nm}».")
        if not item.get("knowledge_template"):
            add(2, f"tpl-{i}", f"Выберите требования из базы знаний для дисциплины «{nm}».")

    starts = content.get("starts_at") or ""
    ends = content.get("ends_at") or ""
    if not starts or _bad_iso_dt(starts):
        add(3, "starts_at", "Укажите дату и время начала.")
    if not ends or _bad_iso_dt(ends):
        add(3, "ends_at", "Укажите дату и время окончания.")
    if starts and ends and not _bad_iso_dt(starts) and not _bad_iso_dt(ends):
        if ends <= starts:
            add(3, "ends_at", "Окончание должно быть позже начала.")
    reg = content.get("registration_deadline") or ""
    if not is_training(content):
        if not reg or _bad_iso_dt(reg):
            add(3, "registration_deadline", "Укажите срок окончания регистрации.")
        elif starts and not _bad_iso_dt(starts) and reg >= starts:
            add(3, "registration_deadline", "Регистрация должна заканчиваться до начала мероприятия.")
    elif reg and _bad_iso_dt(reg):
        add(3, "registration_deadline", "Дата окончания регистрации указана неверно.")

    venue_source = content.get("venue_source") or "spotmap"
    if venue_source == "spotmap":
        if not content.get("spot_id"):
            add(3, "spot_id", "Укажите площадку — документы безопасности не подтверждены.")
        else:
            msg = check_spot_conduct(content.get("spot_id"), content.get("conduct_method"))
            if msg:
                add(3, "spot_id", msg)
            if not content.get("installation_id"):
                add(3, "installation_id", "Выберите установку на площадке.")
            else:
                msg = check_installation_towing(
                    installation_id=content.get("installation_id"),
                    towing_method=content.get("towing_method"),
                    spot_id=content.get("spot_id"),
                )
                if msg:
                    add(3, "installation_id", msg)
    else:
        if not (content.get("venue_manual_name") or "").strip():
            add(3, "venue_manual_name", "Укажите название площадки.")
        if not (content.get("venue_manual_address") or "").strip():
            add(3, "venue_manual_address", "Укажите адрес или ориентир площадки.")

    if not _lines_from_options(content.get("eligibility_docs")):
        add(
            4,
            "eligibility_docs",
            "Укажите применимый допуск для тренировки."
            if is_training(content)
            else "Перечислите, что нужно для допуска.",
        )
    if content.get("minors_allowed") and not (content.get("guardian_consent_note") or "").strip():
        add(
            4,
            "guardian_consent_note",
            "Опишите, как оформляется согласие представителя для несовершеннолетних.",
        )
    if not _lines_from_options(content.get("safety_measures")):
        add(4, "safety_text", "Перечислите меры безопасности.")
    if not (content.get("responsible_person") or "").strip():
        add(4, "responsible_person", "Укажите ответственного за проведение.")
    if not is_training(content):
        if not content.get("judging_panel"):
            add(4, "judging_panel", "Выберите состав судейской коллегии.")
        elif content.get("judging_panel") == "custom":
            n = content.get("judges_count")
            if n is None:
                add(4, "judges_count", "Укажите число судей.")
            elif not (1 <= int(n) <= 20):
                add(4, "judges_count", "Число судей — от 1 до 20.")

    if not content.get("athlete_fee"):
        add(5, "athlete_fee", "Укажите, платное ли участие спортсменов.")
    elif content.get("athlete_fee") == "paid":
        amount = content.get("athlete_fee_amount")
        if amount is None:
            add(5, "athlete_fee_amount", "Укажите размер спортивного взноса.")
        elif float(amount) <= 0:
            add(5, "athlete_fee_amount", "Спортивный взнос должен быть больше нуля.")
    if not content.get("spectator_entry"):
        add(5, "spectator_entry", "Укажите условия входа для зрителей.")
    elif content.get("spectator_entry") == "paid":
        price = content.get("spectator_ticket_price")
        if price is None:
            add(5, "spectator_ticket_price", "Укажите цену входного билета для зрителей.")
        elif float(price) <= 0:
            add(5, "spectator_ticket_price", "Цена билета должна быть больше нуля.")
    if content.get("spectator_entry") and content.get("spectator_entry") != "none":
        if not (content.get("spectator_zones") or "").strip():
            add(5, "spectator_zones", "Опишите, где размещаются зрители.")
    if not (content.get("how_to_get") or "").strip():
        add(5, "how_to_get", "Опишите, как добраться до площадки.")

    return E


def requirements_status(content: dict[str, Any]) -> dict[str, Any]:
    """Честный статус требований: Knowledge schedule/venue ≠ спортивные правила."""
    issues: list[str] = []
    for item in content.get("program_items") or []:
        disc = discipline_label(item.get("discipline") or "")
        tpl = knowledge_by_key(item.get("knowledge_template") or "")
        rules = rules_by_id(item.get("rules_id") or "")
        if tpl is None and item.get("knowledge_template"):
            issues.append(f"Дисциплина «{disc}»: шаблон требований не найден.")
            continue
        if tpl and tpl["verification_status"] == "UNKNOWN":
            issues.append(f"Дисциплина «{disc}»: источник не проверен.")
        elif tpl and tpl["verification_status"] == "DEPRECATED":
            issues.append(f"Дисциплина «{disc}»: шаблон устарел.")
        elif tpl and tpl["currency_status"] != "CURRENT":
            issues.append(f"Дисциплина «{disc}»: версия требований заменена новой.")
        if rules and not rules.get("confirms_sport_rules"):
            issues.append(
                f"Дисциплина «{disc}»: выбранные правила/шаблон не подтверждают "
                "конкретные спортивные правила (требуется проверка)."
            )
        elif tpl and not tpl.get("confirms_sport_rules") and (
            rules is None or not rules.get("confirms_sport_rules")
        ):
            issues.append(
                f"Дисциплина «{disc}»: общий шаблон schedule/venue не подтверждает "
                "спортивные правила — требуется проверка."
            )
        if rules is None and item.get("rules_id"):
            issues.append(f"Дисциплина «{disc}»: версия правил не найдена.")
    verified = len(issues) == 0 and bool(content.get("program_items"))
    return {
        "code": "requirements_verified" if verified else "requirements_need_check",
        "label_ru": "Требования проверены" if verified else "требуется проверка",
        "ok": verified,
        "issues": issues,
    }


def venue_status(content: dict[str, Any]) -> dict[str, Any]:
    """SpotMap-выбор сам по себе не доказывает безопасность."""
    venue_source = content.get("venue_source") or "spotmap"
    selected = False
    if venue_source == "spotmap":
        selected = bool(content.get("spot_id") and content.get("installation_id"))
        if selected and spot_by_id(content.get("spot_id") or "") is None:
            selected = False
    else:
        selected = bool(
            (content.get("venue_manual_name") or "").strip()
            and (content.get("venue_manual_address") or "").strip()
        )
    safety_ok = bool(content.get("venue_safety_confirmed")) and selected and venue_source == "spotmap"
    if venue_source == "manual":
        label = "Площадка: выбрана · безопасность не подтверждена"
        code = "venue_unverified"
        ok = False
        detail = "Площадка указана вручную: «Не проверена». Документы безопасности не подтверждены."
    elif selected and not safety_ok:
        label = "Площадка: выбрана · безопасность не подтверждена"
        code = "venue_selected_safety_unconfirmed"
        ok = False
        detail = (
            "Площадка выбрана из справочника, но документы безопасности площадки "
            "не подтверждены отдельно."
        )
    elif safety_ok:
        label = "Площадка: выбрана · безопасность подтверждена (тест)"
        code = "venue_ok"
        ok = True
        detail = ""
    else:
        label = "Площадка не выбрана"
        code = "venue_missing"
        ok = False
        detail = "Укажите площадку."
    return {
        "code": code,
        "label_ru": label,
        "ok": ok,
        "selected": selected,
        "safety_confirmed": safety_ok,
        "detail": detail,
    }


def compute_readiness(
    content: dict[str, Any],
    *,
    preview_acked: bool,
    approval_status: str,
) -> dict[str, Any]:
    errors = [e for e in validate_content(content) if e["blocks"]]
    fields_ok = len(errors) == 0
    req = requirements_status(content)
    venue = venue_status(content)
    # Для согласования нужны заполненные поля, проверенные требования и площадка без «не подтверждена».
    unverified_blockers = list(req["issues"])
    if not venue["ok"]:
        if venue["detail"]:
            unverified_blockers.append(venue["detail"])

    approval_label = {
        "NOT_REQUESTED": "Ожидает согласования",
        "PENDING": "Запрос подготовлен · ждёт решения владельца",
        "APPROVED": "Согласовано (симуляция)",
        "REJECTED": "Отклонено (симуляция)",
        "INVALIDATED": "Согласование сброшено: данные изменились",
    }.get(approval_status, "Ожидает согласования")

    ready_for_approval = (
        fields_ok
        and req["ok"]
        and venue["ok"]
        and preview_acked
        and approval_status in ("NOT_REQUESTED", "INVALIDATED")
    )

    return {
        "fields": {
            "code": "fields_complete" if fields_ok else "fields_incomplete",
            "label_ru": "Поля заполнены" if fields_ok else "Не заполнено",
            "ok": fields_ok,
            "missing": errors,
        },
        "requirements": req,
        "venue": venue,
        "approval": {
            "code": approval_status,
            "label_ru": approval_label,
            "ok": approval_status == "APPROVED",
            "preview_acked": preview_acked,
        },
        "multi_discipline_exchange": {
            "readiness": "UNKNOWN",
            "label_ru": "Многодисциплинарный обмен P1-04: UNKNOWN",
            "note_ru": (
                "Готовность полного многодисциплинарного обмена с P1-04 не подтверждена. "
                "Этот статус никогда не входит в «зелёную» готовность согласования."
            ),
        },
        "ready_for_approval": ready_for_approval,
        "can_request_approval": ready_for_approval,
        "blocking_unverified": unverified_blockers,
        "all_errors": validate_content(content),
    }
