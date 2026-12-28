"""P1-03a: idempotent replay, key reuse conflict, revoke races, rollback."""

from __future__ import annotations

import threading

import pytest
from sqlalchemy.exc import OperationalError

from app.p1_03_legal_profile.constants import CONSENT_ID_A, CONSENT_VERSION_A
from app.p1_03_legal_profile.fixtures import scope_a as legal_scope_a
from app.p1_03_legal_profile.store import revoke_consent
from app.p1_03a_approval_gate.constants import APPROVAL_A_ID
from app.p1_03a_approval_gate.db import (
    create_p1_03a_engine,
    init_p1_03a_integration_db,
    make_session_factory,
)
from app.p1_03a_approval_gate.errors import (
    AlreadyExecutedUseReplay,
    ApprovalRevoked,
    ConsentDenied,
    ExecutionAborted,
    GateDeniedError,
    IdempotencyConflict,
    LiveAuthDenied,
    PayloadTampered,
)
from app.p1_03a_approval_gate.fixtures import (
    SYNTHETIC_ARTIFACT_BYTES,
    SYNTHETIC_PAYLOAD,
    TARGET_VERSION_A,
    make_approval_request,
    m02_org_ref_a,
    new_session_store,
    prepare_gate_session,
    simulated_approve_command,
)
from app.p1_03a_approval_gate.live_auth import (
    create_approval_live,
    decide_live,
    execute_live,
    issue_gate_bearer,
    replay_live,
    revoke_live,
    revoke_m02_membership,
)
from app.p1_03a_approval_gate.store import (
    _WRITE_LOCK,
    assert_session_txn_closed,
    begin_controlled_transaction,
    complete_controlled_transaction,
    count_artifacts,
    get_approval_row,
)


@pytest.fixture()
def engine_session():
    engine = create_p1_03a_engine()
    init_p1_03a_integration_db(engine)
    factory = make_session_factory(engine)
    sess = factory()
    prepare_gate_session(sess)
    sess.commit()
    store = new_session_store()
    try:
        yield engine, factory, sess, store
    finally:
        sess.close()
        engine.dispose()


def _ready(sess, store):
    agent = issue_gate_bearer(sess, store, tenant="A", role="agent")
    owner = issue_gate_bearer(sess, store, tenant="A", role="owner")
    create_approval_live(
        sess,
        store,
        agent,
        make_approval_request(),
        m02_org_ref=m02_org_ref_a(),
    )
    decide_live(sess, store, owner, simulated_approve_command(sess))
    return agent, owner


def _exec(sess, store, agent, key: str, payload=None, artifact=None):
    return execute_live(
        sess,
        store,
        agent,
        APPROVAL_A_ID,
        idempotency_key=key,
        artifact_bytes=artifact if artifact is not None else SYNTHETIC_ARTIFACT_BYTES,
        payload=payload if payload is not None else SYNTHETIC_PAYLOAD,
        target_object_version=TARGET_VERSION_A,
        m02_org_ref=m02_org_ref_a(),
    )


def _replay(sess, store, agent, key: str):
    return replay_live(
        sess,
        store,
        agent,
        APPROVAL_A_ID,
        idempotency_key=key,
        artifact_bytes=SYNTHETIC_ARTIFACT_BYTES,
        payload=SYNTHETIC_PAYLOAD,
        target_object_version=TARGET_VERSION_A,
        m02_org_ref=m02_org_ref_a(),
    )


def test_idempotent_replay_keeps_single_artifact(engine_session):
    _engine, _factory, sess, store = engine_session
    agent, _owner = _ready(sess, store)
    first = _exec(sess, store, agent, "p1-03a-idem-replay")
    with pytest.raises(AlreadyExecutedUseReplay):
        _exec(sess, store, agent, "p1-03a-idem-replay")
    second = _replay(sess, store, agent, "p1-03a-idem-replay")
    assert first.replayed is False
    assert second.replayed is True
    assert first.artifact_id == second.artifact_id
    assert count_artifacts(sess, APPROVAL_A_ID) == 1
    assert_session_txn_closed(sess)


def test_idempotency_key_reuse_with_modified_payload_conflicts(engine_session):
    _engine, _factory, sess, store = engine_session
    agent, _owner = _ready(sess, store)
    _exec(sess, store, agent, "p1-03a-idem-reuse")
    with pytest.raises((IdempotencyConflict, PayloadTampered, AlreadyExecutedUseReplay)):
        _exec(
            sess,
            store,
            agent,
            "p1-03a-idem-reuse",
            payload={**SYNTHETIC_PAYLOAD, "note": "SYNTHETIC_OTHER"},
        )
    assert count_artifacts(sess, APPROVAL_A_ID) == 1


def test_replay_denied_for_foreign_viewer_and_revoked_actor(engine_session):
    """All checks go through live-principal boundary — never stale ServerScope/_exec."""
    _engine, factory, sess, store = engine_session
    agent, _owner = _ready(sess, store)
    first = _exec(sess, store, agent, "p1-03a-idem-authz-replay")
    assert first.replayed is False
    assert count_artifacts(sess, APPROVAL_A_ID) == 1

    agent_b = issue_gate_bearer(sess, store, tenant="B", role="agent")
    viewer = issue_gate_bearer(sess, store, tenant="A", role="viewer")
    with pytest.raises((LiveAuthDenied, GateDeniedError)):
        _replay(sess, store, agent_b, "p1-03a-idem-authz-replay")
    with pytest.raises((LiveAuthDenied, GateDeniedError)):
        _replay(sess, store, viewer, "p1-03a-idem-authz-replay")
    assert count_artifacts(sess, APPROVAL_A_ID) == 1

    revoke_m02_membership(sess, tenant="A", role="agent")
    sess.commit()
    with pytest.raises(LiveAuthDenied):
        _replay(sess, store, agent, "p1-03a-idem-authz-replay")
    assert_session_txn_closed(sess)

    observe = factory()
    assert count_artifacts(observe, APPROVAL_A_ID) == 1
    observe.close()

    # Fresh authorized agent (new membership would be needed — membership revoked,
    # so re-issue alone is not enough). Confirm count stays 1.
    assert count_artifacts(sess, APPROVAL_A_ID) == 1


def test_concurrent_race_exactly_one_success(engine_session):
    engine, factory, sess, store = engine_session
    agent, _owner = _ready(sess, store)

    results: list[str] = []
    errors: list[type] = []
    barrier = threading.Barrier(2)

    def worker(key: str) -> None:
        local = factory()
        try:
            barrier.wait(timeout=5)
            execute_live(
                local,
                store,
                agent,
                APPROVAL_A_ID,
                idempotency_key=key,
                artifact_bytes=SYNTHETIC_ARTIFACT_BYTES,
                payload=SYNTHETIC_PAYLOAD,
                target_object_version=TARGET_VERSION_A,
                m02_org_ref=m02_org_ref_a(),
            )
            results.append("ok")
        except (IdempotencyConflict, AlreadyExecutedUseReplay) as exc:
            results.append("conflict")
            errors.append(type(exc))
        finally:
            local.close()

    t1 = threading.Thread(target=worker, args=("p1-03a-idem-race-1",))
    t2 = threading.Thread(target=worker, args=("p1-03a-idem-race-2",))
    t1.start()
    t2.start()
    t1.join(timeout=10)
    t2.join(timeout=10)
    assert sorted(results) == ["conflict", "ok"]
    assert errors
    observe = factory()
    assert count_artifacts(observe, APPROVAL_A_ID) == 1
    row = get_approval_row(observe, APPROVAL_A_ID)
    assert row.consumed is True
    observe.close()
    _ = engine


def test_revoke_commits_first_then_execute_refused(engine_session):
    """Sequence 1: revocation commits first → subsequent execution refused."""
    _engine, _factory, sess, store = engine_session
    agent, owner = _ready(sess, store)
    revoke_live(sess, store, owner, APPROVAL_A_ID)
    row = get_approval_row(sess, APPROVAL_A_ID)
    assert row.revoked is True
    with pytest.raises(ApprovalRevoked):
        _exec(sess, store, agent, "p1-03a-idem-revoke-seq1")
    assert count_artifacts(sess, APPROVAL_A_ID) == 0
    assert_session_txn_closed(sess)


def test_execute_commits_first_then_revoke_keeps_artifact(engine_session):
    """Sequence 2: execution commits first → revoke marks revoked; artifact intact."""
    _engine, _factory, sess, store = engine_session
    agent, owner = _ready(sess, store)
    first = _exec(sess, store, agent, "p1-03a-idem-revoke-seq2")
    assert first.replayed is False
    assert count_artifacts(sess, APPROVAL_A_ID) == 1
    revoke_live(sess, store, owner, APPROVAL_A_ID)
    row = get_approval_row(sess, APPROVAL_A_ID)
    assert row.revoked is True
    assert count_artifacts(sess, APPROVAL_A_ID) == 1
    with pytest.raises(ApprovalRevoked):
        _exec(sess, store, agent, "p1-03a-idem-revoke-seq2-b")
    with pytest.raises(ApprovalRevoked):
        _replay(sess, store, agent, "p1-03a-idem-revoke-seq2")
    assert count_artifacts(sess, APPROVAL_A_ID) == 1
    assert_session_txn_closed(sess)


def test_consent_revoke_commits_first_then_execute_refused(engine_session):
    _engine, _factory, sess, store = engine_session
    agent, _owner = _ready(sess, store)
    with _WRITE_LOCK:
        begin_controlled_transaction(sess)
        try:
            revoke_consent(
                sess,
                CONSENT_ID_A,
                CONSENT_VERSION_A,
                scope=legal_scope_a(),
            )
            complete_controlled_transaction(sess, commit=True)
        except Exception:
            complete_controlled_transaction(sess, commit=False)
            raise
    with pytest.raises(ConsentDenied):
        _exec(sess, store, agent, "p1-03a-idem-consent-seq1")
    assert count_artifacts(sess, APPROVAL_A_ID) == 0
    assert_session_txn_closed(sess)


def test_execute_commits_first_then_consent_revoke_keeps_artifact(engine_session):
    _engine, _factory, sess, store = engine_session
    agent, _owner = _ready(sess, store)
    first = _exec(sess, store, agent, "p1-03a-idem-consent-seq2")
    assert first.replayed is False
    assert count_artifacts(sess, APPROVAL_A_ID) == 1
    with _WRITE_LOCK:
        begin_controlled_transaction(sess)
        try:
            revoke_consent(
                sess,
                CONSENT_ID_A,
                CONSENT_VERSION_A,
                scope=legal_scope_a(),
            )
            complete_controlled_transaction(sess, commit=True)
        except Exception:
            complete_controlled_transaction(sess, commit=False)
            raise
    with pytest.raises(ConsentDenied):
        _replay(sess, store, agent, "p1-03a-idem-consent-seq2")
    assert count_artifacts(sess, APPROVAL_A_ID) == 1
    assert_session_txn_closed(sess)


def test_two_session_lock_serialization_exact_exceptions(engine_session):
    """Barrier race: exact GateDeniedError / OperationalError only — never swallowed."""
    engine, factory, sess, store = engine_session
    agent, owner = _ready(sess, store)
    barrier = threading.Barrier(2)
    outcomes: list[tuple[str, type | None]] = []

    def executor() -> None:
        local = factory()
        try:
            barrier.wait(timeout=5)
            execute_live(
                local,
                store,
                agent,
                APPROVAL_A_ID,
                idempotency_key="p1-03a-idem-lock-race",
                artifact_bytes=SYNTHETIC_ARTIFACT_BYTES,
                payload=SYNTHETIC_PAYLOAD,
                target_object_version=TARGET_VERSION_A,
                m02_org_ref=m02_org_ref_a(),
            )
            outcomes.append(("executed", None))
        except GateDeniedError as exc:
            outcomes.append(("execute_denied", type(exc)))
        except OperationalError as exc:
            outcomes.append(("execute_busy", type(exc)))
        finally:
            local.close()

    def revoker() -> None:
        local = factory()
        try:
            barrier.wait(timeout=5)
            revoke_live(local, store, owner, APPROVAL_A_ID)
            outcomes.append(("revoked", None))
        except GateDeniedError as exc:
            outcomes.append(("revoke_denied", type(exc)))
        except OperationalError as exc:
            outcomes.append(("revoke_busy", type(exc)))
        finally:
            local.close()

    t1 = threading.Thread(target=executor)
    t2 = threading.Thread(target=revoker)
    t1.start()
    t2.start()
    t1.join(timeout=10)
    t2.join(timeout=10)

    labels = {label for label, _exc_type in outcomes}
    assert "executed" in labels or "execute_denied" in labels or "execute_busy" in labels
    assert "revoked" in labels or "revoke_denied" in labels or "revoke_busy" in labels
    for label, exc_type in outcomes:
        if label.endswith("_denied"):
            assert exc_type is not None and issubclass(exc_type, GateDeniedError)
        if label.endswith("_busy"):
            assert exc_type is OperationalError

    observe = factory()
    artifacts = count_artifacts(observe, APPROVAL_A_ID)
    row = get_approval_row(observe, APPROVAL_A_ID)
    assert artifacts in {0, 1}
    if artifacts == 1:
        assert row.consumed is True
        assert row.executed is True
    else:
        assert row.consumed is False
        assert row.executed is False
        assert row.revoked is True
    observe.close()
    _ = engine


def test_session_not_left_open_after_execute_replay_deny(engine_session):
    _engine, _factory, sess, store = engine_session
    agent, _owner = _ready(sess, store)
    _exec(sess, store, agent, "p1-03a-idem-txn-closed")
    assert_session_txn_closed(sess)
    _replay(sess, store, agent, "p1-03a-idem-txn-closed")
    assert_session_txn_closed(sess)
    with pytest.raises(AlreadyExecutedUseReplay):
        _exec(sess, store, agent, "p1-03a-idem-txn-closed")
    assert_session_txn_closed(sess)


def test_mid_execution_failure_rolls_back_then_retry_succeeds(engine_session):
    _engine, _factory, sess, store = engine_session
    agent, _owner = _ready(sess, store)

    def boom() -> None:
        raise ExecutionAborted("injected mid-execution failure")

    with pytest.raises(ExecutionAborted):
        execute_live(
            sess,
            store,
            agent,
            APPROVAL_A_ID,
            idempotency_key="p1-03a-idem-fail",
            artifact_bytes=SYNTHETIC_ARTIFACT_BYTES,
            payload=SYNTHETIC_PAYLOAD,
            target_object_version=TARGET_VERSION_A,
            m02_org_ref=m02_org_ref_a(),
            fail_mid_execution=boom,
        )
    assert_session_txn_closed(sess)
    assert count_artifacts(sess, APPROVAL_A_ID) == 0
    row = get_approval_row(sess, APPROVAL_A_ID)
    assert row.consumed is False
    assert row.executed is False

    retry = _exec(sess, store, agent, "p1-03a-idem-fail")
    assert retry.replayed is False
    assert count_artifacts(sess, APPROVAL_A_ID) == 1
    assert_session_txn_closed(sess)
