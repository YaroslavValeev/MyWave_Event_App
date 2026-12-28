"""P1-04a: full synthetic M02-TEST cycle through Knowledge, Calendar and the gate.

Every step goes through the public API of its contour. The gate operations are
the plain P1-03a ``*_live`` functions: nothing P1-04-specific is called around
them, so a lost execution right is really enforced by the gate.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, OperationalError

from app.p1_03a_approval_gate import target_guard
from app.p1_03a_approval_gate.constants import (
    APPROVAL_A_ID,
    REASON_OWNER_APPROVE,
    TARGET_PASSPORT_A,
    TARGET_REF_ENTITY_PASSPORT,
)
from app.p1_03a_approval_gate.db import create_p1_03a_engine, make_session_factory
from app.p1_03a_approval_gate.errors import (
    ApprovalNotApproved,
    ApprovalRevoked,
    DecisionModeDenied,
    FingerprintMismatch,
    GateDeniedError,
    LiveAuthDenied,
    P103AError,
    TargetBindingDenied,
    TargetGuardDenied,
    TargetVersionLiveMismatch,
)
from app.p1_03a_approval_gate.fingerprint import sha256_canonical as gate_sha256
from app.p1_03a_approval_gate.fixtures import (
    SYNTHETIC_ARTIFACT_BYTES,
    m02_org_ref_a,
    make_approval_request,
    new_session_store,
    prepare_gate_session,
    simulated_approve_command,
    simulated_reject_command,
    simulated_rework_command,
)
from app.p1_03a_approval_gate.live_auth import (
    create_approval_live,
    decide_live,
    execute_live,
    issue_gate_bearer,
    replay_live,
    revoke_live,
)
from app.p1_03a_approval_gate.models import DecisionRow
from app.p1_03a_approval_gate.store import (
    assert_session_txn_closed,
    count_artifacts,
    get_approval_row,
    get_decision_row,
    read_only_scope,
)
from app.p1_04_integration_contracts import store as p1_04_store
from app.p1_04_integration_contracts.constants import (
    SYNTHETIC_EVENT_ID,
    TEMPLATE_CONTENT_A,
    TEMPLATE_SHA_A,
)
from app.p1_04_integration_contracts.eligibility import assert_revision_eligible
from app.p1_04_integration_contracts.errors import (
    ConfirmationDenied,
    ForeignIssuerDenied,
    IdempotencyConflict,
    P104Error,
    RevisionNotProcessed,
    SenderDenied,
)
from app.p1_04_integration_contracts.fixtures import (
    event_ref,
    issue_sender,
    make_envelope,
    make_payload,
    prepare_session,
    source_ref,
    template_typed_ref,
)
from app.p1_04_integration_contracts.gate_binding import (
    ConfirmationRecord,
    init_p1_04a_integration_db,
    passport_subject_payload,
    process_inbox_and_sync_target,
    record_simulated_confirmation,
)
from app.p1_04_integration_contracts.hashing import sha256_canonical
from app.p1_04_integration_contracts.knowledge import (
    read_template_for_audit,
    revoke_source,
    revoke_template_version,
    supersede_current_version,
)
from app.p1_04_integration_contracts.models import (
    CalendarProjectionRow,
    HumanConfirmationRow,
    InboxRow,
    PreparationRow,
)
from app.p1_04_integration_contracts.passport import canonical_passport, projection_validator
from app.p1_04_integration_contracts.projection import (
    get_projection,
    list_projection_history,
    projection_as_dict,
)
from app.p1_04_integration_contracts.schemas import HumanConfirmation
from app.p1_04_integration_contracts.senders import SenderRegistry
from app.p1_04_integration_contracts.store import (
    count_confirmations,
    deliver_outbox_to_inbox,
    receive_envelope,
    revoke_revision,
    write_preparation_with_outbox,
)

KEY = "p1-03a-idem-p1-04a-cycle"


@dataclass
class Cycle:
    """One synthetic cycle; each method is one step and leaves no open transaction."""

    engine: object
    session: object
    store: object
    agent: str
    owner: str
    senders: SenderRegistry
    credential: str
    log: list[str] = field(default_factory=list)
    envelope: object = None
    subject: dict = None

    def _step(self, name: str, detail: str) -> None:
        assert_session_txn_closed(self.session)
        self.log.append(f"{len(self.log) + 1:02d} {name}: {detail}")

    def prepare(self, envelope) -> None:
        _prep, outbox = write_preparation_with_outbox(self.session, envelope)
        status = outbox.status
        self.session.commit()
        self.envelope = envelope
        self._step("event_app.prepare+outbox", f"{envelope.revision_id} outbox={status}")

    def deliver(self) -> str:
        inbox = deliver_outbox_to_inbox(self.session, self.envelope.envelope_id)
        inbox_id, status = inbox.inbox_id, inbox.status
        self.session.commit()
        self._step("inbox.deliver", f"inbox={status}")
        return inbox_id

    def process(self, inbox_id: str) -> None:
        process_inbox_and_sync_target(self.session, inbox_id)
        self.session.commit()
        with read_only_scope(self.session):
            eligible = assert_revision_eligible(
                self.session, self.envelope.event_ref, self.envelope.revision_id
            )
            self.subject = passport_subject_payload(eligible)
            dates = eligible.projection.date_status
        self._step("calendar.project", f"inbox=PROCESSED date_status={dates}")

    def apply(self, envelope) -> None:
        self.prepare(envelope)
        self.process(self.deliver())

    def withdraw(self, envelope) -> None:
        """Deliver and apply a revision that takes the dates away."""
        self.prepare(envelope)
        process_inbox_and_sync_target(self.session, self.deliver())
        self.session.commit()

    def receive(self, envelope, *, credential=None):
        """Transport handler as any caller would write it: a denial rolls back."""
        try:
            receive_envelope(
                self.session,
                self.senders,
                credential or self.credential,
                envelope.model_dump(mode="json"),
            )
            self.session.commit()
        finally:
            self.session.rollback()

    def fresh_session(self):
        return make_session_factory(self.engine)()

    def view(self) -> dict:
        """What Calendar shows, read by an independent session."""
        with self.fresh_session() as fresh:
            view = projection_as_dict(get_projection(fresh, SYNTHETIC_EVENT_ID))
        projection_validator().validate(view)
        return view

    def history(self) -> list[tuple]:
        with self.fresh_session() as fresh:
            return [
                (row.note, row.revision_id, row.starts_at, row.date_validity)
                for row in list_projection_history(fresh, SYNTHETIC_EVENT_ID)
            ]

    def business_data(self) -> dict:
        """Every stored preparation and projection column, read independently."""
        with self.fresh_session() as fresh:
            return {
                model.__tablename__: fresh.execute(select(*model.__table__.columns)).all()
                for model in (PreparationRow, CalendarProjectionRow)
            }

    def request_approval(self, **overrides) -> str:
        values = {
            "target_object_ref": TARGET_PASSPORT_A,
            "target_object_version": self.envelope.revision_id,
            "payload_sha256": gate_sha256(self.subject),
            **overrides,
        }
        status = create_approval_live(
            self.session,
            self.store,
            self.agent,
            make_approval_request(**values),
            m02_org_ref=m02_org_ref_a(),
        ).status
        self._step("gate.create_approval_live", f"status={status}")
        return status

    def decide(self, build=simulated_approve_command) -> str:
        decision = decide_live(self.session, self.store, self.owner, build(self.session))
        result = decision.decision
        self._step("gate.decide_live", f"{result} mode={decision.decision_mode}")
        return result

    def approve(self) -> None:
        self.request_approval()
        assert self.decide() == "APPROVED"

    def _gate(self, fn):
        return fn(
            self.session,
            self.store,
            self.agent,
            APPROVAL_A_ID,
            idempotency_key=KEY,
            artifact_bytes=SYNTHETIC_ARTIFACT_BYTES,
            payload=self.subject,
            target_object_version=self.subject["revision_id"],
            m02_org_ref=m02_org_ref_a(),
        )

    def execute(self):
        result = self._gate(execute_live)
        self._step("gate.execute_live", f"replayed={result.replayed} artifacts={self.artifacts()}")
        return result

    def replay(self):
        result = self._gate(replay_live)
        self._step("gate.replay_live", f"replayed={result.replayed} artifacts={self.artifacts()}")
        return result

    def confirmation(self, **overrides) -> HumanConfirmation:
        with read_only_scope(self.session):
            fingerprint = get_approval_row(self.session, APPROVAL_A_ID).decision_fingerprint
        values = {
            "confirmation_id": "p1-04a-conf-001",
            "envelope_id": self.envelope.envelope_id,
            "event_ref": self.envelope.event_ref,
            "revision_id": self.envelope.revision_id,
            "payload_sha256": self.envelope.payload_sha256,
            "approval_id": APPROVAL_A_ID,
            "decision_fingerprint": fingerprint or "0" * 64,
            "confirmation_mode": "SIMULATED",
            "synthetic_marker": "SYNTHETIC",
            "is_synthetic": True,
            **overrides,
        }
        return HumanConfirmation.model_validate(values)

    def confirm(self, *, bearer=None, **overrides) -> ConfirmationRecord:
        record = record_simulated_confirmation(
            self.session, self.store, bearer or self.owner, self.confirmation(**overrides)
        )
        self._step("confirmation.record", f"mode={record.confirmation_mode}")
        return record

    def artifacts(self) -> int:
        return count_artifacts(self.session, APPROVAL_A_ID)

    def confirmations(self) -> int:
        with read_only_scope(self.session):
            return count_confirmations(self.session)

    def assert_right_lost(self, error=TargetGuardDenied, match=None) -> None:
        """The prior APPROVED row still exists, yet nothing can be done with it."""
        with read_only_scope(self.session):
            assert get_approval_row(self.session, APPROVAL_A_ID).status == "APPROVED"
            assert get_decision_row(self.session, APPROVAL_A_ID).decision == "APPROVED"
        before = self.artifacts()
        for fn in (execute_live, replay_live):
            with pytest.raises(error, match=match):
                self._gate(fn)
            assert_session_txn_closed(self.session)
        with pytest.raises((P103AError, P104Error)):
            self.confirm()
        assert self.artifacts() == before
        assert self.confirmations() == 0


SHARED_MEMORY_URL = "sqlite:///file:p1-03a-p1-04a-cycle?mode=memory&cache=shared&uri=true"
SEPARATE_CONNECTIONS = pytest.mark.parametrize(
    "cycle",
    ["sqlite:///:memory:", SHARED_MEMORY_URL],
    ids=["one-connection", "separate-connections"],
    indirect=True,
)


@pytest.fixture()
def cycle(request):
    engine = create_p1_03a_engine(getattr(request, "param", "sqlite:///:memory:"))
    init_p1_04a_integration_db(engine)
    session = make_session_factory(engine)()
    prepare_gate_session(session)
    prepare_session(session)
    session.commit()
    store = new_session_store()
    senders = SenderRegistry()
    yield Cycle(
        engine=engine,
        senders=senders,
        credential=issue_sender(senders),
        session=session,
        store=store,
        agent=issue_gate_bearer(session, store, tenant="A", role="agent"),
        owner=issue_gate_bearer(session, store, tenant="A", role="owner"),
    )
    session.close()
    engine.dispose()


def _second_revision(**payload):
    return make_envelope(
        envelope_id="p1-04-env-002",
        revision_seq=2,
        payload=make_payload(
            **{
                "schedule_status": "RESCHEDULED",
                "starts_at": "2027-08-01T09:00:00+03:00",
                "ends_at": "2027-08-02T20:00:00+03:00",
                **payload,
            }
        ),
    )


# --- happy path -------------------------------------------------------------


def test_full_m02_test_cycle(cycle):
    session = cycle.session
    passport = canonical_passport()
    assert passport.synthetic_event_id == SYNTHETIC_EVENT_ID
    with read_only_scope(session):
        knowledge = read_template_for_audit(session, template_typed_ref(), TEMPLATE_SHA_A)
        assert (knowledge.verification_status, knowledge.currency_status) == (
            "VERIFIED",
            "CURRENT",
        )
        assert knowledge.version_sha == sha256_canonical(TEMPLATE_CONTENT_A)
    cycle._step("knowledge.resolve", f"VERIFIED/CURRENT sha256={TEMPLATE_SHA_A[:12]}…")

    cycle.apply(make_envelope())
    with read_only_scope(session):
        view = projection_as_dict(get_projection(session, SYNTHETIC_EVENT_ID))
    projection_validator().validate(view)
    assert view["date_status"] == "PROVISIONAL_TEST"
    assert view["is_official_published"] is False

    assert cycle.request_approval() == "WAIT_OWNER"
    with pytest.raises(ApprovalNotApproved):
        cycle._gate(execute_live)
    assert cycle.decide() == "APPROVED"

    first = cycle.execute()
    assert first.replayed is False
    confirmed = cycle.confirm()
    replay = cycle.replay()
    assert replay.replayed is True
    assert replay.artifact_id == first.artifact_id
    assert cycle.artifacts() == 1

    with read_only_scope(session):
        decision = get_decision_row(session, APPROVAL_A_ID)
        row = session.scalars(select(HumanConfirmationRow)).one()
        assert (decision.decision, decision.decision_mode) == ("APPROVED", "SIMULATED")
        assert row.confirmation_mode == "SIMULATED"
        assert row.confirmation_id == confirmed.confirmation_id
        assert row.decision_row_id == confirmed.decision_row_id == decision.id
        assert row.decision_actor_id == decision.decision_actor_id
        assert (
            row.decision_fingerprint
            == decision.decision_fingerprint
            == first.decision_fingerprint
        )
        assert row.revision_id == cycle.envelope.revision_id
        assert session.scalar(select(func.count()).select_from(DecisionRow)) == 1

    print("\n".join(cycle.log))
    assert [line.split(" ", 1)[1].split(":")[0] for line in cycle.log] == [
        "knowledge.resolve",
        "event_app.prepare+outbox",
        "inbox.deliver",
        "calendar.project",
        "gate.create_approval_live",
        "gate.decide_live",
        "gate.execute_live",
        "confirmation.record",
        "gate.replay_live",
    ]


def test_decision_row_is_immutable(cycle):
    cycle.apply(make_envelope())
    cycle.approve()
    with pytest.raises(IntegrityError, match="immutability_violation"):
        cycle.session.scalars(select(DecisionRow)).one().decision = "REJECTED"
        cycle.session.flush()
    cycle.session.rollback()


# --- a prior APPROVED loses its execution right -----------------------------


def test_date_change_in_new_revision_revokes_the_right(cycle):
    cycle.apply(make_envelope())
    cycle.approve()
    approved_envelope, approved_subject = cycle.envelope, cycle.subject
    cycle.apply(_second_revision())
    cycle.envelope, cycle.subject = approved_envelope, approved_subject
    cycle.assert_right_lost(error=GateDeniedError)

    # Presenting the new dates under the old approval does not help either.
    with read_only_scope(cycle.session):
        cycle.subject = passport_subject_payload(
            assert_revision_eligible(cycle.session, event_ref(), "p1-04-rev-0002")
        )
    with pytest.raises(GateDeniedError):
        cycle._gate(execute_live)
    assert cycle.artifacts() == 0


def test_undelivered_new_revision_already_revokes_the_right(cycle):
    """Revision 2 never arrives, yet revision 1 is no longer shown as valid."""
    cycle.apply(make_envelope())
    cycle.approve()
    approved = cycle.envelope
    cycle.prepare(_second_revision())
    view = cycle.view()
    _assert_dates_not_active(view, "SUPERSEDED")
    assert view["revision_id"] == approved.revision_id
    assert view["invalidated_dates"]["starts_at"] == OLD_START
    assert [row[0] for row in cycle.history()] == [
        "applied",
        "superseded_by:p1-04-rev-0002",
    ]
    cycle.envelope = approved
    cycle.assert_right_lost(match="revision_superseded")


def test_revoked_knowledge_template_revokes_the_right(cycle):
    cycle.apply(make_envelope())
    cycle.approve()
    revoke_template_version(cycle.session, template_typed_ref(), TEMPLATE_SHA_A)
    cycle.session.commit()
    cycle.assert_right_lost(match="knowledge_revoked")


def test_revoked_knowledge_source_revokes_the_right(cycle):
    cycle.apply(make_envelope())
    cycle.approve()
    revoke_source(cycle.session, source_ref())
    cycle.session.commit()
    cycle.assert_right_lost(match="knowledge_revoked")


def test_superseded_knowledge_revokes_the_right(cycle):
    cycle.apply(make_envelope())
    cycle.approve()
    supersede_current_version(
        cycle.session,
        template_typed_ref(),
        {**TEMPLATE_CONTENT_A, "items": ["schedule", "venue", "safety"]},
        row_id="p1-04-know-row-next",
    )
    cycle.session.commit()
    cycle.assert_right_lost(match="knowledge_not_current")


def test_revoked_knowledge_after_execution_blocks_replay_and_keeps_artifact(cycle):
    cycle.apply(make_envelope())
    cycle.approve()
    cycle.execute()
    revoke_source(cycle.session, source_ref())
    cycle.session.commit()
    cycle.assert_right_lost(match="knowledge_revoked")
    assert cycle.artifacts() == 1


OLD_START = "2027-06-26T06:00:00Z"


def _assert_dates_not_active(view, validity):
    assert view["date_validity"] == validity
    assert (view["starts_at"], view["ends_at"], view["registration_deadline"]) == (None,) * 3
    assert view["invalidated_dates"]["starts_at"] is not None


@pytest.mark.parametrize("executed", [False, True], ids=["approved", "executed"])
@pytest.mark.parametrize("basis", ["template", "source"])
def test_cancellation_reaches_calendar_after_knowledge_is_revoked(cycle, basis, executed):
    cycle.apply(make_envelope())
    cycle.approve()
    if executed:
        cycle.execute()
    assert cycle.view()["starts_at"] == OLD_START
    approved = cycle.envelope
    if basis == "template":
        revoke_template_version(cycle.session, template_typed_ref(), TEMPLATE_SHA_A)
    else:
        revoke_source(cycle.session, source_ref())
    cycle.session.commit()

    cycle.withdraw(_second_revision(schedule_status="CANCELLED"))

    view = cycle.view()
    _assert_dates_not_active(view, "CANCELLED")
    assert (view["schedule_status"], view["revision_id"]) == ("CANCELLED", "p1-04-rev-0002")
    assert view["knowledge_verification_status"] is None
    assert cycle.history() == [
        ("applied", "p1-04-rev-0001", OLD_START, "ACTIVE"),
        ("superseded_by:p1-04-rev-0002", "p1-04-rev-0001", OLD_START, "SUPERSEDED"),
        ("applied", "p1-04-rev-0002", "2027-08-01T06:00:00Z", "CANCELLED"),
    ]
    cycle.envelope = approved
    cycle.assert_right_lost(error=GateDeniedError)
    assert cycle.artifacts() == int(executed)


def test_revoked_revision_revokes_the_right(cycle):
    cycle.apply(make_envelope())
    cycle.approve()
    revoke_revision(cycle.session, event_ref(), cycle.envelope.revision_id)
    cycle.session.commit()
    view = cycle.view()
    _assert_dates_not_active(view, "REVOKED")
    assert view["invalidated_dates"]["starts_at"] == OLD_START
    assert cycle.history() == [
        ("applied", "p1-04-rev-0001", OLD_START, "ACTIVE"),
        ("revision_revoked", "p1-04-rev-0001", OLD_START, "REVOKED"),
    ]
    cycle.assert_right_lost(match="revision_revoked")


def _conflicting_replay(cycle):
    replay = make_envelope(payload=make_payload(starts_at="2027-06-25T09:00:00+03:00"))
    assert replay.idempotency_key == cycle.envelope.idempotency_key
    return replay


def _inbox_status(cycle) -> tuple:
    with cycle.fresh_session() as fresh:
        return fresh.execute(select(InboxRow.status, InboxRow.rejection_code)).one()


@SEPARATE_CONNECTIONS
def test_conflicting_replay_survives_caller_rollback_and_revokes_the_right(cycle):
    cycle.apply(make_envelope())
    cycle.approve()
    before = cycle.business_data()
    with pytest.raises(IdempotencyConflict):
        cycle.receive(_conflicting_replay(cycle))
    assert _inbox_status(cycle) == ("CONFLICT", "idempotency_conflict")
    assert cycle.business_data() == before
    cycle.assert_right_lost(match="CONFLICT")


@pytest.mark.parametrize("cycle", [SHARED_MEMORY_URL], indirect=True)
def test_quarantine_cannot_slip_in_while_the_message_is_being_applied(cycle, monkeypatch):
    """Otherwise the apply would overwrite a freshly committed CONFLICT."""
    cycle.prepare(make_envelope())
    inbox_id = cycle.deliver()
    replay = _conflicting_replay(cycle).model_dump(mode="json")
    verify = p1_04_store.verify_inbox_message
    attempts = []

    def verify_during_a_race(session, inbox):
        with cycle.fresh_session() as other:
            with pytest.raises(OperationalError, match="locked"):
                receive_envelope(other, cycle.senders, cycle.credential, replay)
        attempts.append(inbox.status)
        return verify(session, inbox)

    monkeypatch.setattr(p1_04_store, "verify_inbox_message", verify_during_a_race)
    cycle.process(inbox_id)
    assert attempts == ["RECEIVED"]
    with pytest.raises(IdempotencyConflict):
        cycle.receive(_conflicting_replay(cycle))
    assert _inbox_status(cycle) == ("CONFLICT", "idempotency_conflict")


@SEPARATE_CONNECTIONS
@pytest.mark.parametrize("sender", ["forged", "revoked", "foreign-tenant", "foreign-issuer"])
def test_unauthorized_sender_cannot_quarantine_an_active_stream(cycle, sender):
    cycle.apply(make_envelope())
    cycle.approve()
    if sender == "forged":
        credential = "forged-credential"
    elif sender == "revoked":
        credential = issue_sender(cycle.senders)
        cycle.senders.revoke(credential)
    elif sender == "foreign-tenant":
        credential = issue_sender(cycle.senders, tenant_id="m02-test-tenant-b")
    else:
        credential = issue_sender(cycle.senders, issuer="m02-test-issuer-b")
    before = cycle.business_data()
    with pytest.raises(SenderDenied):
        cycle.receive(_conflicting_replay(cycle), credential=credential)
    assert _inbox_status(cycle) == ("PROCESSED", None)
    assert cycle.business_data() == before
    assert cycle.execute().replayed is False
    assert cycle.replay().replayed is True


def test_exact_duplicate_message_keeps_the_right(cycle):
    cycle.apply(make_envelope())
    cycle.approve()
    cycle.receive(cycle.envelope)
    assert cycle.execute().replayed is False
    assert cycle.artifacts() == 1


def test_tampered_stored_message_revokes_the_right(cycle):
    cycle.apply(make_envelope())
    cycle.approve()
    cycle.session.connection().exec_driver_sql(
        "UPDATE p1_04_inbox SET correlation_id = 'p1-04-corr-forged'"
    )
    cycle.session.commit()
    cycle.assert_right_lost(match="envelope_tampered")


def test_revoked_approval_cannot_be_executed_or_confirmed(cycle):
    cycle.apply(make_envelope())
    cycle.approve()
    revoke_live(cycle.session, cycle.store, cycle.owner, APPROVAL_A_ID)
    cycle.assert_right_lost(error=ApprovalRevoked)


# --- lost message -----------------------------------------------------------


def _lost(cycle, *, delivered: bool):
    """Revision 1 is applied; revision 2 never reaches the projection."""
    cycle.apply(make_envelope())
    subject = cycle.subject
    cycle.prepare(_second_revision())
    if delivered:
        cycle.deliver()
    return subject


@pytest.mark.parametrize("delivered", [False, True], ids=["outbox-only", "delivered"])
def test_unprocessed_revision_cannot_enter_the_gate(cycle, delivered):
    subject = _lost(cycle, delivered=delivered)
    with pytest.raises(TargetVersionLiveMismatch):
        cycle.request_approval(payload_sha256=gate_sha256(subject))
    # Nor can the applied-but-outdated revision be approved instead.
    with pytest.raises(TargetGuardDenied, match="revision_superseded"):
        cycle.request_approval(target_object_version="p1-04-rev-0001")
    with pytest.raises(RevisionNotProcessed):
        with read_only_scope(cycle.session):
            assert_revision_eligible(cycle.session, event_ref(), cycle.envelope.revision_id)


def test_first_message_lost_means_no_target_at_all(cycle):
    cycle.prepare(make_envelope())
    cycle.subject = {"kind": "M02_TEST_PASSPORT_REVISION"}
    with pytest.raises(TargetBindingDenied):
        cycle.request_approval()


def test_ineligible_target_cannot_be_approved_but_can_be_reworked(cycle):
    cycle.apply(make_envelope())
    cycle.request_approval()
    revoke_source(cycle.session, source_ref())
    cycle.session.commit()
    with pytest.raises(TargetGuardDenied):
        cycle.decide()
    assert cycle.decide(simulated_rework_command) == "REWORK"


# --- REWORK / REJECTED / decision mode --------------------------------------


@pytest.mark.parametrize(
    ("build", "decision"),
    [(simulated_rework_command, "REWORK"), (simulated_reject_command, "REJECTED")],
)
def test_rework_and_rejected_give_no_right(cycle, build, decision):
    cycle.apply(make_envelope())
    cycle.request_approval()
    assert cycle.decide(build) == decision
    for fn in (execute_live, replay_live):
        with pytest.raises(ApprovalNotApproved):
            cycle._gate(fn)
    with pytest.raises(ApprovalNotApproved):
        cycle.confirm()
    assert (cycle.artifacts(), cycle.confirmations()) == (0, 0)


def test_only_simulated_decisions_are_accepted(cycle):
    cycle.apply(make_envelope())
    cycle.request_approval()
    command = simulated_approve_command(cycle.session, reason_code=REASON_OWNER_APPROVE)
    with pytest.raises((DecisionModeDenied, ValidationError)):
        decide_live(
            cycle.session, cycle.store, cycle.owner, {**command, "decision_mode": "LIVE"}
        )
    with pytest.raises(ValidationError):
        cycle.confirmation(confirmation_mode="LIVE")


# --- guard wiring -----------------------------------------------------------


def test_gate_fails_closed_without_a_registered_guard(cycle, monkeypatch):
    cycle.apply(make_envelope())
    cycle.approve()
    monkeypatch.delitem(target_guard._GUARDS, TARGET_REF_ENTITY_PASSPORT)
    with pytest.raises(TargetGuardDenied, match="no guard registered"):
        cycle._gate(execute_live)
    assert cycle.artifacts() == 0


def test_approval_payload_must_describe_the_live_revision(cycle):
    cycle.apply(make_envelope())
    with pytest.raises(TargetGuardDenied, match="does not describe"):
        cycle.request_approval(
            payload_sha256=gate_sha256({**cycle.subject, "starts_at": "2027-01-01T00:00:00Z"})
        )


# --- record_simulated_confirmation ------------------------------------------


def test_client_confirmed_flag_is_not_accepted(cycle):
    cycle.apply(make_envelope())
    cycle.approve()
    for extra in ({"confirmed": True}, {"confirmed_at": "2027-01-01T00:00:00Z"}):
        with pytest.raises(ValidationError):
            cycle.confirmation(**extra)


@pytest.mark.parametrize("delivered", [False, True], ids=["outbox-only", "delivered"])
def test_confirmation_requires_processed_not_delivered(cycle, delivered):
    cycle.apply(make_envelope())
    cycle.approve()
    cycle.prepare(_second_revision())
    if delivered:
        cycle.deliver()
    with pytest.raises(RevisionNotProcessed):
        cycle.confirm()
    assert cycle.confirmations() == 0


def test_processed_is_not_approved(cycle):
    cycle.apply(make_envelope())
    cycle.request_approval()
    with pytest.raises(ApprovalNotApproved):
        cycle.confirm()
    assert cycle.confirmations() == 0


@pytest.mark.parametrize(
    ("overrides", "error"),
    [
        ({"revision_id": "p1-04-rev-0002"}, ConfirmationDenied),
        ({"payload_sha256": "0" * 64}, ConfirmationDenied),
        ({"event_ref": event_ref(issuer="m02-test-issuer-b")}, ForeignIssuerDenied),
        ({"decision_fingerprint": "0" * 64}, FingerprintMismatch),
        ({"envelope_id": "p1-04-env-unknown"}, RevisionNotProcessed),
    ],
    ids=["revision", "payload", "event_ref", "fingerprint", "envelope"],
)
def test_confirmation_requires_exact_match(cycle, overrides, error):
    cycle.apply(make_envelope())
    cycle.approve()
    with pytest.raises(error):
        cycle.confirm(**overrides)
    assert cycle.confirmations() == 0


def test_approval_of_another_target_cannot_confirm_the_passport(cycle):
    cycle.apply(make_envelope())
    create_approval_live(
        cycle.session,
        cycle.store,
        cycle.agent,
        make_approval_request(),
        m02_org_ref=m02_org_ref_a(),
    )
    cycle.decide()
    with pytest.raises(ConfirmationDenied, match="not given for this passport"):
        cycle.confirm()


def test_only_the_owner_bearer_can_confirm(cycle):
    cycle.apply(make_envelope())
    cycle.approve()
    foreign = issue_gate_bearer(cycle.session, cycle.store, tenant="B", role="owner")
    with pytest.raises(LiveAuthDenied):
        cycle.confirm(bearer=cycle.agent)
    with pytest.raises(LiveAuthDenied):
        cycle.confirm(bearer="forged-bearer")
    with pytest.raises(GateDeniedError):
        cycle.confirm(bearer=foreign)
    assert cycle.confirmations() == 0


def test_confirmation_is_recorded_once(cycle):
    cycle.apply(make_envelope())
    cycle.approve()
    cycle.confirm()
    with pytest.raises(ConfirmationDenied, match="already recorded"):
        cycle.confirm(confirmation_id="p1-04a-conf-002")
    assert cycle.confirmations() == 1
