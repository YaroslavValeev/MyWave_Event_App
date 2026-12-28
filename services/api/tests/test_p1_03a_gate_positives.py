"""P1-03a: positive E2E WAIT_OWNER → SIMULATED APPROVED → execute → replay."""

from __future__ import annotations

import pytest

from app.p1_03a_approval_gate.constants import DECISION_MODE_SIMULATED, STATE_APPROVED
from app.p1_03a_approval_gate.db import (
    create_p1_03a_engine,
    init_p1_03a_integration_db,
    make_session_factory,
)
from app.p1_03a_approval_gate.fingerprint import compute_decision_fingerprint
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


def test_e2e_wait_owner_simulated_approve_reverify_execute_replay(session):
    agent = scope_agent_a(session)
    owner = scope_owner_a(session)
    created = create_approval_request(
        session,
        make_approval_request(),
        scope=agent,
        m02_org_ref=m02_org_ref_a(),
    )
    session.commit()
    assert created.status == "WAIT_OWNER"
    assert created.initiator_principal_id == agent.principal_id

    decision = decide(
        session,
        simulated_approve_command(),
        scope=owner,
    )
    session.commit()
    assert decision.decision_mode == DECISION_MODE_SIMULATED
    assert decision.decision_actor_id == owner.principal_id
    expected_fp = compute_decision_fingerprint(
        make_approval_request().model_dump(mode="python")
    )
    assert decision.decision_fingerprint == expected_fp

    row = get_approval_row(session, created.approval_id)
    assert row.status == STATE_APPROVED

    result = execute_approved_action(
        session,
        session,
        created.approval_id,
        scope=agent,
        idempotency_key="p1-03a-idem-e2e-001",
        artifact_bytes=SYNTHETIC_ARTIFACT_BYTES,
        payload=SYNTHETIC_PAYLOAD,
        target_object_version=TARGET_VERSION_A,
        m02_org_ref=m02_org_ref_a(),
    )
    assert result.replayed is False
    assert result.decision_fingerprint == expected_fp
    assert count_artifacts(session, created.approval_id) == 1

    replay = execute_approved_action(
        session,
        session,
        created.approval_id,
        scope=agent,
        idempotency_key="p1-03a-idem-e2e-001",
        artifact_bytes=SYNTHETIC_ARTIFACT_BYTES,
        payload=SYNTHETIC_PAYLOAD,
        target_object_version=TARGET_VERSION_A,
        m02_org_ref=m02_org_ref_a(),
    )
    assert replay.replayed is True
    assert replay.artifact_id == result.artifact_id
    assert count_artifacts(session, created.approval_id) == 1
    consumed = get_approval_row(session, created.approval_id)
    assert consumed.consumed is True
    assert consumed.executed is True
