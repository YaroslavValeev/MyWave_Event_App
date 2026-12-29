"""P1-04: outbox/inbox delivery, idempotency, ordering, conflict, atomicity."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.p1_04_integration_contracts.constants import (
    INBOX_PROCESSED,
    INBOX_RECEIVED,
    INBOX_STALE_IGNORED,
    OUTBOX_DELIVERED,
    OUTBOX_PENDING,
    SCHEDULE_RESCHEDULED,
    SCHEDULE_REVOKED,
    SYNTHETIC_EVENT_ID,
)
from app.p1_04_integration_contracts.db import create_p1_04_engine, init_p1_04_db, make_session_factory
from app.p1_04_integration_contracts.errors import (
    ForeignIssuerDenied,
    ForeignTenantDenied,
    IdempotencyConflict,
    OutboxWriteAborted,
    StaleRevisionIgnored,
)
from app.p1_04_integration_contracts.fixtures import make_envelope, make_payload, prepare_session
from app.p1_04_integration_contracts.hashing import sha256_canonical
from app.p1_04_integration_contracts.models import (
    CalendarProjectionRow,
    InboxRow,
    OutboxRow,
    PreparationRow,
    ProjectionHistoryRow,
)
from app.p1_04_integration_contracts.projection import get_projection, list_projection_history
from app.p1_04_integration_contracts.store import (
    abort_outbox_write,
    count_inbox,
    count_outbox,
    count_preparations,
    deliver_outbox_to_inbox,
    process_inbox_to_projection,
    redeliver_pending_outbox,
    write_preparation_with_outbox,
)


def _session():
    engine = create_p1_04_engine()
    init_p1_04_db(engine)
    factory = make_session_factory(engine)
    session = factory()
    prepare_session(session)
    session.commit()
    return engine, session


def test_atomic_write_and_happy_path_projection():
    engine, session = _session()
    env = make_envelope(envelope_id="p1-04-env-happy")
    prep, outbox = write_preparation_with_outbox(session, env)
    session.commit()
    assert prep.event_local_id == SYNTHETIC_EVENT_ID
    assert outbox.status == OUTBOX_PENDING

    inbox = deliver_outbox_to_inbox(session, env.envelope_id)
    session.commit()
    assert inbox is not None
    assert inbox.status == INBOX_RECEIVED
    assert session.get(OutboxRow, env.envelope_id).status == OUTBOX_DELIVERED

    projection = process_inbox_to_projection(session, inbox.inbox_id)
    session.commit()
    assert projection is not None
    assert projection.revision_seq == 1
    assert projection.schedule_status == "SCHEDULED"
    assert get_projection(session, SYNTHETIC_EVENT_ID).payload_sha256 == env.payload_sha256
    engine.dispose()


def test_duplicate_delivery_same_idempotency_and_sha_is_noop():
    engine, session = _session()
    env = make_envelope(envelope_id="p1-04-env-dup", idempotency_key="p1-04-idem-dup-001")
    write_preparation_with_outbox(session, env)
    session.commit()
    inbox1 = deliver_outbox_to_inbox(session, env.envelope_id)
    session.commit()
    process_inbox_to_projection(session, inbox1.inbox_id)
    session.commit()

    # Second write with same key + same payload → idempotent return.
    prep2, outbox2 = write_preparation_with_outbox(session, env)
    session.commit()
    assert outbox2.envelope_id == env.envelope_id
    assert count_preparations(session) == 1
    assert count_outbox(session) == 1

    inbox2 = deliver_outbox_to_inbox(session, env.envelope_id)
    session.commit()
    assert inbox2.inbox_id == inbox1.inbox_id
    assert count_inbox(session) == 1

    process_inbox_to_projection(session, inbox2.inbox_id)
    session.commit()
    rows = session.scalars(select(CalendarProjectionRow)).all()
    assert len(rows) == 1
    engine.dispose()


def test_lost_message_redelivery_without_duplicate_side_effects():
    engine, session = _session()
    env = make_envelope(envelope_id="p1-04-env-lost", idempotency_key="p1-04-idem-lost-001")
    write_preparation_with_outbox(session, env)
    session.commit()

    # Simulate lost delivery: outbox stays PENDING, no inbox yet.
    assert count_outbox(session, status=OUTBOX_PENDING) == 1
    assert count_inbox(session) == 0

    delivered = redeliver_pending_outbox(session)
    session.commit()
    assert len(delivered) == 1
    process_inbox_to_projection(session, delivered[0].inbox_id)
    session.commit()

    # Redeliver again — still single projection.
    redeliver_pending_outbox(session)
    session.commit()
    assert count_inbox(session) == 1
    assert len(session.scalars(select(CalendarProjectionRow)).all()) == 1
    engine.dispose()


def test_out_of_order_stale_revision_does_not_overwrite():
    engine, session = _session()
    env2 = make_envelope(
        envelope_id="p1-04-env-rev2",
        revision_seq=2,
        idempotency_key="p1-04-idem-rev2",
        payload=make_payload(starts_at="2027-07-01T09:00:00+03:00", ends_at="2027-07-02T20:00:00+03:00"),
    )
    write_preparation_with_outbox(session, env2)
    session.commit()
    inbox2 = deliver_outbox_to_inbox(session, env2.envelope_id)
    session.commit()
    process_inbox_to_projection(session, inbox2.inbox_id)
    session.commit()
    assert get_projection(session, SYNTHETIC_EVENT_ID).revision_seq == 2
    starts_after_rev2 = get_projection(session, SYNTHETIC_EVENT_ID).starts_at

    env1 = make_envelope(
        envelope_id="p1-04-env-rev1",
        revision_seq=1,
        idempotency_key="p1-04-idem-rev1",
        payload=make_payload(starts_at="2027-06-26T09:00:00+03:00", ends_at="2027-06-27T20:00:00+03:00"),
    )
    write_preparation_with_outbox(session, env1)
    session.commit()
    inbox1 = deliver_outbox_to_inbox(session, env1.envelope_id)
    session.commit()
    with pytest.raises(StaleRevisionIgnored):
        process_inbox_to_projection(session, inbox1.inbox_id)
    session.commit()

    proj = get_projection(session, SYNTHETIC_EVENT_ID)
    assert proj.revision_seq == 2
    assert proj.starts_at == starts_after_rev2
    history = list_projection_history(session, SYNTHETIC_EVENT_ID)
    assert any(h.note == "stale_revision_ignored" for h in history)
    assert session.get(InboxRow, inbox1.inbox_id).status == INBOX_STALE_IGNORED
    engine.dispose()


def test_payload_conflict_same_idempotency_different_sha():
    engine, session = _session()
    env_a = make_envelope(
        envelope_id="p1-04-env-conflict-a",
        idempotency_key="p1-04-idem-conflict-001",
        payload=make_payload(region="moscow"),
    )
    write_preparation_with_outbox(session, env_a)
    session.commit()
    before = count_preparations(session)

    env_b = make_envelope(
        envelope_id="p1-04-env-conflict-b",
        idempotency_key="p1-04-idem-conflict-001",
        payload=make_payload(region="kazan"),
    )
    # Ensure SHAs differ
    assert env_a.payload_sha256 != env_b.payload_sha256
    with pytest.raises(IdempotencyConflict):
        write_preparation_with_outbox(session, env_b)
    session.rollback()
    assert count_preparations(session) == before
    engine.dispose()


def test_foreign_tenant_and_issuer_rejected_before_inbox():
    engine, session = _session()
    env_tenant = make_envelope(
        envelope_id="p1-04-env-ft",
        tenant_id="m02-test-tenant-b",
        issuer="m02-test-issuer-a",
        idempotency_key="p1-04-idem-ft-001",
    )
    with pytest.raises(ForeignTenantDenied):
        write_preparation_with_outbox(session, env_tenant)
    session.rollback()

    env_issuer = make_envelope(
        envelope_id="p1-04-env-fi",
        tenant_id="m02-test-tenant-a",
        issuer="m02-test-issuer-b",
        idempotency_key="p1-04-idem-fi-001",
    )
    with pytest.raises(ForeignIssuerDenied):
        write_preparation_with_outbox(session, env_issuer)
    session.rollback()
    assert count_preparations(session) == 0
    assert count_inbox(session) == 0
    engine.dispose()


def test_atomicity_failure_rolls_back_preparation_and_outbox():
    engine, session = _session()
    env = make_envelope(envelope_id="p1-04-env-atomic", idempotency_key="p1-04-idem-atomic-001")
    with pytest.raises(OutboxWriteAborted):
        write_preparation_with_outbox(
            session,
            env,
            fail_after_preparation=abort_outbox_write,
        )
    session.rollback()
    assert count_preparations(session) == 0
    assert count_outbox(session) == 0
    assert session.scalars(select(PreparationRow)).all() == []
    assert session.scalars(select(OutboxRow)).all() == []
    engine.dispose()


def test_revocation_and_reschedule_preserve_history():
    engine, session = _session()
    env1 = make_envelope(envelope_id="p1-04-env-r1", revision_seq=1, idempotency_key="p1-04-idem-r1")
    write_preparation_with_outbox(session, env1)
    session.commit()
    inbox = deliver_outbox_to_inbox(session, env1.envelope_id)
    session.commit()
    process_inbox_to_projection(session, inbox.inbox_id)
    session.commit()

    env2 = make_envelope(
        envelope_id="p1-04-env-r2",
        revision_seq=2,
        idempotency_key="p1-04-idem-r2",
        payload=make_payload(
            schedule_status=SCHEDULE_RESCHEDULED,
            starts_at="2027-08-01T09:00:00+03:00",
            ends_at="2027-08-02T20:00:00+03:00",
        ),
    )
    write_preparation_with_outbox(session, env2)
    session.commit()
    inbox2 = deliver_outbox_to_inbox(session, env2.envelope_id)
    session.commit()
    process_inbox_to_projection(session, inbox2.inbox_id)
    session.commit()
    assert get_projection(session, SYNTHETIC_EVENT_ID).schedule_status == SCHEDULE_RESCHEDULED

    env3 = make_envelope(
        envelope_id="p1-04-env-r3",
        revision_seq=3,
        idempotency_key="p1-04-idem-r3",
        payload=make_payload(
            schedule_status=SCHEDULE_REVOKED,
            revocation_status="REVOKED",
        ),
    )
    write_preparation_with_outbox(session, env3)
    session.commit()
    inbox3 = deliver_outbox_to_inbox(session, env3.envelope_id)
    session.commit()
    process_inbox_to_projection(session, inbox3.inbox_id)
    session.commit()

    proj = get_projection(session, SYNTHETIC_EVENT_ID)
    assert proj.schedule_status == SCHEDULE_REVOKED
    assert proj.revocation_status == "REVOKED"
    history = list_projection_history(session, SYNTHETIC_EVENT_ID)
    assert len(history) >= 3
    assert {h.schedule_status for h in history} >= {
        "SCHEDULED",
        SCHEDULE_RESCHEDULED,
        SCHEDULE_REVOKED,
    }
    # History rows remain (audit preserved).
    assert len(session.scalars(select(ProjectionHistoryRow)).all()) >= 3
    engine.dispose()


def test_delivery_failure_keeps_pending_for_retry():
    engine, session = _session()
    env = make_envelope(envelope_id="p1-04-env-retry", idempotency_key="p1-04-idem-retry-001")
    write_preparation_with_outbox(session, env)
    session.commit()

    def boom():
        raise RuntimeError("transient delivery failure")

    with pytest.raises(RuntimeError):
        deliver_outbox_to_inbox(session, env.envelope_id, fail_hook=boom)
    session.commit()
    outbox = session.get(OutboxRow, env.envelope_id)
    assert outbox.status == OUTBOX_PENDING
    assert outbox.attempt_count == 1
    assert count_inbox(session) == 0

    inbox = deliver_outbox_to_inbox(session, env.envelope_id)
    session.commit()
    assert inbox is not None
    assert inbox.status == INBOX_RECEIVED
    engine.dispose()
