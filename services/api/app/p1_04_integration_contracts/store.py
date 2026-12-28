"""Atomic preparation+outbox write, delivery, and inbox→projection processing.

Ingestion (``receive_envelope`` / ``deliver_outbox_to_inbox``) owns its
transaction: CONFLICT and DEAD_LETTER are committed before the denial is raised.
Every other function joins the caller's transaction. A REJECTED status lost to a
caller rollback is harmless there, because processing re-verifies from scratch.
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from app.p1_04_integration_contracts.authz import authorize_envelope, authorize_ref, resolve_contour
from app.p1_04_integration_contracts.boundary import inbox_transaction
from app.p1_04_integration_contracts.constants import (
    CONSUMER_CALENDAR,
    CONTRACT_ACTIVE,
    CONTRACT_ID,
    CONTRACT_RETIRED,
    CONTRACT_VERSION,
    CONTRACT_VERSION_RETIRED,
    DATE_VALIDITY_ACTIVE,
    DATE_VALIDITY_REVOKED,
    DATE_VALIDITY_SUPERSEDED,
    INBOX_CONFLICT,
    INBOX_PROCESSED,
    INBOX_RECEIVED,
    INBOX_REJECTED,
    INBOX_STALE_IGNORED,
    OUTBOX_DEAD_LETTER,
    OUTBOX_DELIVERED,
    OUTBOX_PENDING,
    PRODUCER_EVENT_APP,
    RETRY_MAX_ATTEMPTS,
    SYNTHETIC_MARKER,
)
from app.p1_04_integration_contracts.errors import (
    DeliveryFailed,
    EnvelopeNotFound,
    IdempotencyConflict,
    KnowledgeTemplateRejected,
    OutboxWriteAborted,
    P104Error,
    RevisionConflict,
    StaleRevisionIgnored,
)
from app.p1_04_integration_contracts.hashing import canonical_json
from app.p1_04_integration_contracts.knowledge import resolve_template_ref
from app.p1_04_integration_contracts.models import (
    CalendarProjectionRow,
    ContractVersionRow,
    HumanConfirmationRow,
    InboxRow,
    KnowledgeTemplateRow,
    OutboxRow,
    PreparationRow,
    ProjectionHistoryRow,
    RevisionRevocationRow,
)
from app.p1_04_integration_contracts.projection import find_projection, projected_fields
from app.p1_04_integration_contracts.schemas import IntegrationEnvelope, TypedRef
from app.p1_04_integration_contracts.senders import SenderRegistry, authorize_sender
from app.p1_04_integration_contracts.verification import (
    assert_not_expired,
    assert_payload_integrity,
    assert_transportable,
    envelope_metadata,
    is_withdrawal,
    latest_preparation_seq,
    load_stored_envelope,
    parse_envelope,
    utc_now,
    verify_inbox_message,
)

_WRITE_LOCK = threading.RLock()

FailHook = Callable[[], None]

# What a transport may raise for a retryable attempt; anything else is a bug.
TRANSIENT_DELIVERY_ERRORS = (DeliveryFailed, OSError, RuntimeError)


def seed_contract_registry(session: Session) -> None:
    for version, status in (
        (CONTRACT_VERSION, CONTRACT_ACTIVE),
        (CONTRACT_VERSION_RETIRED, CONTRACT_RETIRED),
    ):
        if session.get(ContractVersionRow, (CONTRACT_ID, version)) is None:
            session.add(
                ContractVersionRow(
                    contract_id=CONTRACT_ID,
                    version=version,
                    producer=PRODUCER_EVENT_APP,
                    consumer=CONSUMER_CALENDAR,
                    status=status,
                )
            )
    session.flush()


def set_contract_version_status(session: Session, version: str, status: str) -> None:
    session.get_one(ContractVersionRow, (CONTRACT_ID, version)).status = status
    session.flush()


def revoke_revision(
    session: Session, event_ref: TypedRef, revision_id: str, *, now: datetime | None = None
) -> None:
    """Withdraw one revision: undelivered, unprocessed and approved uses all stop.

    Its dates leave the Calendar at once and whatever the state of Knowledge:
    withdrawing a date must never depend on being allowed to propose one.
    """
    contour = resolve_contour(event_ref.tenant_id, event_ref.issuer)
    authorize_ref(contour, event_ref, slot="event_ref", path="event_ref")
    key = (event_ref.tenant_id, event_ref.issuer, event_ref.local_id, revision_id)
    moment = now or utc_now()
    if session.get(RevisionRevocationRow, key) is None:
        session.add(
            RevisionRevocationRow(
                tenant_id=event_ref.tenant_id,
                issuer=event_ref.issuer,
                event_local_id=event_ref.local_id,
                revision_id=revision_id,
                revoked_at=moment,
            )
        )
        session.flush()
        projection = _current_projection(session, event_ref)
        if projection is not None and projection.revision_id == revision_id:
            _invalidate_projection(
                session, projection, DATE_VALIDITY_REVOKED, note="revision_revoked", now=moment
            )


def _current_projection(session: Session, event_ref: TypedRef) -> CalendarProjectionRow | None:
    """Call only after a flushed write: the write lock makes this read current."""
    projection = find_projection(
        session,
        tenant_id=event_ref.tenant_id,
        issuer=event_ref.issuer,
        event_local_id=event_ref.local_id,
    )
    if projection is not None:
        session.refresh(projection)
    return projection


def _invalidate_projection(
    session: Session,
    projection: CalendarProjectionRow,
    validity: str,
    *,
    note: str,
    now: datetime,
) -> None:
    """Mark projected dates as no longer valid; dates and history stay stored."""
    projection.date_validity = validity
    projection.updated_at = now
    session.add(
        ProjectionHistoryRow(
            history_id=f"p1-04-hist-{uuid.uuid4().hex}",
            event_local_id=projection.event_local_id,
            revision_id=projection.revision_id,
            revision_seq=projection.revision_seq,
            envelope_id=projection.last_envelope_id,
            starts_at=projection.starts_at,
            ends_at=projection.ends_at,
            date_validity=validity,
            schedule_status=projection.schedule_status,
            revocation_status=projection.revocation_status,
            payload_sha256=projection.payload_sha256,
            note=note,
            created_at=now,
        )
    )
    session.flush()


def write_preparation_with_outbox(
    session: Session,
    envelope: IntegrationEnvelope,
    *,
    fail_after_preparation: FailHook | None = None,
    now: datetime | None = None,
) -> tuple[PreparationRow, OutboxRow]:
    """Atomic business write + outbox insert in ONE transaction.

    If ``fail_after_preparation`` raises, the caller must rollback — neither
    preparation nor outbox row is committed. The same transaction marks older
    projected dates SUPERSEDED, so they stop being valid before delivery.
    """
    with _WRITE_LOCK:
        moment = now or utc_now()
        authorize_envelope(envelope)
        assert_payload_integrity(envelope)
        parse_envelope(envelope.model_dump(mode="json"))
        metadata = envelope_metadata(envelope)

        existing_outbox = session.scalar(
            select(OutboxRow).where(OutboxRow.idempotency_key == envelope.idempotency_key)
        )
        if existing_outbox is not None:
            if existing_outbox.identity_sha256 != metadata["identity_sha256"]:
                raise IdempotencyConflict(
                    "same idempotency_key with a different contract, route, revision or payload"
                )
            return session.get_one(PreparationRow, existing_outbox.preparation_id), existing_outbox
        if session.get(OutboxRow, envelope.envelope_id) is not None:
            raise IdempotencyConflict("envelope_id already used with another idempotency_key")

        assert_transportable(session, envelope, now=moment)
        _resolve_knowledge(session, envelope)
        _assert_revision_unused(session, envelope)

        preparation_id = f"p1-04-prep-{envelope.envelope_id}"
        prep = PreparationRow(
            preparation_id=preparation_id,
            tenant_id=envelope.tenant_id,
            issuer=envelope.issuer,
            event_local_id=envelope.event_ref.local_id,
            organization_local_id=envelope.organization_ref.local_id,
            revision_id=envelope.revision_id,
            revision_seq=envelope.revision_seq,
            version=envelope.version,
            payload_json=canonical_json(envelope.payload.model_dump(mode="json")),
            payload_sha256=envelope.payload_sha256,
            synthetic_marker=SYNTHETIC_MARKER,
            is_synthetic=True,
            created_at=moment,
        )
        session.add(prep)
        session.flush()

        if fail_after_preparation is not None:
            fail_after_preparation()

        outbox = OutboxRow(
            **metadata,
            preparation_id=preparation_id,
            status=OUTBOX_PENDING,
            attempt_count=0,
            last_error=None,
            created_at=moment,
            updated_at=moment,
        )
        session.add(outbox)
        session.flush()

        projection = _current_projection(session, envelope.event_ref)
        if (
            projection is not None
            and projection.revision_seq < envelope.revision_seq
            and projection.date_validity == DATE_VALIDITY_ACTIVE
        ):
            _invalidate_projection(
                session,
                projection,
                DATE_VALIDITY_SUPERSEDED,
                note=f"superseded_by:{envelope.revision_id}",
                now=moment,
            )
        return prep, outbox


def _resolve_knowledge(
    session: Session, envelope: IntegrationEnvelope
) -> KnowledgeTemplateRow | None:
    """Knowledge backs proposed dates only; a withdrawal neither needs nor cites it."""
    if is_withdrawal(envelope.payload):
        return None
    ref = envelope.payload.knowledge_template_ref
    if ref is None:
        raise KnowledgeTemplateRejected("proposed dates require a Knowledge template")
    return resolve_template_ref(session, ref)


def _assert_revision_unused(session: Session, envelope: IntegrationEnvelope) -> None:
    prior = session.scalars(
        select(PreparationRow).where(
            PreparationRow.tenant_id == envelope.tenant_id,
            PreparationRow.issuer == envelope.issuer,
            PreparationRow.event_local_id == envelope.event_ref.local_id,
            or_(
                PreparationRow.revision_id == envelope.revision_id,
                PreparationRow.revision_seq == envelope.revision_seq,
            ),
        )
    ).first()
    if prior is not None:
        raise RevisionConflict(
            f"revision {envelope.revision_id!r}/seq {envelope.revision_seq} already exists; "
            "a revision is immutable, changed content needs a new one"
        )


def receive_envelope(
    session: Session,
    senders: SenderRegistry,
    credential: str,
    raw: dict[str, Any],
    *,
    now: datetime | None = None,
) -> InboxRow:
    """Consumer side: accept one message exactly as received from transport.

    Sender, contour and digest are checked before the database is touched, so an
    unauthorized message cannot quarantine anyone. Runs in its own transaction.
    """
    identity = senders.authenticate(credential)
    envelope = parse_envelope(raw)
    authorize_envelope(envelope)
    authorize_sender(identity, envelope)
    assert_payload_integrity(envelope)
    with _WRITE_LOCK:
        with inbox_transaction(session):
            inbox, conflict = _accept(session, envelope, now=now or utc_now())
        if conflict is not None:
            raise conflict
        return inbox


def _accept(
    session: Session, envelope: IntegrationEnvelope, *, now: datetime
) -> tuple[InboxRow, IdempotencyConflict | None]:
    """Store an authorized message, or quarantine the one it contradicts.

    A byte-identical duplicate returns the stored row. A replay of a known key
    with ANY difference marks the stored message CONFLICT, because the consumer
    can no longer tell which of the two is authentic. The conflict is returned,
    not raised: raising here would roll the quarantine back.
    """
    metadata = envelope_metadata(envelope)
    existing = session.scalar(
        select(InboxRow).where(InboxRow.idempotency_key == envelope.idempotency_key)
    )
    if existing is not None:
        if existing.envelope_sha256 == metadata["envelope_sha256"]:
            return existing, None
        stream = ("tenant_id", "issuer", "event_local_id")
        if any(getattr(existing, column) != metadata[column] for column in stream):
            raise IdempotencyConflict("idempotency_key belongs to another stream")
        existing.status = INBOX_CONFLICT
        existing.rejection_code = IdempotencyConflict.code
        session.flush()
        return existing, IdempotencyConflict(
            "replayed idempotency_key carries a different envelope"
        )

    assert_transportable(session, envelope, now=now)
    same_revision = session.scalar(
        select(InboxRow).where(
            InboxRow.tenant_id == envelope.tenant_id,
            InboxRow.issuer == envelope.issuer,
            InboxRow.event_local_id == envelope.event_ref.local_id,
            InboxRow.revision_id == envelope.revision_id,
        )
    )
    if same_revision is not None:
        raise RevisionConflict(
            f"revision {envelope.revision_id!r} was already received in another message"
        )
    inbox = InboxRow(
        **metadata,
        inbox_id=f"p1-04-inbox-{envelope.envelope_id}",
        status=INBOX_RECEIVED,
        rejection_code=None,
        created_at=now,
        processed_at=None,
    )
    session.add(inbox)
    session.flush()
    return inbox, None


def deliver_outbox_to_inbox(
    session: Session,
    envelope_id: str,
    *,
    fail_hook: FailHook | None = None,
    now: datetime | None = None,
) -> InboxRow | None:
    """Delivery stage only — does not process into projection.

    The relay reads Event App's own outbox, so it needs no sender credential.
    Runs in its own transaction; a failed attempt is recorded before it raises.
    """
    with _WRITE_LOCK:
        with inbox_transaction(session):
            inbox, failure = _deliver(
                session, envelope_id, fail_hook=fail_hook, now=now or utc_now()
            )
        if failure is not None:
            raise failure
        return inbox


def _deliver(
    session: Session, envelope_id: str, *, fail_hook: FailHook | None, now: datetime
) -> tuple[InboxRow | None, Exception | None]:
    outbox = session.get(OutboxRow, envelope_id)
    if outbox is None or outbox.status == OUTBOX_DEAD_LETTER:
        return None, None
    if outbox.status == OUTBOX_DELIVERED:
        # Idempotent redelivery lookup.
        return (
            session.scalar(select(InboxRow).where(InboxRow.envelope_id == envelope_id)),
            None,
        )

    outbox.attempt_count += 1
    outbox.updated_at = now

    if fail_hook is not None:
        try:
            fail_hook()
        except TRANSIENT_DELIVERY_ERRORS as exc:
            outbox.last_error = str(exc)
            if outbox.attempt_count >= RETRY_MAX_ATTEMPTS:
                outbox.status = OUTBOX_DEAD_LETTER
            return None, exc

    inbox = None
    failure: P104Error | None = None
    try:
        envelope = load_stored_envelope(outbox, label="outbox")
        authorize_envelope(envelope)
        inbox, failure = _accept(session, envelope, now=now)
    except P104Error as exc:
        failure = exc
    if failure is not None:
        # Not transient: retrying the same bytes can never succeed.
        outbox.status = OUTBOX_DEAD_LETTER
        outbox.last_error = failure.code
        return None, failure
    outbox.status = OUTBOX_DELIVERED
    outbox.last_error = None
    return inbox, None


def redeliver_pending_outbox(
    session: Session, *, now: datetime | None = None
) -> list[InboxRow]:
    """Retry all PENDING outbox rows (lost-message recovery)."""
    pending = session.scalars(
        select(OutboxRow.envelope_id).where(OutboxRow.status == OUTBOX_PENDING)
    ).all()
    delivered: list[InboxRow] = []
    for envelope_id in pending:
        inbox = deliver_outbox_to_inbox(session, envelope_id, now=now)
        if inbox is not None:
            delivered.append(inbox)
    return delivered


def process_inbox_to_projection(
    session: Session,
    inbox_id: str,
    *,
    now: datetime | None = None,
) -> CalendarProjectionRow | None:
    """Processing stage — ordered, verified, authorized envelopes only."""
    with _WRITE_LOCK:
        moment = now or utc_now()
        # A no-op write first: it takes the write lock, so no other connection can
        # quarantine, revoke or supersede between the checks and the apply.
        session.flush()
        session.execute(
            update(InboxRow)
            .where(InboxRow.inbox_id == inbox_id)
            .values(inbox_id=inbox_id)
            .execution_options(synchronize_session=False)
        )
        inbox = session.get(InboxRow, inbox_id, populate_existing=True)
        if inbox is None:
            return None
        if inbox.status == INBOX_PROCESSED:
            return find_projection(
                session,
                tenant_id=inbox.tenant_id,
                issuer=inbox.issuer,
                event_local_id=inbox.event_local_id,
            )
        if inbox.status != INBOX_RECEIVED:
            return None

        try:
            envelope = verify_inbox_message(session, inbox)
            assert_not_expired(envelope, now=moment)
            knowledge = _resolve_knowledge(session, envelope)
            existing = _current_projection(session, envelope.event_ref)
            if existing is not None and existing.revision_seq == envelope.revision_seq:
                raise RevisionConflict("this revision_seq is already projected")
        except P104Error as exc:
            inbox.status = INBOX_REJECTED
            inbox.rejection_code = exc.code
            session.flush()
            raise

        if existing is not None and envelope.revision_seq < existing.revision_seq:
            # Out-of-order stale revision — do NOT overwrite newer state.
            inbox.status = INBOX_STALE_IGNORED
            inbox.rejection_code = StaleRevisionIgnored.code
            inbox.processed_at = moment
            _append_history(
                session,
                envelope,
                validity=DATE_VALIDITY_SUPERSEDED,
                note="stale_revision_ignored",
                now=moment,
            )
            raise StaleRevisionIgnored(
                f"revision_seq={envelope.revision_seq} < current={existing.revision_seq}"
            )

        fields = projected_fields(envelope, knowledge)
        latest_seq = latest_preparation_seq(
            session,
            tenant_id=envelope.tenant_id,
            issuer=envelope.issuer,
            event_local_id=envelope.event_ref.local_id,
        )
        if fields["date_validity"] == DATE_VALIDITY_ACTIVE and latest_seq > envelope.revision_seq:
            fields["date_validity"] = DATE_VALIDITY_SUPERSEDED
        if existing is None:
            existing = CalendarProjectionRow(
                projection_id=f"p1-04-proj-{envelope.event_ref.local_id}",
                **fields,
                updated_at=moment,
            )
            session.add(existing)
        else:
            for column, value in fields.items():
                setattr(existing, column, value)
            existing.updated_at = moment
        inbox.status = INBOX_PROCESSED
        inbox.processed_at = moment
        _append_history(
            session, envelope, validity=fields["date_validity"], note="applied", now=moment
        )
        return existing


def _append_history(
    session: Session,
    envelope: IntegrationEnvelope,
    *,
    validity: str,
    note: str,
    now: datetime,
) -> None:
    dates = projected_fields(envelope, None)
    session.add(
        ProjectionHistoryRow(
            history_id=f"p1-04-hist-{uuid.uuid4().hex}",
            event_local_id=envelope.event_ref.local_id,
            revision_id=envelope.revision_id,
            revision_seq=envelope.revision_seq,
            envelope_id=envelope.envelope_id,
            starts_at=dates["starts_at"],
            ends_at=dates["ends_at"],
            date_validity=validity,
            schedule_status=envelope.payload.schedule_status,
            revocation_status=envelope.payload.revocation_status,
            payload_sha256=envelope.payload_sha256,
            note=note,
            created_at=now,
        )
    )
    session.flush()


def get_inbox_by_envelope(session: Session, envelope_id: str) -> InboxRow:
    inbox = session.scalar(select(InboxRow).where(InboxRow.envelope_id == envelope_id))
    if inbox is None:
        raise EnvelopeNotFound(f"envelope {envelope_id!r} was not delivered")
    return inbox


def count_preparations(session: Session) -> int:
    return len(session.scalars(select(PreparationRow)).all())


def count_outbox(session: Session, *, status: str | None = None) -> int:
    stmt = select(OutboxRow)
    if status is not None:
        stmt = stmt.where(OutboxRow.status == status)
    return len(session.scalars(stmt).all())


def count_inbox(session: Session, *, status: str | None = None) -> int:
    stmt = select(InboxRow)
    if status is not None:
        stmt = stmt.where(InboxRow.status == status)
    return len(session.scalars(stmt).all())


def count_confirmations(session: Session) -> int:
    return len(session.scalars(select(HumanConfirmationRow)).all())


def abort_outbox_write() -> None:
    """Injectable failure used by atomicity tests."""
    raise OutboxWriteAborted("injected failure during outbox write")
