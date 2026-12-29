"""P1-04a Round 2: withdrawing dates never depends on Knowledge being current."""

from __future__ import annotations

import pytest
from jsonschema.exceptions import ValidationError as JsonSchemaValidationError
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.p1_04_integration_contracts.constants import (
    CONTRACT_REVOKED,
    CONTRACT_VERSION,
    SYNTHETIC_EVENT_ID,
)
from app.p1_04_integration_contracts.db import create_p1_04_engine
from app.p1_04_integration_contracts.errors import (
    AllowlistDenied,
    ContractVersionInactive,
    EnvelopeExpired,
    EnvelopeTampered,
    ForeignTenantDenied,
    KnowledgeRevoked,
    KnowledgeTemplateRejected,
    P104Error,
    RevisionNotEligible,
)
from app.p1_04_integration_contracts.eligibility import assert_revision_eligible
from app.p1_04_integration_contracts.fixtures import (
    event_ref,
    make_envelope,
    make_payload,
    open_prepared_session,
    source_ref,
)
from app.p1_04_integration_contracts.knowledge import revoke_source
from app.p1_04_integration_contracts.passport import projection_validator
from app.p1_04_integration_contracts.projection import (
    get_projection,
    list_projection_history,
    projection_as_dict,
)
from app.p1_04_integration_contracts.schemas import CalendarProjectionView
from app.p1_04_integration_contracts.store import (
    count_preparations,
    deliver_outbox_to_inbox,
    process_inbox_to_projection,
    revoke_revision,
    set_contract_version_status,
    write_preparation_with_outbox,
)

DATE_FIELDS = ("starts_at", "ends_at", "registration_deadline")


@pytest.fixture()
def session():
    engine = create_p1_04_engine()
    sess = open_prepared_session(engine)
    yield sess
    sess.close()
    engine.dispose()


def _revision(seq, **payload):
    return make_envelope(
        envelope_id=f"p1-04-env-{seq:03d}", revision_seq=seq, payload=make_payload(**payload)
    )


def _write(session, envelope):
    write_preparation_with_outbox(session, envelope)
    session.commit()


def _deliver(session, envelope) -> str:
    _write(session, envelope)
    return deliver_outbox_to_inbox(session, envelope.envelope_id).inbox_id


def _apply(session, envelope):
    process_inbox_to_projection(session, _deliver(session, envelope))
    session.commit()


def _revoke_knowledge(session):
    revoke_source(session, source_ref())
    session.commit()


def _view(session) -> dict:
    view = projection_as_dict(get_projection(session, SYNTHETIC_EVENT_ID))
    projection_validator().validate(view)
    return view


WITHDRAWALS = pytest.mark.parametrize(
    ("payload", "validity"),
    [
        ({"schedule_status": "CANCELLED"}, "CANCELLED"),
        ({"schedule_status": "REVOKED"}, "REVOKED"),
        ({"revocation_status": "REVOKED"}, "REVOKED"),
        ({"revocation_status": "SOURCE_REVOKED"}, "REVOKED"),
        ({"schedule_status": "CANCELLED", "with_knowledge": False}, "CANCELLED"),
        ({"schedule_status": "CANCELLED", "registration_deadline": None}, "CANCELLED"),
    ],
    ids=["cancelled", "schedule-revoked", "revoked", "source-revoked", "no-template", "no-deadline"],
)


@WITHDRAWALS
def test_withdrawal_is_projected_without_usable_knowledge(session, payload, validity):
    _apply(session, _revision(1))
    _revoke_knowledge(session)
    _apply(session, _revision(2, **payload))
    view = _view(session)
    assert view["date_validity"] == validity
    assert [view[name] for name in DATE_FIELDS] == [None, None, None]
    assert view["knowledge_template_id"] is None
    with pytest.raises(RevisionNotEligible):
        assert_revision_eligible(session, event_ref(), "p1-04-rev-0002")


def test_withdrawal_exemption_does_not_leak_to_new_dates(session):
    _apply(session, _revision(1))
    _revoke_knowledge(session)
    for status in ("SCHEDULED", "RESCHEDULED"):
        with pytest.raises(KnowledgeRevoked):
            write_preparation_with_outbox(session, _revision(2, schedule_status=status))
        session.rollback()
    assert _view(session)["date_validity"] == "ACTIVE"


def test_new_dates_without_a_template_are_refused(session):
    with pytest.raises(KnowledgeTemplateRejected):
        write_preparation_with_outbox(session, _revision(1, with_knowledge=False))
    assert count_preparations(session) == 0


def test_foreign_withdrawal_is_refused(session):
    _apply(session, _revision(1))
    foreign = make_envelope(
        envelope_id="p1-04-env-002",
        revision_seq=2,
        tenant_id="m02-test-tenant-b",
        payload=make_payload(schedule_status="CANCELLED", with_knowledge=False),
    )
    with pytest.raises(ForeignTenantDenied):
        write_preparation_with_outbox(session, foreign)
    with pytest.raises(ForeignTenantDenied):
        revoke_revision(session, event_ref(tenant_id="m02-test-tenant-b"), "p1-04-rev-0001")
    session.rollback()
    assert _view(session)["date_validity"] == "ACTIVE"


def test_withdrawal_with_template_outside_the_contour_is_refused(session):
    envelope = _revision(1, schedule_status="CANCELLED")
    knowledge = envelope.payload.knowledge_template_ref
    ref = knowledge.template_ref.model_copy(update={"local_id": "p1-04-tpl-foreign"})
    payload = envelope.payload.model_copy(
        update={"knowledge_template_ref": knowledge.model_copy(update={"template_ref": ref})}
    )
    with pytest.raises(AllowlistDenied):
        write_preparation_with_outbox(session, envelope.model_copy(update={"payload": payload}))


@pytest.mark.parametrize("fault", ["expired", "contract", "tampered"])
def test_withdrawal_still_passes_every_transport_check(session, fault):
    """Refused, but the old dates are already invalid since the revision was issued."""
    _apply(session, _revision(1))
    _revoke_knowledge(session)
    envelope = _revision(2, schedule_status="CANCELLED")
    inbox_id = _deliver(session, envelope)
    now, error = None, EnvelopeTampered
    if fault == "expired":
        now, error = envelope.deadline, EnvelopeExpired
    elif fault == "contract":
        set_contract_version_status(session, CONTRACT_VERSION, CONTRACT_REVOKED)
        error = ContractVersionInactive
    else:
        session.execute(text("UPDATE p1_04_inbox SET version = 'v9' WHERE revision_seq = 2"))
    session.commit()
    with pytest.raises(error):
        process_inbox_to_projection(session, inbox_id, now=now)
    session.commit()
    view = _view(session)
    assert (view["revision_id"], view["date_validity"]) == ("p1-04-rev-0001", "SUPERSEDED")


@pytest.mark.parametrize("fault", ["expired", "contract"])
def test_unsendable_withdrawal_is_refused_at_write(session, fault):
    envelope = _revision(1, schedule_status="CANCELLED")
    if fault == "contract":
        set_contract_version_status(session, CONTRACT_VERSION, CONTRACT_REVOKED)
        session.commit()
    with pytest.raises((EnvelopeExpired, ContractVersionInactive)):
        write_preparation_with_outbox(
            session, envelope, now=envelope.deadline if fault == "expired" else None
        )
    assert count_preparations(session) == 0


def test_late_revision_is_not_shown_as_active_while_a_newer_one_is_pending(session):
    first, second, third = _revision(1), _revision(2), _revision(3)
    _apply(session, first)
    inbox_id = _deliver(session, second)
    _write(session, third)
    process_inbox_to_projection(session, inbox_id)
    session.commit()
    view = _view(session)
    assert (view["revision_id"], view["date_validity"]) == ("p1-04-rev-0002", "SUPERSEDED")
    process_inbox_to_projection(
        session, deliver_outbox_to_inbox(session, third.envelope_id).inbox_id
    )
    session.commit()
    view = _view(session)
    assert (view["revision_id"], view["date_validity"]) == ("p1-04-rev-0003", "ACTIVE")
    assert view["starts_at"] is not None


def test_rolled_back_revision_does_not_invalidate_the_dates(session):
    _apply(session, _revision(1))
    write_preparation_with_outbox(session, _revision(2))
    session.rollback()
    assert _view(session)["date_validity"] == "ACTIVE"


def test_revocation_targets_only_the_projected_revision(session):
    _apply(session, _revision(1))
    revoke_revision(session, event_ref(), "p1-04-rev-0009")
    session.commit()
    assert _view(session)["date_validity"] == "ACTIVE"
    for _ in range(2):
        revoke_revision(session, event_ref(), "p1-04-rev-0001")
        session.commit()
    assert _view(session)["date_validity"] == "REVOKED"
    notes = [row.note for row in list_projection_history(session, SYNTHETIC_EVENT_ID)]
    assert notes == ["applied", "revision_revoked"]


def test_revocation_outranks_supersession(session):
    _apply(session, _revision(1))
    _write(session, _revision(2))
    revoke_revision(session, event_ref(), "p1-04-rev-0001")
    session.commit()
    assert _view(session)["date_validity"] == "REVOKED"


def test_schema_and_model_never_show_invalid_dates(session):
    _apply(session, _revision(1))
    active = _view(session)
    _apply(session, _revision(2, schedule_status="CANCELLED"))
    cancelled = _view(session)
    dates = {name: active[name] for name in DATE_FIELDS}
    for bad in (
        {**active, "date_validity": "SUPERSEDED"},
        {**active, "schedule_status": "CANCELLED"},
        {**active, "revocation_status": "REVOKED"},
        {**active, "starts_at": None},
        {**active, "invalidated_dates": dates},
        {**cancelled, "starts_at": active["starts_at"]},
        {**cancelled, "registration_deadline": active["registration_deadline"]},
        {**cancelled, "invalidated_dates": None},
        {**cancelled, **dates, "date_validity": "ACTIVE", "invalidated_dates": None},
    ):
        with pytest.raises(JsonSchemaValidationError):
            projection_validator().validate(bad)
        with pytest.raises((ValidationError, P104Error)):
            CalendarProjectionView.model_validate(bad)


def test_cancelled_row_cannot_be_flipped_back_to_active(session):
    _apply(session, _revision(1, schedule_status="CANCELLED"))
    with pytest.raises(IntegrityError):
        session.execute(text("UPDATE p1_04_calendar_projection SET date_validity = 'ACTIVE'"))
    session.rollback()
