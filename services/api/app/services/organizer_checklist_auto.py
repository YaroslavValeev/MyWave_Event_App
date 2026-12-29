"""Server-side auto-confirm for objective organizer checklist items (CHAMP-03.2)."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.category import Category
from app.models.event import Event
from app.models.event_rules import EventRulesProfile
from app.models.judge_score import JudgeScore
from app.models.organizer_checklist import EventOrganizerChecklistItem
from app.models.result import Result
from app.models.training_slot import TrainingSlot
from app.services.organizer_catalog import load_organizer_catalog

# Catalog confirmation keys we can verify from SoT (never client-driven).
_AUTO_RULES = frozenset(
    {
        "public_preview",
        "scoreboard_live",
        "registration_open",
        "training_slots",
    }
)

_CATALOG_CONFIRMATION: dict[str, str] = {
    str(item["id"]): str(item.get("confirmation") or "")
    for item in load_organizer_catalog()["items"]
}


def _auto_item_ids() -> dict[str, list[str]]:
    by_rule: dict[str, list[str]] = {}
    for item_id, conf in _CATALOG_CONFIRMATION.items():
        if conf in _AUTO_RULES:
            by_rule.setdefault(conf, []).append(item_id)
    return by_rule


def _iso_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _was_auto_confirmed(item: EventOrganizerChecklistItem) -> bool:
    return (item.evidence or "").startswith("auto:")


def _evaluate_rule(
    db: Session,
    *,
    event_id: int,
    event: Event,
    rule: str,
) -> tuple[bool, str]:
    """Return (ok, evidence_string with real entity ids)."""
    checked = _iso_now()
    if rule == "public_preview":
        cats = (
            db.scalar(
                select(func.count()).select_from(Category).where(Category.event_id == event_id)
            )
            or 0
        )
        ok = bool(
            event.title
            and (event.city or event.venue or event.location)
            and cats > 0
            and event.starts_at is not None
        )
        evidence = (
            f"auto:public_preview;event_id={event_id};categories={int(cats)};"
            f"starts_at={event.starts_at.isoformat() if event.starts_at else ''};checked_at={checked}"
        )
        return ok, evidence

    if rule == "registration_open":
        ok = event.status in {"registration_open", "live", "completed"}
        evidence = (
            f"auto:registration_open;event_id={event_id};status={event.status};checked_at={checked}"
        )
        return ok, evidence

    if rule == "scoreboard_live":
        profile = db.scalar(
            select(EventRulesProfile).where(EventRulesProfile.event_id == event_id)
        )
        scoring_mode = (profile.scoring_mode if profile else "") or ""
        scores_n = (
            db.scalar(
                select(func.count())
                .select_from(JudgeScore)
                .where(JudgeScore.event_id == event_id)
            )
            or 0
        )
        published = (
            db.scalar(
                select(func.count())
                .select_from(Result)
                .where(Result.event_id == event_id, Result.status == "published")
            )
            or 0
        )
        ok = scoring_mode == "structured" or scores_n > 0 or published > 0
        evidence = (
            f"auto:scoreboard_live;event_id={event_id};scoring_mode={scoring_mode};"
            f"judge_scores={int(scores_n)};published_results={int(published)};checked_at={checked}"
        )
        return ok, evidence

    if rule == "training_slots":
        slots = (
            db.scalar(
                select(func.count())
                .select_from(TrainingSlot)
                .where(TrainingSlot.event_id == event_id)
            )
            or 0
        )
        first_id = db.scalar(
            select(TrainingSlot.id)
            .where(TrainingSlot.event_id == event_id)
            .order_by(TrainingSlot.id)
            .limit(1)
        )
        ok = slots > 0
        evidence = (
            f"auto:training_slots;event_id={event_id};training_slot_count={int(slots)};"
            f"sample_training_slot_id={first_id or ''};checked_at={checked}"
        )
        return ok, evidence

    return False, f"auto:unknown;event_id={event_id};checked_at={checked}"


def sync_auto_confirm(
    db: Session,
    *,
    event_id: int,
    items: list[EventOrganizerChecklistItem],
) -> bool:
    """Apply or revoke server auto-confirm. Returns True if any row changed."""
    event = db.get(Event, event_id)
    if event is None:
        return False

    by_id = {i.item_id: i for i in items}
    changed = False
    for rule, catalog_ids in _auto_item_ids().items():
        ok, evidence = _evaluate_rule(db, event_id=event_id, event=event, rule=rule)
        for catalog_id in catalog_ids:
            item = by_id.get(catalog_id)
            if item is None or item.is_custom:
                continue
            if item.status == "not_applicable":
                continue

            if ok:
                if item.status != "confirmed" or not _was_auto_confirmed(item):
                    item.status = "confirmed"
                    item.evidence = evidence
                    item.updated_by_user_id = None
                    changed = True
            elif _was_auto_confirmed(item):
                item.status = "not_started"
                item.evidence = None
                changed = True

    if changed:
        db.commit()
    return changed