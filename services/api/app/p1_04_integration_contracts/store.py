"""Atomic preparation+outbox write, delivery, and inbox→projection processing."""

from __future__ import annotations

import json
import threading
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.p1_04_integration_contracts.constants import (
    ALLOWED_ISSUERS,
    ALLOWED_TENANT_IDS,
    CONFIRMATION_MODE_SIMULATED,
    INBOX_CONFLICT,
    INBOX_PROCESSED,
    INBOX_RECEIVED,
    INBOX_REJECTED,
    OUTBOX_DEAD_LETTER,
    OUTBOX_DELIVERED,
    OUTBOX_PENDING,
    RETRY_MAX_ATTEMPTS,
    SYNTHETIC_EVENT_ID,
    SYNTHETIC_MARKER,
    VERIFICATION_VERIFIED,
)
from app.p1_04_integration_contracts.errors import (
    ForeignIssuerDenied,
    ForeignTenantDenied,
    IdempotencyConflict,
    OutboxWriteAborted,
    StaleRevisionIgnored,
)
from app.p1_04_integration_contracts.hashing import sha256_canonical
from app.p1_04_integration_contracts.knowledge import resolve_template_ref
from app.p1_04_integration_contracts.models import (
    CalendarProjectionRow,
    HumanConfirmationRow,
    InboxRow,
    OutboxRow,
    PreparationRow,
    ProjectionHistoryRow,
)
from app.p1_04_integration_contracts.passport import envelope_validator
from app.p1_04_integration_contracts.schemas import (
    HumanConfirmation,
    IntegrationEnvelope,
    reject_historical_m02_id,
)

_WRITE_LOCK = threading.RLock()

FailHook = Callable[[], None]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _assert_authz(tenant_id: str, issuer: str) -> None:
    if tenant_id not in ALLOWED_TENANT_IDS:
        raise ForeignTenantDenied(f"foreign tenant_id={tenant_id!r} rejected")
    if issuer not in ALLOWED_ISSUERS:
        raise ForeignIssuerDenied(f"foreign issuer={issuer!r} rejected")


def write_preparation_with_outbox(
    session: Session,
    envelope: IntegrationEnvelope,
    *,
    fail_after_preparation: FailHook | None = None,
) -> tuple[PreparationRow, OutboxRow]:
    """Atomic business write + outbox insert in ONE transaction.

    If ``fail_after_preparation`` raises, the caller must rollback — neither
    preparation nor outbox row is committed.
    """
    with _WRITE_LOCK:
        reject_historical_m02_id(envelope.event_ref.local_id, label="event_ref.local_id")
        _assert_authz(envelope.tenant_id, envelope.issuer)

        payload_dict = envelope.payload.model_dump(mode="json")
        expected_sha = sha256_canonical(payload_dict)
        if envelope.payload_sha256 != expected_sha:
            # Recompute and require match for integrity.
            raise ValueError(
                f"payload_sha256 mismatch: envelope={envelope.payload_sha256} "
                f"canonical={expected_sha}"
            )

        # JSON Schema validation (Draft202012) before persist.
        envelope_validator().validate(envelope.model_dump(mode="json"))

        existing_outbox = session.scalar(
            select(OutboxRow).where(OutboxRow.idempotency_key == envelope.idempotency_key)
        )
        if existing_outbox is not None:
            if existing_outbox.payload_sha256 != envelope.payload_sha256:
                raise IdempotencyConflict(
                    "same idempotency_key with different payload SHA-256"
                )
            prep = session.get(PreparationRow, existing_outbox.preparation_id)
            assert prep is not None
            return prep, existing_outbox

        preparation_id = f"p1-04-prep-{envelope.envelope_id}"
        now = _now()
        prep = PreparationRow(
            preparation_id=preparation_id,
            tenant_id=envelope.tenant_id,
            issuer=envelope.issuer,
            event_local_id=envelope.event_ref.local_id,
            organization_local_id=envelope.organization_ref.local_id,
            revision_id=envelope.revision_id,
            revision_seq=envelope.revision_seq,
            version=envelope.version,
            payload_json=json.dumps(payload_dict, separators=(",", ":"), sort_keys=True),
            payload_sha256=envelope.payload_sha256,
            synthetic_marker=SYNTHETIC_MARKER,
            is_synthetic=True,
            created_at=now,
        )
        session.add(prep)
        session.flush()

        if fail_after_preparation is not None:
            fail_after_preparation()

        outbox = OutboxRow(
            envelope_id=envelope.envelope_id,
            preparation_id=preparation_id,
            tenant_id=envelope.tenant_id,
            issuer=envelope.issuer,
            event_local_id=envelope.event_ref.local_id,
            revision_seq=envelope.revision_seq,
            idempotency_key=envelope.idempotency_key,
            correlation_id=envelope.correlation_id,
            payload_sha256=envelope.payload_sha256,
            envelope_json=json.dumps(
                envelope.model_dump(mode="json"), separators=(",", ":"), sort_keys=True
            ),
            status=OUTBOX_PENDING,
            attempt_count=0,
            last_error=None,
            created_at=now,
            updated_at=now,
        )
        session.add(outbox)
        session.flush()
        return prep, outbox


def deliver_outbox_to_inbox(
    session: Session,
    envelope_id: str,
    *,
    fail_hook: FailHook | None = None,
) -> InboxRow | None:
    """Delivery stage only — does not process into projection."""
    with _WRITE_LOCK:
        outbox = session.get(OutboxRow, envelope_id)
        if outbox is None:
            return None

        if outbox.status == OUTBOX_DELIVERED:
            # Idempotent redelivery lookup.
            existing = session.scalar(
                select(InboxRow).where(InboxRow.envelope_id == envelope_id)
            )
            return existing

        if outbox.status == OUTBOX_DEAD_LETTER:
            return None

        outbox.attempt_count += 1
        outbox.updated_at = _now()

        if fail_hook is not None:
            try:
                fail_hook()
            except Exception as exc:
                outbox.last_error = str(exc)
                if outbox.attempt_count >= RETRY_MAX_ATTEMPTS:
                    outbox.status = OUTBOX_DEAD_LETTER
                session.flush()
                raise

        # Authz again before inbox write.
        try:
            _assert_authz(outbox.tenant_id, outbox.issuer)
        except (ForeignTenantDenied, ForeignIssuerDenied):
            outbox.status = OUTBOX_DEAD_LETTER
            outbox.last_error = "authz_denied"
            session.flush()
            raise

        existing = session.scalar(
            select(InboxRow).where(InboxRow.idempotency_key == outbox.idempotency_key)
        )
        if existing is not None:
            if existing.payload_sha256 != outbox.payload_sha256:
                existing.status = INBOX_CONFLICT
                session.flush()
                raise IdempotencyConflict(
                    "same idempotency_key with different payload SHA-256"
                )
            outbox.status = OUTBOX_DELIVERED
            outbox.last_error = None
            session.flush()
            return existing

        inbox = InboxRow(
            inbox_id=f"p1-04-inbox-{envelope_id}",
            envelope_id=envelope_id,
            tenant_id=outbox.tenant_id,
            issuer=outbox.issuer,
            event_local_id=outbox.event_local_id,
            revision_seq=outbox.revision_seq,
            idempotency_key=outbox.idempotency_key,
            payload_sha256=outbox.payload_sha256,
            envelope_json=outbox.envelope_json,
            status=INBOX_RECEIVED,
            created_at=_now(),
            processed_at=None,
        )
        session.add(inbox)
        outbox.status = OUTBOX_DELIVERED
        outbox.last_error = None
        session.flush()
        return inbox


def redeliver_pending_outbox(session: Session) -> list[InboxRow]:
    """Retry all PENDING outbox rows (lost-message recovery)."""
    pending = session.scalars(
        select(OutboxRow).where(OutboxRow.status == OUTBOX_PENDING)
    ).all()
    delivered: list[InboxRow] = []
    for row in pending:
        inbox = deliver_outbox_to_inbox(session, row.envelope_id)
        if inbox is not None:
            delivered.append(inbox)
    return delivered


def process_inbox_to_projection(
    session: Session,
    inbox_id: str,
) -> CalendarProjectionRow | None:
    """Processing stage — ordered, verified, authorized envelopes only."""
    with _WRITE_LOCK:
        inbox = session.get(InboxRow, inbox_id)
        if inbox is None:
            return None

        if inbox.status == INBOX_PROCESSED:
            return session.scalar(
                select(CalendarProjectionRow).where(
                    CalendarProjectionRow.event_local_id == inbox.event_local_id
                )
            )

        if inbox.status in {INBOX_CONFLICT, INBOX_REJECTED}:
            return None

        try:
            _assert_authz(inbox.tenant_id, inbox.issuer)
        except (ForeignTenantDenied, ForeignIssuerDenied):
            inbox.status = INBOX_REJECTED
            session.flush()
            raise

        raw = json.loads(inbox.envelope_json)
        envelope = IntegrationEnvelope.model_validate(raw)
        envelope_validator().validate(envelope.model_dump(mode="json"))
        reject_historical_m02_id(envelope.event_ref.local_id)

        # Knowledge resolution when template ref present (VERIFIED required).
        knowledge_template_id = None
        knowledge_version_sha = None
        knowledge_verification_status = None
        if envelope.payload.knowledge_template_ref is not None:
            krow = resolve_template_ref(
                session,
                envelope.payload.knowledge_template_ref,
                require_verified=True,
            )
            knowledge_template_id = krow.template_id
            knowledge_version_sha = krow.version_sha
            knowledge_verification_status = krow.verification_status
            if knowledge_verification_status != VERIFICATION_VERIFIED:
                inbox.status = INBOX_REJECTED
                session.flush()
                raise AssertionError("invariant: require_verified must yield VERIFIED")

        existing = session.scalar(
            select(CalendarProjectionRow).where(
                CalendarProjectionRow.event_local_id == envelope.event_ref.local_id
            )
        )

        now = _now()
        payload = envelope.payload

        if existing is not None and envelope.revision_seq < existing.revision_seq:
            # Out-of-order stale revision — do NOT overwrite newer state.
            inbox.status = INBOX_PROCESSED
            inbox.processed_at = now
            session.add(
                ProjectionHistoryRow(
                    history_id=f"p1-04-hist-stale-{uuid.uuid4().hex[:12]}",
                    event_local_id=envelope.event_ref.local_id,
                    revision_seq=envelope.revision_seq,
                    envelope_id=envelope.envelope_id,
                    schedule_status=payload.schedule_status,
                    revocation_status=payload.revocation_status,
                    payload_sha256=envelope.payload_sha256,
                    note="stale_revision_ignored",
                    created_at=now,
                )
            )
            session.flush()
            raise StaleRevisionIgnored(
                f"revision_seq={envelope.revision_seq} < current={existing.revision_seq}"
            )

        # Idempotent same key + same sha already handled at outbox/inbox level;
        # same revision_seq + same sha → no-op update of metadata only.
        if (
            existing is not None
            and existing.revision_seq == envelope.revision_seq
            and existing.payload_sha256 == envelope.payload_sha256
        ):
            inbox.status = INBOX_PROCESSED
            inbox.processed_at = now
            session.flush()
            return existing

        starts = _iso(payload.starts_at)
        ends = _iso(payload.ends_at)
        reg = (
            _iso(payload.registration_deadline)
            if payload.registration_deadline is not None
            else None
        )

        if existing is None:
            projection = CalendarProjectionRow(
                projection_id=f"p1-04-proj-{SYNTHETIC_EVENT_ID}",
                event_local_id=envelope.event_ref.local_id,
                tenant_id=envelope.tenant_id,
                issuer=envelope.issuer,
                organization_local_id=envelope.organization_ref.local_id,
                revision_id=envelope.revision_id,
                revision_seq=envelope.revision_seq,
                version=envelope.version,
                schedule_status=payload.schedule_status,
                revocation_status=payload.revocation_status,
                starts_at=starts,
                ends_at=ends,
                registration_deadline=reg,
                event_level=payload.event_level,
                discipline=payload.discipline,
                region=payload.region,
                event_type=payload.event_type,
                knowledge_template_id=knowledge_template_id,
                knowledge_version_sha=knowledge_version_sha,
                knowledge_verification_status=knowledge_verification_status,
                payload_sha256=envelope.payload_sha256,
                last_envelope_id=envelope.envelope_id,
                updated_at=now,
            )
            session.add(projection)
        else:
            existing.revision_id = envelope.revision_id
            existing.revision_seq = envelope.revision_seq
            existing.version = envelope.version
            existing.schedule_status = payload.schedule_status
            existing.revocation_status = payload.revocation_status
            existing.starts_at = starts
            existing.ends_at = ends
            existing.registration_deadline = reg
            existing.event_level = payload.event_level
            existing.discipline = payload.discipline
            existing.region = payload.region
            existing.event_type = payload.event_type
            existing.knowledge_template_id = knowledge_template_id
            existing.knowledge_version_sha = knowledge_version_sha
            existing.knowledge_verification_status = knowledge_verification_status
            existing.payload_sha256 = envelope.payload_sha256
            existing.last_envelope_id = envelope.envelope_id
            existing.updated_at = now
            projection = existing

        session.add(
            ProjectionHistoryRow(
                history_id=f"p1-04-hist-{uuid.uuid4().hex[:12]}",
                event_local_id=envelope.event_ref.local_id,
                revision_seq=envelope.revision_seq,
                envelope_id=envelope.envelope_id,
                schedule_status=payload.schedule_status,
                revocation_status=payload.revocation_status,
                payload_sha256=envelope.payload_sha256,
                note="applied",
                created_at=now,
            )
        )
        inbox.status = INBOX_PROCESSED
        inbox.processed_at = now
        session.flush()
        return projection


def record_simulated_confirmation(
    session: Session,
    confirmation: HumanConfirmation,
) -> HumanConfirmationRow:
    """Human confirmation stage — independent of delivery and processing."""
    if confirmation.confirmation_mode != CONFIRMATION_MODE_SIMULATED:
        raise ValueError("only SIMULATED confirmation allowed in P1-04")
    row = HumanConfirmationRow(
        confirmation_id=confirmation.confirmation_id,
        envelope_id=confirmation.envelope_id,
        confirmation_mode=confirmation.confirmation_mode,
        confirmed=confirmation.confirmed,
        confirmed_at=confirmation.confirmed_at,
        synthetic_marker=SYNTHETIC_MARKER,
        is_synthetic=True,
    )
    session.add(row)
    session.flush()
    return row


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
