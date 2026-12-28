"""P1-04: idempotency identity, metadata re-verification, TTL, version, revocation."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from jsonschema.exceptions import ValidationError as JsonSchemaValidationError
from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.p1_04_integration_contracts.constants import (
    CONTRACT_REVOKED,
    CONTRACT_RETIRED,
    CONTRACT_VERSION,
    CONTRACT_VERSION_RETIRED,
    INBOX_CONFLICT,
    INBOX_REJECTED,
    OUTBOX_DEAD_LETTER,
    SYNTHETIC_EVENT_ID,
)
from app.p1_04_integration_contracts.db import create_p1_04_engine
from app.p1_04_integration_contracts.eligibility import assert_revision_eligible
from app.p1_04_integration_contracts.errors import (
    ContractVersionInactive,
    EnvelopeExpired,
    EnvelopeRejected,
    EnvelopeTampered,
    IdempotencyConflict,
    RevisionConflict,
    RevisionNotEligible,
    RevisionNotProcessed,
    RevisionRevoked,
    RevisionSuperseded,
    RoutingDenied,
)
from app.p1_04_integration_contracts.fixtures import (
    event_ref,
    issue_sender,
    make_envelope,
    make_payload,
    open_prepared_session,
)
from app.p1_04_integration_contracts.models import (
    CalendarProjectionRow,
    InboxRow,
    OutboxRow,
    PreparationRow,
)
from app.p1_04_integration_contracts.passport import projection_validator
from app.p1_04_integration_contracts.projection import get_projection, projection_as_dict
from app.p1_04_integration_contracts.schemas import (
    CalendarProjectionView,
    IntegrationEnvelope,
)
from app.p1_04_integration_contracts.senders import SenderRegistry
from app.p1_04_integration_contracts.store import (
    count_inbox,
    count_outbox,
    count_preparations,
    deliver_outbox_to_inbox,
    process_inbox_to_projection,
    receive_envelope,
    revoke_revision,
    set_contract_version_status,
    write_preparation_with_outbox,
)
from app.p1_04_integration_contracts.verification import envelope_metadata

LATER = datetime.now(timezone.utc) + timedelta(days=30)


@pytest.fixture()
def session():
    engine = create_p1_04_engine()
    sess = open_prepared_session(engine)
    yield sess
    sess.close()
    engine.dispose()


def _write(session, envelope):
    result = write_preparation_with_outbox(session, envelope)
    session.commit()
    return result


def _deliver(session, envelope) -> InboxRow:
    _write(session, envelope)
    inbox = deliver_outbox_to_inbox(session, envelope.envelope_id)
    session.commit()
    return inbox


def _receive(session, message, *, senders=None, credential=None) -> InboxRow:
    if senders is None:
        senders = SenderRegistry()
        credential = issue_sender(senders)
    raw = message if isinstance(message, dict) else message.model_dump(mode="json")
    return receive_envelope(session, senders, credential, raw)


def _assert_never_projected(session, inbox, error, **kwargs):
    with pytest.raises(error):
        process_inbox_to_projection(session, inbox.inbox_id, **kwargs)
    session.commit()
    assert inbox.status == INBOX_REJECTED
    assert inbox.rejection_code == error.code
    # Terminal: a second attempt is a no-op, never a late apply.
    assert process_inbox_to_projection(session, inbox.inbox_id) is None
    assert session.scalars(select(CalendarProjectionRow)).all() == []


# --- idempotency identity ---------------------------------------------------


@pytest.mark.parametrize(
    "changes",
    [
        {"revision_id": "p1-04-rev-other"},
        {"revision_seq": 2, "revision_id": "p1-04-rev-0001", "version": "v1"},
        {"consumer": "knowledge"},
        {"contract_version": CONTRACT_VERSION_RETIRED},
        {"version": "v-other"},
    ],
    ids=["revision_id", "revision_seq", "consumer", "contract_version", "version"],
)
def test_same_key_and_payload_with_other_identity_conflicts(session, changes):
    key = "p1-04-idem-identity"
    first = make_envelope(idempotency_key=key)
    _write(session, first)
    second = make_envelope(envelope_id="p1-04-env-002", idempotency_key=key, **changes)
    assert second.payload_sha256 == first.payload_sha256
    with pytest.raises(IdempotencyConflict):
        write_preparation_with_outbox(session, second)
    session.rollback()
    assert (count_preparations(session), count_outbox(session)) == (1, 1)


def test_other_contract_id_is_not_representable():
    raw = make_envelope().model_dump(mode="json")
    raw["contract_id"] = "p1-04-other-contract"
    with pytest.raises(ValidationError):
        IntegrationEnvelope.model_validate(raw)


def test_same_identity_retry_returns_the_prior_result(session):
    first = make_envelope(idempotency_key="p1-04-idem-retry")
    prep, outbox = _write(session, first)
    retry = make_envelope(
        envelope_id="p1-04-env-retry",
        idempotency_key="p1-04-idem-retry",
        deadline=first.deadline + timedelta(days=1),
    )
    prep2, outbox2 = _write(session, retry)
    assert (prep2, outbox2) == (prep, outbox)
    assert count_outbox(session) == 1


def test_envelope_id_reuse_with_another_key_conflicts(session):
    _write(session, make_envelope())
    with pytest.raises(IdempotencyConflict):
        write_preparation_with_outbox(
            session, make_envelope(revision_seq=2, idempotency_key="p1-04-idem-second")
        )


# --- a revision is immutable ------------------------------------------------


def test_same_revision_id_with_different_content_is_refused(session):
    _write(session, make_envelope(revision_id="p1-04-rev-fixed"))
    changed = make_envelope(
        envelope_id="p1-04-env-002",
        revision_seq=2,
        revision_id="p1-04-rev-fixed",
        payload=make_payload(region="kazan"),
    )
    with pytest.raises(RevisionConflict):
        write_preparation_with_outbox(session, changed)
    assert count_preparations(session) == 1


def test_same_revision_seq_with_different_content_is_refused(session):
    _write(session, make_envelope())
    with pytest.raises(RevisionConflict):
        write_preparation_with_outbox(
            session,
            make_envelope(
                envelope_id="p1-04-env-002",
                revision_id="p1-04-rev-other",
                payload=make_payload(region="kazan"),
            ),
        )


def test_revision_uniqueness_is_a_db_constraint(session):
    prep, _outbox = _write(session, make_envelope())
    columns = {c.name: getattr(prep, c.name) for c in PreparationRow.__table__.columns}
    columns.update(preparation_id="p1-04-prep-raw", revision_seq=99)
    session.add(PreparationRow(**columns))
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()


def test_consumer_refuses_second_message_for_a_known_revision(session):
    inbox = _deliver(session, make_envelope(revision_id="p1-04-rev-fixed"))
    forged = make_envelope(
        envelope_id="p1-04-env-forged",
        revision_id="p1-04-rev-fixed",
        payload=make_payload(region="kazan"),
    )
    with pytest.raises(RevisionConflict):
        _receive(session, forged)
    session.commit()
    assert count_inbox(session) == 1
    assert inbox.status == "RECEIVED"


# --- consumer-side duplicates -----------------------------------------------


def test_exact_duplicate_message_is_a_noop(session):
    envelope = make_envelope()
    inbox = _deliver(session, envelope)
    process_inbox_to_projection(session, inbox.inbox_id)
    session.commit()
    again = _receive(session, envelope)
    assert again is inbox
    assert again.status == "PROCESSED"
    assert count_inbox(session) == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"payload": make_payload(region="kazan")},
        {"revision_id": "p1-04-rev-other"},
        {"consumer": "knowledge"},
        {"correlation_id": "p1-04-corr-other"},
        {"deadline": LATER},
    ],
    ids=["payload", "revision_id", "consumer", "correlation_id", "deadline"],
)
def test_conflicting_replay_marks_the_stored_message(session, changes):
    envelope = make_envelope()
    inbox = _deliver(session, envelope)
    process_inbox_to_projection(session, inbox.inbox_id)
    session.commit()
    with pytest.raises(IdempotencyConflict):
        _receive(session, make_envelope(**changes))
    session.rollback()
    assert inbox.status == INBOX_CONFLICT
    with pytest.raises(RevisionNotProcessed):
        assert_revision_eligible(session, envelope.event_ref, envelope.revision_id)


def test_malformed_message_is_refused_before_storage(session):
    raw = make_envelope().model_dump(mode="json")
    raw["revision_seq"] = 0
    with pytest.raises(EnvelopeRejected):
        _receive(session, raw)
    raw = make_envelope().model_dump(mode="json")
    raw["payload"]["region"] = "kazan"
    with pytest.raises(EnvelopeTampered):
        _receive(session, raw)
    assert count_inbox(session) == 0


# --- re-verification of stored messages -------------------------------------

TAMPERED_COLUMNS = {
    "contract_version": CONTRACT_VERSION_RETIRED,
    "producer": "knowledge",
    "consumer": "knowledge",
    "tenant_id": "m02-test-tenant-b",
    "issuer": "m02-test-issuer-b",
    "organization_local_id": "8",
    "revision_id": "p1-04-rev-other",
    "revision_seq": 7,
    "version": "v7",
    "correlation_id": "p1-04-corr-other",
    "deadline": "2099-01-01T00:00:00Z",
    "payload_sha256": "0" * 64,
    "identity_sha256": "0" * 64,
    "envelope_sha256": "0" * 64,
}


@pytest.mark.parametrize("column", sorted(TAMPERED_COLUMNS))
def test_tampered_inbox_metadata_is_never_applied(session, column):
    inbox = _deliver(session, make_envelope())
    setattr(inbox, column, TAMPERED_COLUMNS[column])
    session.commit()
    _assert_never_projected(session, inbox, EnvelopeTampered)


def test_tampered_payload_is_never_applied(session):
    inbox = _deliver(session, make_envelope())
    raw = json.loads(inbox.envelope_json)
    raw["payload"]["starts_at"] = "2027-06-25T06:00:00Z"
    inbox.envelope_json = json.dumps(raw)
    session.commit()
    _assert_never_projected(session, inbox, EnvelopeTampered)


def _overwrite(row, envelope):
    for column, value in envelope_metadata(envelope).items():
        setattr(row, column, value)


def test_consistently_forged_inbox_is_caught_by_the_outbox(session):
    """Every digest is recomputed by the attacker; only the origin differs."""
    envelope = make_envelope()
    inbox = _deliver(session, envelope)
    _overwrite(inbox, make_envelope(payload=make_payload(region="kazan")))
    session.commit()
    _assert_never_projected(session, inbox, EnvelopeTampered)


def test_forged_inbox_and_outbox_are_caught_by_the_preparation(session):
    envelope = make_envelope()
    inbox = _deliver(session, envelope)
    forged = make_envelope(payload=make_payload(region="kazan"))
    _overwrite(inbox, forged)
    _overwrite(session.get(OutboxRow, envelope.envelope_id), forged)
    session.commit()
    _assert_never_projected(session, inbox, EnvelopeTampered)


def test_message_without_event_app_origin_is_never_applied(session):
    inbox = _receive(session, make_envelope())
    session.commit()
    _assert_never_projected(session, inbox, EnvelopeTampered)


def test_tampered_outbox_is_dead_lettered(session):
    envelope = make_envelope()
    _prep, outbox = _write(session, envelope)
    outbox.consumer = "knowledge"
    session.commit()
    with pytest.raises(EnvelopeTampered):
        deliver_outbox_to_inbox(session, envelope.envelope_id)
    session.commit()
    assert (outbox.status, outbox.last_error) == (OUTBOX_DEAD_LETTER, "envelope_tampered")
    assert count_inbox(session) == 0


# --- deadline / contract version / routing / revocation ---------------------


def test_expired_envelope_refused_at_every_stage(session):
    envelope = make_envelope()
    with pytest.raises(EnvelopeExpired):
        write_preparation_with_outbox(session, envelope, now=envelope.deadline)
    assert count_preparations(session) == 0

    _write(session, envelope)
    with pytest.raises(EnvelopeExpired):
        deliver_outbox_to_inbox(session, envelope.envelope_id, now=envelope.deadline)
    session.commit()
    assert session.get(OutboxRow, envelope.envelope_id).status == OUTBOX_DEAD_LETTER

    second = make_envelope(envelope_id="p1-04-env-002", revision_seq=2)
    inbox = _deliver(session, second)
    _assert_never_projected(session, inbox, EnvelopeExpired, now=second.deadline)


def test_message_is_valid_until_just_before_the_deadline(session):
    envelope = make_envelope()
    inbox = _deliver(session, envelope)
    just_before = envelope.deadline - timedelta(seconds=1)
    assert process_inbox_to_projection(session, inbox.inbox_id, now=just_before) is not None
    assert assert_revision_eligible(session, envelope.event_ref, envelope.revision_id)


@pytest.mark.parametrize("version", [CONTRACT_VERSION_RETIRED, "9.9.9"])
def test_inactive_contract_version_refused_at_write(session, version):
    with pytest.raises(ContractVersionInactive):
        write_preparation_with_outbox(session, make_envelope(contract_version=version))
    assert count_preparations(session) == 0


@pytest.mark.parametrize("status", [CONTRACT_RETIRED, CONTRACT_REVOKED])
def test_contract_version_deactivated_in_flight(session, status):
    envelope = make_envelope()
    inbox = _deliver(session, envelope)
    set_contract_version_status(session, CONTRACT_VERSION, status)
    session.commit()
    _assert_never_projected(session, inbox, ContractVersionInactive)


def test_contract_version_deactivated_after_processing_ends_eligibility(session):
    envelope = make_envelope()
    inbox = _deliver(session, envelope)
    process_inbox_to_projection(session, inbox.inbox_id)
    set_contract_version_status(session, CONTRACT_VERSION, CONTRACT_REVOKED)
    session.commit()
    with pytest.raises(ContractVersionInactive):
        assert_revision_eligible(session, envelope.event_ref, envelope.revision_id)


def test_undeclared_route_refused(session):
    with pytest.raises(RoutingDenied):
        write_preparation_with_outbox(session, make_envelope(consumer="knowledge"))
    assert count_preparations(session) == 0


def test_revoked_revision_refused_at_every_stage(session):
    revoke_revision(session, event_ref(), "p1-04-rev-0001")
    with pytest.raises(RevisionRevoked):
        write_preparation_with_outbox(session, make_envelope())
    session.commit()

    second = make_envelope(envelope_id="p1-04-env-002", revision_seq=2)
    _write(session, second)
    revoke_revision(session, event_ref(), second.revision_id)
    session.commit()
    with pytest.raises(RevisionRevoked):
        deliver_outbox_to_inbox(session, second.envelope_id)
    session.commit()

    third = make_envelope(envelope_id="p1-04-env-003", revision_seq=3)
    inbox = _deliver(session, third)
    revoke_revision(session, event_ref(), third.revision_id)
    session.commit()
    _assert_never_projected(session, inbox, RevisionRevoked)


# --- eligibility ------------------------------------------------------------


def test_eligibility_requires_processing_not_delivery(session):
    envelope = make_envelope()
    _write(session, envelope)
    with pytest.raises(RevisionNotProcessed, match="never delivered"):
        assert_revision_eligible(session, envelope.event_ref, envelope.revision_id)
    deliver_outbox_to_inbox(session, envelope.envelope_id)
    with pytest.raises(RevisionNotProcessed, match="RECEIVED"):
        assert_revision_eligible(session, envelope.event_ref, envelope.revision_id)


def test_newer_preparation_supersedes_even_before_delivery(session):
    envelope = make_envelope()
    inbox = _deliver(session, envelope)
    process_inbox_to_projection(session, inbox.inbox_id)
    _write(session, make_envelope(envelope_id="p1-04-env-002", revision_seq=2))
    with pytest.raises(RevisionSuperseded):
        assert_revision_eligible(session, envelope.event_ref, envelope.revision_id)


@pytest.mark.parametrize(
    "overrides",
    [{"schedule_status": "CANCELLED"}, {"revocation_status": "SOURCE_REVOKED"}],
)
def test_cancelled_or_revoked_payload_is_projected_but_not_eligible(session, overrides):
    envelope = make_envelope(payload=make_payload(**overrides))
    inbox = _deliver(session, envelope)
    assert process_inbox_to_projection(session, inbox.inbox_id) is not None
    with pytest.raises(RevisionNotEligible):
        assert_revision_eligible(session, envelope.event_ref, envelope.revision_id)


def test_edited_projection_is_not_eligible(session):
    envelope = make_envelope()
    inbox = _deliver(session, envelope)
    projection = process_inbox_to_projection(session, inbox.inbox_id)
    projection.starts_at = "2027-06-25T06:00:00Z"
    session.commit()
    with pytest.raises(RevisionNotEligible):
        assert_revision_eligible(session, envelope.event_ref, envelope.revision_id)


# --- provisional dates ------------------------------------------------------


def _projected(session) -> dict:
    inbox = _deliver(session, make_envelope())
    process_inbox_to_projection(session, inbox.inbox_id)
    session.commit()
    return projection_as_dict(get_projection(session, SYNTHETIC_EVENT_ID))


def test_projection_dates_are_marked_provisional(session):
    view = _projected(session)
    projection_validator().validate(view)
    assert view["date_status"] == "PROVISIONAL_TEST"
    assert view["is_official_published"] is False
    assert view["published_date_owner"] == "official_website"


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("date_status", "PUBLISHED"),
        ("is_official_published", True),
        ("published_date_owner", "calendar"),
    ],
)
def test_projection_can_never_claim_published_dates(session, field, value):
    view = _projected(session)
    with pytest.raises(JsonSchemaValidationError):
        projection_validator().validate({**view, field: value})
    with pytest.raises(JsonSchemaValidationError):
        projection_validator().validate({k: v for k, v in view.items() if k != field})
    with pytest.raises(ValidationError):
        CalendarProjectionView.model_validate({**view, field: value})
    with pytest.raises(IntegrityError):
        session.execute(
            text(f"UPDATE p1_04_calendar_projection SET {field} = :value"), {"value": value}
        )
    session.rollback()
