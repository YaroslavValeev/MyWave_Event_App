"""Sport eligibility gate (ADR-0018). Media consents never deny sport access."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.consent import PURPOSE_GUARDIAN_SPORT
from app.domain.legal_basis import LEGAL_BASIS_CODES
from app.models.event import Event, EventStatus
from app.models.event_rules import EventRulesProfile
from app.models.fvls_contract import ContractBinding, EligibilityDecision, GuardianLink
from app.models.participant import Participant
from app.services.consent_service import has_active_consent

AGE_OF_MAJORITY = 18


class EligibilityError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def _ref_year(event: Event) -> int:
    if event.starts_at is not None:
        return event.starts_at.year
    return datetime.now(timezone.utc).year


def is_minor_participant(participant: Participant, event: Event) -> bool:
    if participant.birth_year is None:
        return False
    age = _ref_year(event) - int(participant.birth_year)
    return age < AGE_OF_MAJORITY


def _medical_required(db: Session, event_id: int) -> bool:
    profile = db.scalar(select(EventRulesProfile).where(EventRulesProfile.event_id == event_id))
    return bool(profile and profile.require_medical_cert)


def _active_guardian(db: Session, *, event_id: int, minor_user_id: int) -> GuardianLink | None:
    return db.scalar(
        select(GuardianLink).where(
            GuardianLink.event_id == event_id,
            GuardianLink.minor_user_id == minor_user_id,
            GuardianLink.status == "active",
        )
    )


def evaluate_participant(
    db: Session,
    *,
    event: Event,
    participant: Participant,
    persist: bool = True,
) -> EligibilityDecision:
    """Return latest decision; media/ad consents are intentionally ignored for deny."""
    allowed = True
    basis: str | None = None
    reason = "Допуск разрешён"

    if event.status == EventStatus.cancelled.value:
        allowed = False
        basis = "EVENT_CANCELLED"
        reason = LEGAL_BASIS_CODES[basis]["title_ru"]
    elif _medical_required(db, event.id) and not participant.has_medical_cert:
        allowed = False
        basis = "MED_REQUIRED_MISSING"
        reason = LEGAL_BASIS_CODES[basis]["title_ru"]
    elif is_minor_participant(participant, event):
        if participant.user_id is None:
            allowed = False
            basis = "GUARD_CONSENT_MISSING"
            reason = "Несовершеннолетний без привязанного аккаунта / представителя"
        else:
            link = _active_guardian(db, event_id=event.id, minor_user_id=participant.user_id)
            if link is None:
                allowed = False
                basis = "GUARD_CONSENT_MISSING"
                reason = LEGAL_BASIS_CODES[basis]["title_ru"]
            elif not has_active_consent(
                db, user_id=link.guardian_user_id, purpose=PURPOSE_GUARDIAN_SPORT
            ):
                allowed = False
                basis = "GUARD_CONSENT_MISSING"
                reason = "Нет активного согласия законного представителя на участие"
            else:
                revoked = db.scalar(
                    select(GuardianLink).where(
                        GuardianLink.event_id == event.id,
                        GuardianLink.minor_user_id == participant.user_id,
                        GuardianLink.status == "revoked",
                    )
                )
                if revoked and link is None:
                    allowed = False
                    basis = "GUARD_CONSENT_REVOKED"
                    reason = LEGAL_BASIS_CODES[basis]["title_ru"]

    # Required sport contract binding (if present in pack and marked required).
    if allowed:
        missing = db.scalar(
            select(ContractBinding).where(
                ContractBinding.event_id == event.id,
                ContractBinding.purpose == "sport_participation",
                ContractBinding.required_for_eligibility.is_(True),
                ContractBinding.status != "signed",
            )
        )
        if missing is not None:
            allowed = False
            basis = "DOC_SPORT_CONSENT_MISSING"
            reason = LEGAL_BASIS_CODES[basis]["title_ru"]

    if basis is not None and basis in LEGAL_BASIS_CODES:
        # Safety: never treat media codes as deny (defense in depth).
        if not LEGAL_BASIS_CODES[basis]["blocks_sport_eligibility"]:
            allowed = True
            basis = None
            reason = "Допуск разрешён (медиа-ограничение не блокирует спорт)"

    if persist:
        for old in db.scalars(
            select(EligibilityDecision).where(
                EligibilityDecision.event_id == event.id,
                EligibilityDecision.participant_id == participant.id,
                EligibilityDecision.superseded_at.is_(None),
            )
        ).all():
            old.superseded_at = datetime.now(timezone.utc)
            db.add(old)

    decision = EligibilityDecision(
        event_id=event.id,
        participant_id=participant.id,
        allowed=allowed,
        legal_basis_code=basis,
        reason=reason,
    )
    if persist:
        db.add(decision)
        db.flush()
    return decision
