"""P1-04a Round 2: ingestion owns its transaction and authorizes the sender first."""

from __future__ import annotations

import pytest
from sqlalchemy import select, text

from app.p1_04_integration_contracts import authz
from app.p1_04_integration_contracts.constants import (
    KNOWLEDGE_SOURCE_ID_A,
    ORG_A_LOCAL_ID,
    SYNTHETIC_EVENT_ID,
    TEMPLATE_ID_A,
    TENANT_A,
    TENANT_B,
)
from app.p1_04_integration_contracts.db import create_p1_04_engine, make_session_factory
from app.p1_04_integration_contracts.errors import (
    EnvelopeTampered,
    IdempotencyConflict,
    OpenCallerTransaction,
    SenderDenied,
)
from app.p1_04_integration_contracts.fixtures import (
    issue_sender,
    make_envelope,
    make_payload,
    open_prepared_session,
)
from app.p1_04_integration_contracts.models import ContractVersionRow, InboxRow, OutboxRow
from app.p1_04_integration_contracts.senders import SenderRegistry
from app.p1_04_integration_contracts.store import (
    count_inbox,
    count_preparations,
    deliver_outbox_to_inbox,
    receive_envelope,
    write_preparation_with_outbox,
)


@pytest.fixture()
def session():
    engine = create_p1_04_engine()
    sess = open_prepared_session(engine)
    yield sess
    sess.close()
    engine.dispose()


@pytest.fixture()
def senders():
    return SenderRegistry()


def _fresh(session, *columns):
    with make_session_factory(session.get_bind())() as fresh:
        return fresh.execute(select(*columns)).all()


def _raw(**changes) -> dict:
    return make_envelope(**changes).model_dump(mode="json")


def _conflict() -> dict:
    return _raw(payload=make_payload(region="kazan"))


def test_accepted_message_is_already_committed(session, senders):
    receive_envelope(session, senders, issue_sender(senders), _raw())
    session.rollback()
    assert _fresh(session, InboxRow.status) == [("RECEIVED",)]


def test_conflict_is_committed_before_the_denial_is_raised(session, senders):
    credential = issue_sender(senders)
    receive_envelope(session, senders, credential, _raw())
    with pytest.raises(IdempotencyConflict):
        receive_envelope(session, senders, credential, _conflict())
    assert not session.in_transaction()
    session.rollback()
    assert _fresh(session, InboxRow.status) == [("CONFLICT",)]


def test_conflict_found_by_the_relay_is_persisted_too(session, senders):
    """The other message came first; the outbox message exposes the contradiction."""
    receive_envelope(session, senders, issue_sender(senders), _conflict())
    write_preparation_with_outbox(session, make_envelope())
    session.commit()
    with pytest.raises(IdempotencyConflict):
        deliver_outbox_to_inbox(session, "p1-04-env-001")
    session.rollback()
    assert _fresh(session, InboxRow.status) == [("CONFLICT",)]
    assert _fresh(session, OutboxRow.status, OutboxRow.last_error) == [
        ("DEAD_LETTER", "idempotency_conflict")
    ]


def test_failed_attempt_is_counted_despite_caller_rollback(session):
    write_preparation_with_outbox(session, make_envelope())
    session.commit()

    def boom():
        raise OSError("transient")

    for _ in range(2):
        with pytest.raises(OSError):
            deliver_outbox_to_inbox(session, "p1-04-env-001", fail_hook=boom)
        session.rollback()
    assert _fresh(session, OutboxRow.attempt_count) == [(2,)]


def test_unexpected_failure_rolls_the_delivery_back(session):
    write_preparation_with_outbox(session, make_envelope())
    session.commit()

    def bug():
        raise KeyError("not a transport error")

    with pytest.raises(KeyError):
        deliver_outbox_to_inbox(session, "p1-04-env-001", fail_hook=bug)
    assert not session.in_transaction()
    assert _fresh(session, OutboxRow.attempt_count) == [(0,)]


# --- the boundary never touches uncommitted caller work ---------------------


@pytest.mark.parametrize("work", ["pending", "flushed", "savepoint", "raw-sql"])
def test_uncommitted_caller_work_is_refused_and_kept(session, senders, work):
    if work == "savepoint":
        session.begin_nested()
    elif work == "raw-sql":
        session.execute(text("UPDATE p1_04_contract_versions SET status = 'X'"))
    else:
        session.add(
            ContractVersionRow(
                contract_id="c", version="3.0.0", producer="p", consumer="c", status="X"
            )
        )
        if work == "flushed":
            session.flush()
    with pytest.raises(OpenCallerTransaction):
        receive_envelope(session, senders, issue_sender(senders), _raw())
    with pytest.raises(OpenCallerTransaction):
        deliver_outbox_to_inbox(session, "p1-04-env-001")
    assert session.in_transaction() or session.new
    session.commit()
    assert count_inbox(session) == 0
    if work != "savepoint":
        assert ("X",) in _fresh(session, ContractVersionRow.status)


def test_uncommitted_work_of_another_session_on_the_connection_is_refused(session, senders):
    other = make_session_factory(session.get_bind())()
    write_preparation_with_outbox(other, make_envelope())
    with pytest.raises(OpenCallerTransaction):
        receive_envelope(session, senders, issue_sender(senders), _raw())
    other.rollback()
    other.close()
    assert count_preparations(session) == 0


def test_read_only_caller_transaction_is_accepted(session, senders):
    assert count_inbox(session) == 0
    assert session.in_transaction()
    receive_envelope(session, senders, issue_sender(senders), _raw())
    assert count_inbox(session) == 1


# --- sender authorization comes before any state ----------------------------


@pytest.mark.parametrize("credential", ["", None, "forged", 7])
def test_unknown_credential_stores_nothing(session, senders, credential):
    with pytest.raises(SenderDenied):
        receive_envelope(session, senders, credential, _raw())
    assert count_inbox(session) == 0


def test_corrupted_replay_is_refused_without_quarantine(session, senders):
    credential = issue_sender(senders)
    receive_envelope(session, senders, credential, _raw())
    broken = _raw()
    broken["payload"]["region"] = "kazan"
    with pytest.raises(EnvelopeTampered):
        receive_envelope(session, senders, credential, broken)
    assert _fresh(session, InboxRow.status) == [("RECEIVED",)]


def test_authorized_sender_of_another_contour_cannot_quarantine_by_key(
    session, senders, monkeypatch
):
    """Both senders are legitimate; B reuses A's idempotency_key in its own stream."""
    contour_b = authz.AuthorizedContour(
        tenant_id=TENANT_B,
        issuer=authz.ISSUER_A,
        members={
            "event_id": frozenset({SYNTHETIC_EVENT_ID}),
            "organization_id": frozenset({ORG_A_LOCAL_ID}),
            "template_id": frozenset({TEMPLATE_ID_A}),
            "knowledge_source_id": frozenset({KNOWLEDGE_SOURCE_ID_A}),
        },
    )
    monkeypatch.setattr(authz, "ALLOWED_TENANT_IDS", frozenset({TENANT_A, TENANT_B}))
    monkeypatch.setattr(authz, "AUTHORIZED_CONTOURS", (*authz.AUTHORIZED_CONTOURS, contour_b))
    receive_envelope(session, senders, issue_sender(senders), _raw())
    with pytest.raises(IdempotencyConflict, match="another stream"):
        receive_envelope(
            session,
            senders,
            issue_sender(senders, tenant_id=TENANT_B),
            _raw(tenant_id=TENANT_B),
        )
    assert _fresh(session, InboxRow.tenant_id, InboxRow.status) == [(TENANT_A, "RECEIVED")]
