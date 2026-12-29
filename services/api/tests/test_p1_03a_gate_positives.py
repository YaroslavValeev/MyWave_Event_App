"""P1-03a: positive E2E WAIT_OWNER → SIMULATED APPROVED → execute → replay."""

from __future__ import annotations

import pytest

from app.m02_test.principal import SessionStore
from app.p1_03a_approval_gate.constants import DECISION_MODE_SIMULATED, STATE_APPROVED
from app.p1_03a_approval_gate.db import (
    create_p1_03a_engine,
    init_p1_03a_integration_db,
    make_session_factory,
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
    resolve_live_scope,
)
from app.p1_03a_approval_gate.store import (
    assert_session_txn_closed,
    count_artifacts,
    get_approval_row,
    read_only_scope,
)


@pytest.fixture()
def session():
    engine = create_p1_03a_engine()
    init_p1_03a_integration_db(engine)
    factory = make_session_factory(engine)
    sess = factory()
    prepare_gate_session(sess)
    sess.commit()
    try:
        yield sess
    finally:
        sess.close()
        engine.dispose()


@pytest.fixture()
def store() -> SessionStore:
    return new_session_store()


def test_e2e_wait_owner_simulated_approve_reverify_execute_replay(session, store):
    agent_bearer = issue_gate_bearer(session, store, tenant="A", role="agent")
    owner_bearer = issue_gate_bearer(session, store, tenant="A", role="owner")
    with read_only_scope(session):
        agent_scope = resolve_live_scope(
            session, store, agent_bearer, action="p1_03a_create"
        )
        owner_scope = resolve_live_scope(
            session, store, owner_bearer, action="p1_03a_decide"
        )
    assert agent_scope.principal_id == "p1-03a-agent-a"
    assert owner_scope.principal_id == "p1-03a-owner-a"

    created = create_approval_live(
        session,
        store,
        agent_bearer,
        make_approval_request(),
        m02_org_ref=m02_org_ref_a(),
    )
    approval_id = created.approval_id
    assert created.status == "WAIT_OWNER"
    assert created.initiator_principal_id == agent_scope.principal_id
    assert_session_txn_closed(session)

    decision = decide_live(
        session,
        store,
        owner_bearer,
        simulated_approve_command(session),
    )
    assert decision.decision_mode == DECISION_MODE_SIMULATED
    assert decision.decision_actor_id == owner_scope.principal_id
    with read_only_scope(session):
        row = get_approval_row(session, approval_id)
        fingerprint = row.decision_fingerprint
        assert decision.decision_fingerprint == fingerprint
        assert row.status == STATE_APPROVED
    assert_session_txn_closed(session)

    result = execute_live(
        session,
        store,
        agent_bearer,
        approval_id,
        idempotency_key="p1-03a-idem-e2e-001",
        artifact_bytes=SYNTHETIC_ARTIFACT_BYTES,
        payload=SYNTHETIC_PAYLOAD,
        target_object_version=TARGET_VERSION_A,
        m02_org_ref=m02_org_ref_a(),
    )
    assert result.replayed is False
    assert result.decision_fingerprint == fingerprint
    assert count_artifacts(session, approval_id) == 1
    assert_session_txn_closed(session)

    replay = replay_live(
        session,
        store,
        agent_bearer,
        approval_id,
        idempotency_key="p1-03a-idem-e2e-001",
        artifact_bytes=SYNTHETIC_ARTIFACT_BYTES,
        payload=SYNTHETIC_PAYLOAD,
        target_object_version=TARGET_VERSION_A,
        m02_org_ref=m02_org_ref_a(),
    )
    assert replay.replayed is True
    assert replay.artifact_id == result.artifact_id
    assert count_artifacts(session, approval_id) == 1
    with read_only_scope(session):
        consumed = get_approval_row(session, approval_id)
        assert consumed.consumed is True
        assert consumed.executed is True
    assert_session_txn_closed(session)
