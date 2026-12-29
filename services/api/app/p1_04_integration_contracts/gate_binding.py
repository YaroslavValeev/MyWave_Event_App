"""P1-04a: binds a processed M02-TEST passport revision to the P1-03a gate.

The only module of this package that imports P1-03a. The dependency is one-way:
the gate reaches back solely through the guard registered here, which makes a
plain ``execute_live`` refuse a revision that stopped being eligible.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.m02_test.principal import SessionStore
from app.p1_03a_approval_gate.constants import (
    GATE_ACTION_DECIDE,
    TARGET_PASSPORT_A,
    TARGET_REF_ENTITY_PASSPORT,
)
from app.p1_03a_approval_gate.cross_contour import (
    assert_scope_matches_request,
    lookup_event_link_for_scope,
    lookup_link,
)
from app.p1_03a_approval_gate.db import init_p1_03a_integration_db
from app.p1_03a_approval_gate.errors import TargetGuardDenied
from app.p1_03a_approval_gate.fingerprint import sha256_canonical as gate_sha256
from app.p1_03a_approval_gate.live_auth import resolve_live_scope
from app.p1_03a_approval_gate.models import TargetObjectVersionRow
from app.p1_03a_approval_gate.store import (
    run_in_controlled_transaction,
    verify_simulated_approval,
)
from app.p1_03a_approval_gate.target_guard import GuardedTarget, register_target_guard
from app.p1_04_integration_contracts.authz import (
    AUTHORIZED_CONTOURS,
    authorize_ref,
    resolve_contour,
)
from app.p1_04_integration_contracts.constants import INBOX_PROCESSED, SYNTHETIC_MARKER
from app.p1_04_integration_contracts.db import init_p1_04_db
from app.p1_04_integration_contracts.eligibility import (
    EligibleRevision,
    assert_revision_eligible,
)
from app.p1_04_integration_contracts.errors import (
    ConfirmationDenied,
    P104Error,
    RevisionNotProcessed,
)
from app.p1_04_integration_contracts.models import (
    CalendarProjectionRow,
    HumanConfirmationRow,
    InboxRow,
)
from app.p1_04_integration_contracts.schemas import HumanConfirmation, TypedRef
from app.p1_04_integration_contracts.store import process_inbox_to_projection
from app.p1_04_integration_contracts.verification import utc_now


@dataclass(frozen=True)
class ConfirmationRecord:
    """Proof that the owner's DECISION was confirmed, NOT that it was executed.

    Execution is proven only by the P1-03a artifact. Detached from the session:
    reading an expired ORM row would open a transaction the gate then refuses.
    """

    confirmation_id: str
    envelope_id: str
    revision_id: str
    payload_sha256: str
    approval_id: str
    decision_row_id: int
    decision_fingerprint: str
    decision_actor_id: str
    confirmation_mode: str
    confirmed_at: datetime


def init_p1_04a_integration_db(engine: Engine) -> None:
    """All synthetic contours in one in-memory database, with the guard installed."""
    init_p1_03a_integration_db(engine)
    init_p1_04_db(engine)
    register_target_guard(TARGET_REF_ENTITY_PASSPORT, passport_revision_guard)


def passport_subject_payload(eligible: EligibleRevision) -> dict[str, Any]:
    """Exactly what the owner approves: revision, dates and Knowledge basis."""
    envelope, projection = eligible.envelope, eligible.projection
    return {
        "kind": "M02_TEST_PASSPORT_REVISION",
        "event_ref": envelope.event_ref.model_dump(mode="json"),
        "organization_ref": envelope.organization_ref.model_dump(mode="json"),
        "envelope_id": envelope.envelope_id,
        "contract_version": envelope.contract_version,
        "revision_id": envelope.revision_id,
        "revision_seq": envelope.revision_seq,
        "envelope_payload_sha256": envelope.payload_sha256,
        "starts_at": projection.starts_at,
        "ends_at": projection.ends_at,
        "date_status": projection.date_status,
        "is_official_published": projection.is_official_published,
        "knowledge_template_id": eligible.knowledge.template_id,
        "knowledge_version_sha": eligible.knowledge.version_sha,
    }


def process_inbox_and_sync_target(
    session: Session, inbox_id: str, *, now: datetime | None = None
) -> CalendarProjectionRow | None:
    """Apply a message and move the gate's live target version to that revision."""
    projection = process_inbox_to_projection(session, inbox_id, now=now)
    if projection is None:
        return None
    link = lookup_link(
        session,
        issuer=projection.issuer,
        entity_type="event_id",
        local_id=projection.event_local_id,
        tenant_id=projection.tenant_id,
    )
    target = session.scalar(
        select(TargetObjectVersionRow).where(
            TargetObjectVersionRow.tenant_id == link.p1_03_tenant_id,
            TargetObjectVersionRow.organization_id == link.p1_03_organization_id,
            TargetObjectVersionRow.event_id == link.p1_03_event_id,
            TargetObjectVersionRow.target_object_ref == TARGET_PASSPORT_A,
        )
    )
    if target is None:
        target = TargetObjectVersionRow(
            tenant_id=link.p1_03_tenant_id,
            organization_id=link.p1_03_organization_id,
            event_id=link.p1_03_event_id,
            target_object_ref=TARGET_PASSPORT_A,
            ref_issuer=projection.issuer,
            ref_entity_type=TARGET_REF_ENTITY_PASSPORT,
            ref_local_id=projection.event_local_id,
            synthetic_marker=SYNTHETIC_MARKER,
            is_synthetic=True,
        )
        session.add(target)
    target.target_object_version = projection.revision_id
    session.flush()
    return projection


def _event_ref_of(session: Session, target: GuardedTarget) -> TypedRef:
    """Map the gate target back to the P1-04 event through the TypedRef registry."""
    for contour in AUTHORIZED_CONTOURS:
        if contour.issuer != target.ref_issuer:
            continue
        ref = TypedRef(
            issuer=contour.issuer,
            entity_type="event_id",
            local_id=target.ref_local_id,
            tenant_id=contour.tenant_id,
        )
        authorize_ref(contour, ref, slot="event_ref", path="target")
        link = lookup_event_link_for_scope(
            session,
            m02_issuer=ref.issuer,
            m02_tenant_id=ref.tenant_id,
            p1_03_event_id=target.event_id,
            m02_event_local_id=ref.local_id,
        )
        if (link.p1_03_tenant_id, link.p1_03_organization_id) != (
            target.tenant_id,
            target.organization_id,
        ):
            break
        return ref
    raise TargetGuardDenied("target does not map to an authorized M02-TEST contour")


def passport_revision_guard(session: Session, target: GuardedTarget, now: datetime) -> None:
    del now  # eligibility has no time-based rule of its own
    try:
        event_ref = _event_ref_of(session, target)
        eligible = assert_revision_eligible(session, event_ref, target.target_object_version)
    except P104Error as exc:
        raise TargetGuardDenied(f"{exc.code}: {exc.message}") from exc
    if gate_sha256(passport_subject_payload(eligible)) != target.payload_sha256:
        raise TargetGuardDenied("approved payload does not describe the live revision")


def record_simulated_confirmation(
    session: Session,
    store: SessionStore,
    bearer: str,
    confirmation: HumanConfirmation,
    *,
    now: datetime | None = None,
) -> ConfirmationRecord:
    """Record the owner's SIMULATED decision against the message it was made about.

    DELIVERED ≠ PROCESSED ≠ APPROVED: requires a PROCESSED, still eligible
    message, an exact (event, revision, payload) match and the immutable P1-03a
    DecisionRow made by this very owner. Time and actor are server-derived.
    """
    moment = now or utc_now()

    def _body() -> ConfirmationRecord:
        scope = resolve_live_scope(
            session, store, bearer, action=GATE_ACTION_DECIDE, now=now
        )
        ref = confirmation.event_ref
        authorize_ref(
            resolve_contour(ref.tenant_id, ref.issuer), ref, slot="event_ref", path="event_ref"
        )

        inbox = session.scalar(
            select(InboxRow).where(InboxRow.envelope_id == confirmation.envelope_id)
        )
        if inbox is None:
            raise RevisionNotProcessed("envelope has not been delivered to the inbox")
        if inbox.status != INBOX_PROCESSED:
            raise RevisionNotProcessed(f"inbox envelope is {inbox.status}, not PROCESSED")
        if (
            (ref.tenant_id, ref.issuer, ref.local_id)
            != (inbox.tenant_id, inbox.issuer, inbox.event_local_id)
            or confirmation.revision_id != inbox.revision_id
            or confirmation.payload_sha256 != inbox.payload_sha256
        ):
            raise ConfirmationDenied(
                "event_ref/revision_id/payload_sha256 do not match the processed envelope"
            )
        eligible = assert_revision_eligible(session, ref, confirmation.revision_id)

        approval, decision = verify_simulated_approval(
            session,
            confirmation.approval_id,
            expected_fingerprint=confirmation.decision_fingerprint,
            now=moment,
        )
        assert_scope_matches_request(
            scope,
            tenant_id=approval.tenant_id,
            organization_id=approval.organization_id,
            event_id=approval.event_id,
        )
        if (
            approval.target_object_ref != TARGET_PASSPORT_A
            or approval.target_object_version != confirmation.revision_id
            or approval.payload_sha256 != gate_sha256(passport_subject_payload(eligible))
        ):
            raise ConfirmationDenied("approval was not given for this passport revision")
        if decision.decision_actor_id != scope.principal_id:
            raise ConfirmationDenied("only the deciding owner can confirm the decision")
        if (
            session.get(HumanConfirmationRow, confirmation.confirmation_id) is not None
            or session.scalar(
                select(HumanConfirmationRow).where(
                    HumanConfirmationRow.envelope_id == confirmation.envelope_id
                )
            )
            is not None
        ):
            raise ConfirmationDenied("confirmation is already recorded")

        row = HumanConfirmationRow(
            confirmation_id=confirmation.confirmation_id,
            envelope_id=confirmation.envelope_id,
            tenant_id=ref.tenant_id,
            issuer=ref.issuer,
            event_local_id=ref.local_id,
            revision_id=confirmation.revision_id,
            payload_sha256=confirmation.payload_sha256,
            approval_id=approval.approval_id,
            decision_row_id=decision.id,
            decision_fingerprint=decision.decision_fingerprint,
            decision_actor_id=decision.decision_actor_id,
            confirmation_mode=decision.decision_mode,
            confirmed_at=moment,
            synthetic_marker=SYNTHETIC_MARKER,
            is_synthetic=True,
        )
        session.add(row)
        session.flush()
        return ConfirmationRecord(
            **{item.name: getattr(row, item.name) for item in fields(ConfirmationRecord)}
        )

    return run_in_controlled_transaction(session, _body)
