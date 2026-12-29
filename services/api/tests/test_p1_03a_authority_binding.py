"""P1-03a: authority_basis_id must be THE signer of the legal profile + action.

Every foreign basis below shares tenant_id and organization_id with the request,
so a tenant/organization-only check would accept it.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select, text

from app.p1_03_legal_profile.models import AuthorityRegistryRow
from app.p1_03a_approval_gate.constants import (
    ACTION_GENERATE,
    ACTION_REVIEW,
    APPROVAL_A_ID,
    AUTHORITY_BASIS_A,
    AUTHORITY_BASIS_A2,
)
from app.p1_03a_approval_gate.db import (
    create_p1_03a_engine,
    init_p1_03a_integration_db,
    make_session_factory,
)
from app.p1_03a_approval_gate.errors import AuthorityBasisDenied, LegalProfileDenied
from app.p1_03a_approval_gate.fixtures import (
    SYNTHETIC_ARTIFACT_BYTES,
    SYNTHETIC_PAYLOAD,
    TARGET_VERSION_A,
    m02_org_ref_a,
    make_approval_request,
    new_session_store,
    prepare_gate_session,
    seed_same_contour_foreign_authority,
    simulated_approve_command,
)
from app.p1_03a_approval_gate.live_auth import (
    create_approval_live,
    decide_live,
    execute_live,
    issue_gate_bearer,
    replay_live,
)
from app.p1_03a_approval_gate.models import ApprovalRequestRow, AuthorityBasisBindingRow
from app.p1_03a_approval_gate.store import build_authority_basis_binding, count_artifacts


@pytest.fixture()
def env():
    engine = create_p1_03a_engine()
    init_p1_03a_integration_db(engine)
    sess = make_session_factory(engine)()
    prepare_gate_session(sess)
    seed_same_contour_foreign_authority(sess)
    sess.commit()
    store = new_session_store()
    agent = issue_gate_bearer(sess, store, tenant="A", role="agent")
    owner = issue_gate_bearer(sess, store, tenant="A", role="owner")
    try:
        yield sess, store, agent, owner
    finally:
        sess.close()
        engine.dispose()


def _create(env, **overrides):
    sess, store, agent, _owner = env
    return create_approval_live(
        sess, store, agent, make_approval_request(**overrides), m02_org_ref=m02_org_ref_a()
    )


def _approve(env):
    sess, store, _agent, owner = env
    decide_live(sess, store, owner, simulated_approve_command(sess))


def _run(env, fn):
    sess, store, agent, _owner = env
    return fn(
        sess,
        store,
        agent,
        APPROVAL_A_ID,
        idempotency_key="p1-03a-idem-basis",
        artifact_bytes=SYNTHETIC_ARTIFACT_BYTES,
        payload=SYNTHETIC_PAYLOAD,
        target_object_version=TARGET_VERSION_A,
        m02_org_ref=m02_org_ref_a(),
    )


def _rebind(sess, *, action_type: str, role: str | None = None) -> None:
    """Replace basis A with an internally consistent grant (valid digest)."""
    live = sess.scalars(
        select(AuthorityRegistryRow).where(
            AuthorityRegistryRow.signer_id == AUTHORITY_BASIS_A
        )
    ).one()
    if role is not None:
        live.role = role
    sess.delete(sess.get(AuthorityBasisBindingRow, AUTHORITY_BASIS_A))
    sess.flush()
    sess.add(build_authority_basis_binding(live, action_type=action_type, version=1))
    sess.commit()


def _swap_stored_basis(sess, **columns) -> None:
    """Tamper with the stored approval past the immutability trigger."""
    sess.execute(text("DROP TRIGGER p1_03a_forbid_approval_immutable_update"))
    assignments = ", ".join(f"{name} = :{name}" for name in columns)
    sess.execute(
        text(f"UPDATE p1_03a_approval_requests SET {assignments} WHERE approval_id = :pk"),
        {**columns, "pk": APPROVAL_A_ID},
    )
    sess.commit()


def test_foreign_basis_shares_tenant_and_organization(env):
    sess = env[0]
    own = sess.get(AuthorityBasisBindingRow, AUTHORITY_BASIS_A)
    foreign = sess.get(AuthorityBasisBindingRow, AUTHORITY_BASIS_A2)
    for column in ("tenant_id", "organization_id", "legal_entity_id", "role", "action_type"):
        assert getattr(own, column) == getattr(foreign, column)
    assert own.signer_id != foreign.signer_id


def test_create_refuses_same_org_basis_of_another_signer(env):
    with pytest.raises(AuthorityBasisDenied, match="not the signer of the legal profile"):
        _create(env, authority_basis_id=AUTHORITY_BASIS_A2)
    assert env[0].get(ApprovalRequestRow, APPROVAL_A_ID) is None


def test_reverify_refuses_same_org_basis_of_another_signer(env):
    _create(env)
    _approve(env)
    _swap_stored_basis(env[0], authority_basis_id=AUTHORITY_BASIS_A2)
    for fn in (execute_live, replay_live):
        with pytest.raises(AuthorityBasisDenied, match="not the signer of the legal profile"):
            _run(env, fn)
    assert count_artifacts(env[0]) == 0


def test_create_refuses_basis_granted_for_another_action(env):
    _rebind(env[0], action_type=ACTION_REVIEW)
    with pytest.raises(AuthorityBasisDenied, match="granted for"):
        _create(env)
    assert env[0].get(ApprovalRequestRow, APPROVAL_A_ID) is None


def test_reverify_refuses_basis_regranted_for_another_action(env):
    _create(env)
    _approve(env)
    _rebind(env[0], action_type=ACTION_REVIEW)
    with pytest.raises(AuthorityBasisDenied, match="granted for"):
        _run(env, execute_live)
    assert count_artifacts(env[0]) == 0


def test_create_refuses_role_not_permitted_for_action(env):
    _rebind(env[0], action_type=ACTION_GENERATE, role="SYNTHETIC_PD_OFFICER")
    with pytest.raises(AuthorityBasisDenied, match="may not authorize"):
        _create(env)


def test_reverify_refuses_role_not_permitted_for_action(env):
    _create(env)
    _approve(env)
    _rebind(env[0], action_type=ACTION_GENERATE, role="SYNTHETIC_PD_OFFICER")
    with pytest.raises(AuthorityBasisDenied, match="may not authorize"):
        _run(env, execute_live)
    assert count_artifacts(env[0]) == 0


def test_tampered_binding_action_breaks_digest(env):
    sess = env[0]
    sess.get(AuthorityBasisBindingRow, AUTHORITY_BASIS_A).action_type = ACTION_REVIEW
    sess.commit()
    with pytest.raises(AuthorityBasisDenied, match="digest mismatch"):
        _create(env)


def test_revoked_registry_row_refused_at_create_and_reverify(env):
    sess = env[0]
    _create(env)
    _approve(env)
    live = sess.scalars(
        select(AuthorityRegistryRow).where(
            AuthorityRegistryRow.signer_id == AUTHORITY_BASIS_A
        )
    ).one()
    live.status = "SYNTHETIC_REVOKED"
    sess.commit()
    with pytest.raises(AuthorityBasisDenied):
        _run(env, execute_live)
    with pytest.raises(AuthorityBasisDenied):
        _create(env, approval_id="p1-03a-approval-b-001")
    assert count_artifacts(sess) == 0


def test_create_refuses_unknown_legal_profile_version(env):
    with pytest.raises(LegalProfileDenied):
        _create(env, legal_profile_version=99)
