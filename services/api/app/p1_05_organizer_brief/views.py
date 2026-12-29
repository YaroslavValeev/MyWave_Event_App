"""Три независимых allowlist-представления из одной ревизии."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.p1_05_organizer_brief.catalogs import (
    ATHLETE_FEES,
    COMPETITION_FORMATS,
    CONDUCT_METHODS,
    EVENT_TYPES,
    JUDGING_PANELS,
    OFFICIAL_STATUS,
    REGIONS,
    SCHEDULE_STATUS,
    SPECTATOR_ENTRY,
    TOWING_METHODS,
    installation_by_id,
    knowledge_by_key,
    rules_by_id,
    spot_by_id,
)
from app.p1_05_organizer_brief.constants import CHECKLIST_REFERENCE, CONTOUR_CODE
from app.p1_05_organizer_brief.example_program import build_example_program
from app.p1_05_organizer_brief.labels import (
    cap_first,
    discipline_label,
    fmt_date_time,
    fmt_range,
    join_ru,
    level_label,
)
from app.p1_05_organizer_brief.synthetic import redact_contacts


class OfficialRegulationView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_draft: Literal[True] = True
    banner_ru: str
    title: str
    organizer_label_ru: str
    event_type_ru: str
    competition_format_ru: str
    level_ru: str
    official_status_ru: str
    region_ru: str
    conduct_method_ru: str
    towing_method_ru: str
    schedule_status_ru: str
    dates_ru: str
    start_time_ru: str
    end_time_ru: str
    registration_deadline_ru: str
    venue_name_ru: str
    venue_detail_ru: str
    venue_verified: bool
    venue_safety_label_ru: str
    program: list[dict[str, Any]]
    program_note: str
    eligibility: list[str]
    guardian_note: str
    safety: list[str]
    responsible_person: str
    judging_ru: str
    athlete_fee_ru: str
    contact_email: str
    contact_phone: str
    version_label_ru: str
    section_edit_targets: dict[str, int]
    jump_links: list[dict[str, Any]]


class AthleteCardView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_draft: Literal[True] = True
    banner_ru: str
    title: str
    dates_ru: str
    venue_name_ru: str
    venue_verified: bool
    disciplines: list[str]
    schedule_status_ru: str
    start_time_ru: str
    registration_deadline_ru: str
    athlete_fee_ru: str
    program: list[dict[str, Any]]
    eligibility: list[str]
    guardian_note: str
    safety: list[str]
    how_to_get: str
    contact_email: str
    contact_phone: str
    organizer_label_ru: str
    example_program: dict[str, Any]
    version_label_ru: str


class SpectatorHighlight(BaseModel):
    model_config = ConfigDict(extra="forbid")

    time: str
    title_ru: str
    discipline_ru: str = ""


class SpectatorPageView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_draft: Literal[True] = True
    banner_ru: str
    title: str
    dates_ru: str
    venue_name_ru: str
    venue_city_ru: str
    region_ru: str
    disciplines: list[str]
    spectator_entry_ru: str
    spectator_ticket_price: float | None
    spectator_zones: str
    highlights: list[SpectatorHighlight]
    example_program: dict[str, Any]
    how_to_get: str
    reserved_blocks: list[dict[str, str]]
    schedule_status_ru: str
    version_label_ru: str
    registration_available: Literal[False] = False
    livestream_available: Literal[False] = False
    # Контакты оргкомитета зрителю запрещены — поля отсутствуют.


BANNER = "Черновик · Тестовый контур · не для публикации"


def _opt_labels(items: list[dict[str, Any]] | None) -> list[str]:
    return [(i.get("label_ru") or "").strip() for i in (items or []) if (i.get("label_ru") or "").strip()]


def _time_of(iso: str) -> str:
    if "T" in iso:
        return iso.split("T", 1)[1][:5]
    return ""


def _venue(content: dict[str, Any]) -> tuple[str, str, str, bool]:
    if content.get("venue_source") == "manual":
        return (
            (content.get("venue_manual_name") or "").strip() or "Площадка не указана",
            (content.get("venue_manual_address") or "").strip(),
            REGIONS.get(content.get("region") or "", ""),
            False,
        )
    spot = spot_by_id(content.get("spot_id") or "")
    inst = installation_by_id(content.get("installation_id") or "")
    name = spot["label_ru"] if spot else "Площадка не указана"
    detail = inst["label_ru"] if inst else ""
    city = spot["city_ru"] if spot else REGIONS.get(content.get("region") or "", "")
    return name, detail, city, bool(spot)


def _athlete_fee(content: dict[str, Any]) -> str:
    fee = content.get("athlete_fee") or ""
    if fee == "paid":
        amount = content.get("athlete_fee_amount")
        return f"Платно, {amount} рублей" if amount is not None else "Платно"
    return ATHLETE_FEES.get(fee, "")


def _spectator_entry(content: dict[str, Any]) -> str:
    entry = content.get("spectator_entry") or ""
    if entry == "paid":
        price = content.get("spectator_ticket_price")
        return f"Платный вход, {price} рублей" if price is not None else "Платный вход"
    return SPECTATOR_ENTRY.get(entry, "")


def _program_rows(content: dict[str, Any], *, with_req: bool) -> list[dict[str, Any]]:
    rows = []
    for item in content.get("program_items") or []:
        rules = rules_by_id(item.get("rules_id") or "")
        tpl = knowledge_by_key(item.get("knowledge_template") or "")
        row = {
            "discipline_ru": cap_first(discipline_label(item.get("discipline") or "")),
            "categories": _opt_labels(item.get("categories")),
            "rules_ru": rules["label_ru"] if rules else "",
        }
        if with_req:
            row["requirements_ru"] = tpl["label_ru"] if tpl else ""
            row["requirements_state_ru"] = (
                f"{tpl['verification_status']}, {tpl['currency_status']}" if tpl else ""
            )
        rows.append(row)
    return rows


def _judging(content: dict[str, Any]) -> str:
    if content.get("event_type") == "training":
        return ""
    panel = content.get("judging_panel") or ""
    if panel == "custom":
        n = content.get("judges_count")
        return f"Судей: {n}" if n is not None else ""
    base = JUDGING_PANELS.get(panel, "")
    roles = _opt_labels(content.get("judging_roles"))
    if roles:
        return (base + ". " if base else "") + "Роли: " + ", ".join(roles)
    return base


def build_official_view(
    content: dict[str, Any],
    *,
    organizer_label_ru: str,
    version: int,
) -> OfficialRegulationView:
    venue_name, venue_detail, _city, verified = _venue(content)
    safety_label = (
        "безопасность не подтверждена"
        if not content.get("venue_safety_confirmed") or content.get("venue_source") == "manual"
        else "документы безопасности отмечены в тесте"
    )
    jump_links = [
        {"section": "general", "label_ru": "Общие положения", "step": 1},
        {"section": "dates", "label_ru": "Сроки и место", "step": 3},
        {"section": "program", "label_ru": "Спортивная программа", "step": 2},
        {"section": "eligibility", "label_ru": "Допуск", "step": 4},
        {"section": "safety", "label_ru": "Безопасность", "step": 4},
        {"section": "fees", "label_ru": "Финансовые условия", "step": 5},
    ]
    return OfficialRegulationView(
        is_draft=True,
        banner_ru=BANNER,
        title=(content.get("event_title") or "").strip() or "Название не указано",
        organizer_label_ru=organizer_label_ru,
        event_type_ru=EVENT_TYPES.get(content.get("event_type") or "", ""),
        competition_format_ru=COMPETITION_FORMATS.get(content.get("competition_format") or "", ""),
        level_ru=level_label(content),
        official_status_ru=OFFICIAL_STATUS.get(content.get("official_status") or "", ""),
        region_ru=REGIONS.get(content.get("region") or "", ""),
        conduct_method_ru=CONDUCT_METHODS.get(content.get("conduct_method") or "", ""),
        towing_method_ru=TOWING_METHODS.get(content.get("towing_method") or "", ""),
        schedule_status_ru=SCHEDULE_STATUS.get(content.get("schedule_status") or "", ""),
        dates_ru=fmt_range(content.get("starts_at"), content.get("ends_at")),
        start_time_ru=_time_of(content.get("starts_at") or ""),
        end_time_ru=_time_of(content.get("ends_at") or ""),
        registration_deadline_ru=fmt_date_time(content.get("registration_deadline")),
        venue_name_ru=venue_name,
        venue_detail_ru=venue_detail,
        venue_verified=verified,
        venue_safety_label_ru=safety_label,
        program=_program_rows(content, with_req=True),
        program_note=(content.get("program_note") or "").strip(),
        eligibility=_opt_labels(content.get("eligibility_docs")),
        guardian_note=(content.get("guardian_consent_note") or "").strip()
        if content.get("minors_allowed")
        else "",
        safety=_opt_labels(content.get("safety_measures")),
        responsible_person=(content.get("responsible_person") or "").strip(),
        judging_ru=_judging(content),
        athlete_fee_ru=_athlete_fee(content),
        contact_email=(content.get("org_contact_email") or "").strip(),
        contact_phone=(content.get("org_contact_phone") or "").strip(),
        version_label_ru=f"Версия данных {version} (черновик)",
        section_edit_targets={j["section"]: j["step"] for j in jump_links},
        jump_links=jump_links,
    )


def build_athlete_view(
    content: dict[str, Any],
    *,
    organizer_label_ru: str,
    version: int,
) -> AthleteCardView:
    venue_name, _detail, _city, verified = _venue(content)
    discs = [
        cap_first(discipline_label(p.get("discipline") or ""))
        for p in content.get("program_items") or []
    ]
    return AthleteCardView(
        is_draft=True,
        banner_ru=BANNER,
        title=(content.get("event_title") or "").strip() or "Название не указано",
        dates_ru=fmt_range(content.get("starts_at"), content.get("ends_at")),
        venue_name_ru=venue_name,
        venue_verified=verified,
        disciplines=discs,
        schedule_status_ru=SCHEDULE_STATUS.get(content.get("schedule_status") or "", ""),
        start_time_ru=_time_of(content.get("starts_at") or ""),
        registration_deadline_ru=fmt_date_time(content.get("registration_deadline")),
        athlete_fee_ru=_athlete_fee(content),
        program=_program_rows(content, with_req=False),
        eligibility=_opt_labels(content.get("eligibility_docs")),
        guardian_note=(content.get("guardian_consent_note") or "").strip()
        if content.get("minors_allowed")
        else "",
        safety=_opt_labels(content.get("safety_measures")),
        how_to_get=(content.get("how_to_get") or "").strip(),
        contact_email=(content.get("org_contact_email") or "").strip(),
        contact_phone=(content.get("org_contact_phone") or "").strip(),
        organizer_label_ru=organizer_label_ru,
        example_program=build_example_program(content),
        version_label_ru=f"Версия данных {version} (черновик)",
    )


def build_spectator_view(content: dict[str, Any], *, version: int) -> SpectatorPageView:
    venue_name, _detail, city, _verified = _venue(content)
    example = build_example_program(content)
    # Highlights: 2–3 карточки без дубля «Награждение».
    highlights: list[SpectatorHighlight] = []
    seen_titles: set[str] = set()
    for it in example.get("items") or []:
        if not it.get("highlight"):
            continue
        if "spectator" not in (it.get("audience") or []):
            continue
        title = it.get("title_ru") or ""
        if title == "Награждение":
            continue
        if title in seen_titles:
            continue
        seen_titles.add(title)
        disc = ""
        if ": " in title:
            disc = title.split(": ", 1)[1]
        highlights.append(
            SpectatorHighlight(time=it.get("time") or "", title_ru=title, discipline_ru=disc)
        )
        if len(highlights) >= 3:
            break
    # Программа для зрителя: Награждение один раз в конце дня (уже в example один раз).
    # Убрать дубликаты Награждение из items на всякий случай.
    dedup_items = []
    award_seen = False
    for it in example.get("items") or []:
        if it.get("title_ru") == "Награждение":
            if award_seen:
                continue
            award_seen = True
        dedup_items.append(it)
    example = {**example, "items": dedup_items}

    how = redact_contacts((content.get("how_to_get") or "").strip())
    discs = [
        cap_first(discipline_label(p.get("discipline") or ""))
        for p in content.get("program_items") or []
    ]
    return SpectatorPageView(
        is_draft=True,
        banner_ru=BANNER,
        title=(content.get("event_title") or "").strip() or "Название не указано",
        dates_ru=fmt_range(content.get("starts_at"), content.get("ends_at")),
        venue_name_ru=venue_name,
        venue_city_ru=city,
        region_ru=REGIONS.get(content.get("region") or "", ""),
        disciplines=discs,
        spectator_entry_ru=_spectator_entry(content),
        spectator_ticket_price=content.get("spectator_ticket_price"),
        spectator_zones=(content.get("spectator_zones") or "").strip()
        if content.get("spectator_entry") != "none"
        else "",
        highlights=highlights,
        example_program=example,
        how_to_get=how,
        reserved_blocks=[
            {
                "key": "scoreboard",
                "title_ru": "Табло результатов",
                "status_ru": "Место зарезервировано. Появится, когда будут подтверждённые данные.",
            },
            {
                "key": "livestream",
                "title_ru": "Трансляция",
                "status_ru": "Место зарезервировано. Трансляция не заявлена.",
            },
            {
                "key": "partners",
                "title_ru": "Партнёры",
                "status_ru": "Место зарезервировано. Партнёры не подтверждены.",
            },
        ],
        schedule_status_ru=SCHEDULE_STATUS.get(content.get("schedule_status") or "", ""),
        version_label_ru=f"Версия данных {version} (черновик)",
        registration_available=False,
        livestream_available=False,
    )


def build_all_views(
    content: dict[str, Any],
    *,
    organizer_label_ru: str,
    version: int,
) -> dict[str, Any]:
    official = build_official_view(
        content, organizer_label_ru=organizer_label_ru, version=version
    )
    athlete = build_athlete_view(
        content, organizer_label_ru=organizer_label_ru, version=version
    )
    spectator = build_spectator_view(content, version=version)
    return {
        "official": official.model_dump(mode="json"),
        "athlete": athlete.model_dump(mode="json"),
        "spectator": spectator.model_dump(mode="json"),
        "checklist_reference": CHECKLIST_REFERENCE,
        "contour_code": CONTOUR_CODE,
    }
