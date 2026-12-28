"""P1-03a: idempotent replay, key reuse conflict, concurrent race, rollback."""

from __future__ import annotations

import threading

import pytest

from app.p1_03a_approval_gate.constants import APPROVAL_A_ID
from app.p1_03a_approval_gate.db import (
    create_p1_03a_engine,
    init_p1_03a_integration_db,
    make_session_factory,
)
from app.p1_03a_approval_gate.errors import ExecutionAborted, IdempotencyConflict
from app.p1_03a_approval_gate.fixtures import (
    SYNTHETIC_ARTIFACT_BYTES,
    SYNTHETIC_PAYLOAD,
    TARGET_VERSION_A,
    make_approval_request,
    m02_org_ref_a,
    prepare_gate_session,
    scope_agent_a,
    scope_owner_a,
    simulated_approve_command,
)
from app.p1_03a_approval_gate.store import (
    count_artifacts,
    create_approval_request,
    decide,
    execute_approved_action,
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
    try:
        yield engine, factory, sess
    finally:
        sess.close()
        engine.dispose()


def _ready(sess):
    create_approval_request(
        sess,
        make_approval_request(),
        scope=scope_agent_a(sess),
        m02_org_ref=m02_org_ref_a(),
    )
    sess.commit()
    decide(sess, simulated_approve_command(), scope=scope_owner_a(sess))
    sess.commit()


def _exec(sess, key: str, payload=None, artifact=None):
    return execute_approved_action(
        sess,
        sess,
        APPROVAL_A_ID,
        scope=scope_agent_a(sess),
        idempotency_key=key,
        artifact_bytes=artifact if artifact is not None else SYNTHETIC_ARTIFACT_BYTES,
        payload=payload if payload is not None else SYNTHETIC_PAYLOAD,
        target_object_version=TARGET_VERSION_A,
        m02_org_ref=m02_org_ref_a(),
    )


def test_idempotent_replay_keeps_single_artifact(engine_session):
    _engine, _factory, sess = engine_session
    _ready(sess)
    first = _exec(sess, "p1-03a-idem-replay")
    second = _exec(sess, "p1-03a-idem-replay")
    assert first.replayed is False
    assert second.replayed is True
    assert first.artifact_id == second.artifact_id
    assert count_artifacts(sess, APPROVAL_A_ID) == 1


def test_idempotency_key_reuse_with_modified_payload_conflicts(engine_session):
    _engine, _factory, sess = engine_session
    _ready(sess)
    _exec(sess, "p1-03a-idem-reuse")
    with pytest.raises(IdempotencyConflict):
        _exec(
            sess,
            "p1-03a-idem-reuse",
            payload={**SYNTHETIC_PAYLOAD, "note": "SYNTHETIC_OTHER"},
        )
    assert count_artifacts(sess, APPROVAL_A_ID) == 1


def test_concurrent_race_exactly_one_success(engine_session):
    engine, factory, sess = engine_session
    _ready(sess)

    results: list[str] = []
    barrier = threading.Barrier(2)

    def worker(key: str) -> None:
        local = factory()
        try:
            barrier.wait(timeout=5)
            execute_approved_action(
                local,
                local,
                APPROVAL_A_ID,
                scope=scope_agent_a(local),
                idempotency_key=key,
                artifact_bytes=SYNTHETIC_ARTIFACT_BYTES,
                payload=SYNTHETIC_PAYLOAD,
                target_object_version=TARGET_VERSION_A,
                m02_org_ref=m02_org_ref_a(),
            )
            results.append("ok")
        except IdempotencyConflict:
            results.append("conflict")
        finally:
            local.close()

    t1 = threading.Thread(target=worker, args=("p1-03a-idem-race-1",))
    t2 = threading.Thread(target=worker, args=("p1-03a-idem-race-2",))
    t1.start()
    t2.start()
    t1.join(timeout=10)
    t2.join(timeout=10)
    assert sorted(results) == ["conflict", "ok"]
    # New session to observe committed state.
    observe = factory()
    assert count_artifacts(observe, APPROVAL_A_ID) == 1
    row = get_approval_row(observe, APPROVAL_A_ID)
    assert row.consumed is True
    observe.close()
    _ = engine


def test_mid_execution_failure_rolls_back_then_retry_succeeds(engine_session):
    _engine, _factory, sess = engine_session
    _ready(sess)

    def boom() -> None:
        raise ExecutionAborted("injected mid-execution failure")

    with pytest.raises(ExecutionAborted):
        execute_approved_action(
            sess,
            sess,
            APPROVAL_A_ID,
            scope=scope_agent_a(sess),
            idempotency_key="p1-03a-idem-fail",
            artifact_bytes=SYNTHETIC_ARTIFACT_BYTES,
            payload=SYNTHETIC_PAYLOAD,
            target_object_version=TARGET_VERSION_A,
            m02_org_ref=m02_org_ref_a(),
            fail_mid_execution=boom,
        )
    assert count_artifacts(sess, APPROVAL_A_ID) == 0
    row = get_approval_row(sess, APPROVAL_A_ID)
    assert row.consumed is False
    assert row.executed is False

    retry = _exec(sess, "p1-03a-idem-fail")
    assert retry.replayed is False
    assert count_artifacts(sess, APPROVAL_A_ID) == 1
