"""P1-03a: idempotent replay, key reuse conflict, concurrent race, rollback."""

from __future__ import annotations

import threading

import pytest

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
    ApprovalRevoked,
    ApproverRoleDenied,
    CrossTenantDenied,
    ExecutionAborted,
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
    scope_agent_a,
    scope_agent_b,
    scope_owner_a,
    scope_viewer_a,
    simulated_approve_command,
)
from app.p1_03a_approval_gate.live_auth import (
    execute_live,
    issue_gate_bearer,
    revoke_m02_membership,
)
from app.p1_03a_approval_gate.store import (
    _WRITE_LOCK,
    count_artifacts,
    create_approval_request,
    decide,
    execute_approved_action,
    get_approval_row,
    revoke_approval,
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
    decide(sess, simulated_approve_command(sess), scope=scope_owner_a(sess))
    sess.commit()


def _exec(sess, key: str, payload=None, artifact=None, scope=None):
    return execute_approved_action(
        sess,
        APPROVAL_A_ID,
        scope=scope if scope is not None else scope_agent_a(sess),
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
    with pytest.raises((IdempotencyConflict, PayloadTampered)):
        _exec(
            sess,
            "p1-03a-idem-reuse",
            payload={**SYNTHETIC_PAYLOAD, "note": "SYNTHETIC_OTHER"},
        )
    assert count_artifacts(sess, APPROVAL_A_ID) == 1


def test_replay_denied_for_foreign_viewer_and_revoked_actor(engine_session):
    _engine, factory, sess = engine_session
    _ready(sess)
    first = _exec(sess, "p1-03a-idem-authz-replay")
    assert first.replayed is False
    assert count_artifacts(sess, APPROVAL_A_ID) == 1

    with pytest.raises(CrossTenantDenied):
        _exec(sess, "p1-03a-idem-authz-replay", scope=scope_agent_b(sess))
    with pytest.raises(ApproverRoleDenied):
        _exec(sess, "p1-03a-idem-authz-replay", scope=scope_viewer_a(sess))
    assert count_artifacts(sess, APPROVAL_A_ID) == 1

    store = new_session_store()
    bearer = issue_gate_bearer(sess, store, tenant="A", role="agent")
    revoke_m02_membership(sess, tenant="A", role="agent")
    sess.commit()
    with pytest.raises(LiveAuthDenied):
        execute_live(
            sess,
            store,
            bearer,
            APPROVAL_A_ID,
            idempotency_key="p1-03a-idem-authz-replay",
            artifact_bytes=SYNTHETIC_ARTIFACT_BYTES,
            payload=SYNTHETIC_PAYLOAD,
            target_object_version=TARGET_VERSION_A,
            m02_org_ref=m02_org_ref_a(),
            replay=True,
        )
    sess.rollback()
    observe = factory()
    assert count_artifacts(observe, APPROVAL_A_ID) == 1
    observe.close()

    replay = _exec(sess, "p1-03a-idem-authz-replay")
    assert replay.replayed is True
    assert count_artifacts(sess, APPROVAL_A_ID) == 1


def test_concurrent_race_exactly_one_success(engine_session):
    engine, factory, sess = engine_session
    _ready(sess)

    results: list[str] = []
    barrier = threading.Barrier(2)
    agent_scope = scope_agent_a(sess)

    def worker(key: str) -> None:
        local = factory()
        try:
            barrier.wait(timeout=5)
            execute_approved_action(
                local,
                APPROVAL_A_ID,
                scope=agent_scope,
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
    observe = factory()
    assert count_artifacts(observe, APPROVAL_A_ID) == 1
    row = get_approval_row(observe, APPROVAL_A_ID)
    assert row.consumed is True
    observe.close()
    _ = engine


def test_concurrent_revoke_vs_execute_consistent_outcome(engine_session):
    engine, factory, sess = engine_session
    _ready(sess)
    barrier = threading.Barrier(2)
    outcomes: list[str] = []
    agent_scope = scope_agent_a(sess)
    owner_scope = scope_owner_a(sess)

    def executor() -> None:
        local = factory()
        try:
            barrier.wait(timeout=5)
            execute_approved_action(
                local,
                APPROVAL_A_ID,
                scope=agent_scope,
                idempotency_key="p1-03a-idem-revoke-race",
                artifact_bytes=SYNTHETIC_ARTIFACT_BYTES,
                payload=SYNTHETIC_PAYLOAD,
                target_object_version=TARGET_VERSION_A,
                m02_org_ref=m02_org_ref_a(),
            )
            outcomes.append("executed")
        except (ApprovalRevoked, Exception):
            outcomes.append("execute_denied")
        finally:
            local.close()

    def revoker() -> None:
        local = factory()
        try:
            barrier.wait(timeout=5)
            revoke_approval(local, APPROVAL_A_ID, scope=owner_scope)
            local.commit()
            outcomes.append("revoked")
        except Exception:
            outcomes.append("revoke_failed")
        finally:
            local.close()

    t1 = threading.Thread(target=executor)
    t2 = threading.Thread(target=revoker)
    t1.start()
    t2.start()
    t1.join(timeout=10)
    t2.join(timeout=10)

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
    _ = outcomes


def test_concurrent_consent_revoke_vs_execute_consistent_outcome(engine_session):
    engine, factory, sess = engine_session
    _ready(sess)
    barrier = threading.Barrier(2)
    agent_scope = scope_agent_a(sess)

    def executor() -> None:
        local = factory()
        try:
            barrier.wait(timeout=5)
            execute_approved_action(
                local,
                APPROVAL_A_ID,
                scope=agent_scope,
                idempotency_key="p1-03a-idem-consent-race",
                artifact_bytes=SYNTHETIC_ARTIFACT_BYTES,
                payload=SYNTHETIC_PAYLOAD,
                target_object_version=TARGET_VERSION_A,
                m02_org_ref=m02_org_ref_a(),
            )
        except Exception:
            pass
        finally:
            local.close()

    def revoker() -> None:
        local = factory()
        try:
            barrier.wait(timeout=5)
            with _WRITE_LOCK:
                revoke_consent(
                    local,
                    CONSENT_ID_A,
                    CONSENT_VERSION_A,
                    scope=legal_scope_a(),
                )
                local.commit()
        except Exception:
            local.rollback()
        finally:
            local.close()

    t1 = threading.Thread(target=executor)
    t2 = threading.Thread(target=revoker)
    t1.start()
    t2.start()
    t1.join(timeout=10)
    t2.join(timeout=10)

    observe = factory()
    artifacts = count_artifacts(observe, APPROVAL_A_ID)
    row = get_approval_row(observe, APPROVAL_A_ID)
    assert artifacts in {0, 1}
    if artifacts == 1:
        assert row.consumed is True and row.executed is True
    else:
        assert row.consumed is False and row.executed is False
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
