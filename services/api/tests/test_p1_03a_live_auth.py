"""P1-03a: live M02 Bearer → principal → ServerScope; revoke blocks execute/replay."""

from __future__ import annotations

import pytest

from app.p1_03a_approval_gate.constants import APPROVAL_A_ID, GATE_ACTION_EXECUTE
from app.p1_03a_approval_gate.db import (
    create_p1_03a_engine,
    init_p1_03a_integration_db,
    make_session_factory,
)
from app.p1_03a_approval_gate.errors import LiveAuthDenied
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
    resolve_live_scope,
    revoke_m02_authority,
    revoke_m02_event_role,
    revoke_m02_membership,
)
from app.p1_03a_approval_gate.models import ApprovalRequestRow
from app.p1_03a_approval_gate.store import count_artifacts


@pytest.fixture()
def live_env():
    engine = create_p1_03a_engine()
    init_p1_03a_integration_db(engine)
    factory = make_session_factory(engine)
    sess = factory()
    prepare_gate_session(sess)
    sess.commit()
    store = new_session_store()
    try:
        yield sess, store
    finally:
        sess.close()
        engine.dispose()


def _approve_live(sess, store):
    agent = issue_gate_bearer(sess, store, tenant="A", role="agent")
    owner = issue_gate_bearer(sess, store, tenant="A", role="owner")
    create_approval_live(
        sess, store, agent, make_approval_request(), m02_org_ref=m02_org_ref_a()
    )
    sess.commit()
    decide_live(sess, store, owner, simulated_approve_command(sess))
    sess.commit()
    return agent, owner


def _execute_live(sess, store, bearer, *, replay=False):
    return execute_live(
        sess,
        store,
        bearer,
        APPROVAL_A_ID,
        idempotency_key="p1-03a-idem-live-001",
        artifact_bytes=SYNTHETIC_ARTIFACT_BYTES,
        payload=SYNTHETIC_PAYLOAD,
        target_object_version=TARGET_VERSION_A,
        m02_org_ref=m02_org_ref_a(),
        replay=replay,
    )


def test_bearer_resolves_live_principal_and_server_scope(live_env):
    sess, store = live_env
    bearer = issue_gate_bearer(sess, store, tenant="A", role="agent")
    scope = resolve_live_scope(sess, store, bearer, action="p1_03a_create")
    assert scope.principal_id == "p1-03a-agent-a"
    assert scope.role == "SYNTHETIC_AGENT"
    assert scope.tenant_id == "p1-03-tenant-a"
    principal = store.get(bearer)
    assert principal is not None
    assert principal.actor.local_id == "u-a-agent-0001"


def test_revoked_session_blocks_execute(live_env):
    sess, store = live_env
    agent, _owner = _approve_live(sess, store)
    store.revoke(agent)
    with pytest.raises(LiveAuthDenied):
        _execute_live(sess, store, agent)
    assert count_artifacts(sess, APPROVAL_A_ID) == 0


def test_revoked_membership_blocks_execute_and_replay(live_env):
    sess, store = live_env
    agent, _owner = _approve_live(sess, store)
    first = _execute_live(sess, store, agent)
    assert first.replayed is False
    revoke_m02_membership(sess, tenant="A", role="agent")
    sess.commit()
    with pytest.raises(LiveAuthDenied):
        _execute_live(sess, store, agent, replay=True)
    assert count_artifacts(sess, APPROVAL_A_ID) == 1


def test_revoked_event_role_blocks_execute(live_env):
    sess, store = live_env
    agent, _owner = _approve_live(sess, store)
    revoke_m02_event_role(sess, tenant="A", role="agent")
    sess.commit()
    with pytest.raises(LiveAuthDenied):
        _execute_live(sess, store, agent)
    assert count_artifacts(sess, APPROVAL_A_ID) == 0


def test_revoked_authority_blocks_execute(live_env):
    sess, store = live_env
    agent, _owner = _approve_live(sess, store)
    revoke_m02_authority(sess, tenant="A", role="agent", action=GATE_ACTION_EXECUTE)
    sess.commit()
    with pytest.raises(LiveAuthDenied):
        _execute_live(sess, store, agent)
    assert count_artifacts(sess, APPROVAL_A_ID) == 0


def test_viewer_bearer_cannot_execute(live_env):
    sess, store = live_env
    _approve_live(sess, store)
    viewer = issue_gate_bearer(sess, store, tenant="A", role="viewer")
    with pytest.raises(LiveAuthDenied):
        _execute_live(sess, store, viewer)
    assert count_artifacts(sess, APPROVAL_A_ID) == 0
    _ = ApprovalRequestRow
