"""P1-03a: negative guards — live boundary, bindings, state, tamper, spoof."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, text

from app.p1_03_legal_profile.constants import (
    CONSENT_ID_A,
    CONSENT_VERSION_A,
    EVIDENCE_CHARTER_A,
    LEGAL_ENTITY_A,
    PD_OPERATOR_A,
    SIGNER_A,
)
from app.p1_03_legal_profile.fixtures import scope_a as legal_scope_a
from app.p1_03_legal_profile.models import (
    AuthorityRegistryRow,
    LegalEntityRegistryRow,
    PDOperatorRegistryRow,
)
from app.p1_03_legal_profile.registry import break_entity_link, revoke_evidence
from app.p1_03_legal_profile.store import revoke_consent, revoke_profile
from app.p1_03a_approval_gate.constants import (
    APPROVAL_A_ID,
    AUTHORITY_BASIS_B,
    TARGET_B,
    TARGET_VERSION_A,
)
from app.p1_03a_approval_gate.db import (
    create_p1_03a_engine,
    init_p1_03a_integration_db,
    make_session_factory,
)
from app.p1_03a_approval_gate.errors import (
    ApprovalExpired,
    ApprovalNotApproved,
    ApprovalRevoked,
    ApproverRoleDenied,
    ArtifactTampered,
    AuthorityBasisDenied,
    AuthorityDenied,
    ConsentDenied,
    CrossContourLinkDenied,
    CrossOrgDenied,
    CrossTenantDenied,
    DecisionBindingDenied,
    FingerprintMismatch,
    InvalidStateTransition,
    LegalProfileDenied,
    LiveAuthDenied,
    PayloadTampered,
    SelfApprovalDenied,
    SpoofedActorDenied,
    TargetBindingDenied,
    TargetVersionTampered,
)
from app.p1_03a_approval_gate.fixtures import (
    SYNTHETIC_ARTIFACT_BYTES,
    SYNTHETIC_PAYLOAD,
    make_approval_request,
    m02_org_ref_a,
    m02_org_ref_b,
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
    revoke_live,
)
from app.p1_03a_approval_gate.models import TargetObjectVersionRow
from app.p1_03a_approval_gate.store import assert_session_txn_closed, count_artifacts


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
        yield engine, sess, store
    finally:
        sess.close()
        engine.dispose()


@pytest.fixture()
def session(engine_session):
    return engine_session[1]


@pytest.fixture()
def store(engine_session):
    return engine_session[2]


def _bearers(session, store):
    agent = issue_gate_bearer(session, store, tenant="A", role="agent")
    owner = issue_gate_bearer(session, store, tenant="A", role="owner")
    return agent, owner


def _open_request(session, store, **overrides):
    agent, owner = _bearers(session, store)
    created = create_approval_live(
        session,
        store,
        agent,
        make_approval_request(**overrides),
        m02_org_ref=m02_org_ref_a(),
    )
    return created, agent, owner


def _approve(session, store, **overrides):
    created, agent, owner = _open_request(session, store, **overrides)
    decide_live(session, store, owner, simulated_approve_command(session))
    return created, agent, owner


def _execute(session, store, agent, **overrides):
    kwargs = dict(
        idempotency_key="p1-03a-idem-neg-001",
        artifact_bytes=SYNTHETIC_ARTIFACT_BYTES,
        payload=SYNTHETIC_PAYLOAD,
        target_object_version=TARGET_VERSION_A,
        m02_org_ref=m02_org_ref_a(),
    )
    kwargs.update(overrides)
    return execute_live(session, store, agent, APPROVAL_A_ID, **kwargs)


def test_execute_before_approval_denied(session, store):
    _created, agent, _owner = _open_request(session, store)
    with pytest.raises((ApprovalNotApproved, DecisionBindingDenied)):
        _execute(session, store, agent)
    assert count_artifacts(session, APPROVAL_A_ID) == 0
    assert_session_txn_closed(session)


def test_foreign_tenant_cannot_decide_or_execute(session, store):
    _created, _agent, _owner = _approve(session, store)
    owner_b = issue_gate_bearer(session, store, tenant="B", role="owner")
    agent_b = issue_gate_bearer(session, store, tenant="B", role="agent")
    with pytest.raises((CrossTenantDenied, LiveAuthDenied)):
        decide_live(session, store, owner_b, simulated_approve_command(session))
    with pytest.raises((CrossTenantDenied, LiveAuthDenied)):
        _execute(session, store, agent_b, m02_org_ref=m02_org_ref_b())
    assert_session_txn_closed(session)


def test_foreign_org_ref_link_mismatch_denied(session, store):
    agent = issue_gate_bearer(session, store, tenant="A", role="agent")
    with pytest.raises(CrossContourLinkDenied):
        create_approval_live(
            session,
            store,
            agent,
            make_approval_request(),
            m02_org_ref=m02_org_ref_b(),
        )
    assert_session_txn_closed(session)


def test_wrong_role_viewer_cannot_approve_or_execute(session, store):
    _created, agent, owner = _open_request(session, store)
    viewer = issue_gate_bearer(session, store, tenant="A", role="viewer")
    with pytest.raises(LiveAuthDenied):
        decide_live(session, store, viewer, simulated_approve_command(session))
    decide_live(session, store, owner, simulated_approve_command(session))
    with pytest.raises(LiveAuthDenied):
        _execute(session, store, viewer)
    assert count_artifacts(session, APPROVAL_A_ID) == 0


def test_expired_approval_denied(session, store):
    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    agent, owner = _bearers(session, store)
    create_approval_live(
        session,
        store,
        agent,
        make_approval_request(expires_at=datetime.now(timezone.utc) + timedelta(hours=1)),
        m02_org_ref=m02_org_ref_a(),
    )
    with pytest.raises(ApprovalExpired):
        decide_live(
            session,
            store,
            owner,
            simulated_approve_command(session),
            now=past + timedelta(hours=2),
        )
    assert_session_txn_closed(session)


def test_expired_live_authority_denied_at_execute(session, store):
    _created, agent, _owner = _approve(session, store)
    row = session.scalars(
        select(AuthorityRegistryRow).where(AuthorityRegistryRow.signer_id == SIGNER_A)
    ).first()
    assert row is not None
    row.valid_to = datetime.now(timezone.utc) - timedelta(seconds=1)
    session.commit()
    with pytest.raises((AuthorityDenied, AuthorityBasisDenied)):
        _execute(session, store, agent)
    assert_session_txn_closed(session)


def test_revoked_authority_denied_at_execute(session, store):
    _created, agent, _owner = _approve(session, store)
    row = session.scalars(
        select(AuthorityRegistryRow).where(AuthorityRegistryRow.signer_id == SIGNER_A)
    ).first()
    assert row is not None
    row.status = "REVOKED"
    session.commit()
    with pytest.raises((AuthorityDenied, AuthorityBasisDenied)):
        _execute(session, store, agent)


def test_revoked_consent_denied_at_execute(session, store):
    _created, agent, _owner = _approve(session, store)
    revoke_consent(
        session,
        CONSENT_ID_A,
        CONSENT_VERSION_A,
        scope=legal_scope_a(),
    )
    session.commit()
    with pytest.raises(ConsentDenied):
        _execute(session, store, agent)


def test_revoked_legal_profile_denied_at_execute(session, store):
    _created, agent, _owner = _approve(session, store)
    revoke_profile(
        session,
        "p1-03-profile-a",
        scope=legal_scope_a(),
        reason="SYNTHETIC_OWNER_REVOKE",
    )
    session.commit()
    with pytest.raises(LegalProfileDenied):
        _execute(session, store, agent)


def test_revoked_evidence_denied_at_execute(session, store):
    _created, agent, _owner = _approve(session, store)
    revoke_evidence(session, EVIDENCE_CHARTER_A)
    session.commit()
    with pytest.raises(LegalProfileDenied):
        _execute(session, store, agent)


def test_revoked_legal_entity_denied_at_execute(session, store):
    _created, agent, _owner = _approve(session, store)
    row = session.get(LegalEntityRegistryRow, LEGAL_ENTITY_A)
    assert row is not None
    row.status = "REVOKED"
    session.commit()
    with pytest.raises(LegalProfileDenied):
        _execute(session, store, agent)


def test_revoked_pd_operator_denied_at_execute(session, store):
    _created, agent, _owner = _approve(session, store)
    row = session.get(PDOperatorRegistryRow, PD_OPERATOR_A)
    assert row is not None
    row.status = "REVOKED"
    session.commit()
    with pytest.raises(LegalProfileDenied):
        _execute(session, store, agent)


def test_broken_entity_link_denied_at_execute(session, store):
    _created, agent, _owner = _approve(session, store)
    break_entity_link(
        session,
        legal_entity_id=LEGAL_ENTITY_A,
        organization_id="p1-03-org-a",
        pd_operator_id=PD_OPERATOR_A,
        tenant_id="p1-03-tenant-a",
    )
    session.commit()
    with pytest.raises(LegalProfileDenied):
        _execute(session, store, agent)


def test_changed_signer_role_denied_at_execute(session, store):
    _created, agent, _owner = _approve(session, store)
    row = session.scalars(
        select(AuthorityRegistryRow).where(AuthorityRegistryRow.signer_id == SIGNER_A)
    ).first()
    assert row is not None
    row.role = "SYNTHETIC_ORG_ADMIN"
    session.commit()
    with pytest.raises((AuthorityDenied, AuthorityBasisDenied)):
        _execute(session, store, agent)


def test_rejected_and_rework_cannot_execute(session, store):
    _created, agent, owner = _open_request(session, store)
    decide_live(session, store, owner, simulated_reject_command(session))
    with pytest.raises((ApprovalNotApproved, DecisionBindingDenied)):
        _execute(session, store, agent)

    engine = create_p1_03a_engine()
    init_p1_03a_integration_db(engine)
    factory = make_session_factory(engine)
    other = factory()
    prepare_gate_session(other)
    other.commit()
    other_store = new_session_store()
    other_agent = issue_gate_bearer(other, other_store, tenant="A", role="agent")
    other_owner = issue_gate_bearer(other, other_store, tenant="A", role="owner")
    create_approval_live(
        other,
        other_store,
        other_agent,
        make_approval_request(),
        m02_org_ref=m02_org_ref_a(),
    )
    decide_live(other, other_store, other_owner, simulated_rework_command(other))
    with pytest.raises((ApprovalNotApproved, DecisionBindingDenied)):
        execute_live(
            other,
            other_store,
            other_agent,
            APPROVAL_A_ID,
            idempotency_key="p1-03a-idem-rework",
            artifact_bytes=SYNTHETIC_ARTIFACT_BYTES,
            payload=SYNTHETIC_PAYLOAD,
            target_object_version=TARGET_VERSION_A,
            m02_org_ref=m02_org_ref_a(),
        )
    other.close()
    engine.dispose()


def test_agent_self_approval_and_spoofed_actor_denied(session, store):
    agent_owner = issue_gate_bearer(session, store, tenant="A", role="owner")
    create_approval_live(
        session,
        store,
        agent_owner,
        make_approval_request(
            initiator_principal_id="p1-03a-owner-a",
            assigned_approver_principal_id="p1-03a-owner-a",
        ),
        m02_org_ref=m02_org_ref_a(),
    )
    with pytest.raises(SelfApprovalDenied):
        decide_live(session, store, agent_owner, simulated_approve_command(session))

    engine = create_p1_03a_engine()
    init_p1_03a_integration_db(engine)
    factory = make_session_factory(engine)
    other = factory()
    prepare_gate_session(other)
    other.commit()
    other_store = new_session_store()
    other_agent = issue_gate_bearer(other, other_store, tenant="A", role="agent")
    other_owner = issue_gate_bearer(other, other_store, tenant="A", role="owner")
    create_approval_live(
        other,
        other_store,
        other_agent,
        make_approval_request(),
        m02_org_ref=m02_org_ref_a(),
    )
    with pytest.raises(LiveAuthDenied):
        decide_live(other, other_store, other_agent, simulated_approve_command(other))
    with pytest.raises(SpoofedActorDenied):
        decide_live(
            other,
            other_store,
            other_owner,
            simulated_approve_command(other),
            client_actor_id="p1-03a-owner-a",
        )
    other.close()
    engine.dispose()


def test_tamper_artifact_payload_target_after_approval(session, store):
    _created, agent, _owner = _approve(session, store)
    with pytest.raises(ArtifactTampered):
        _execute(
            session,
            store,
            agent,
            artifact_bytes=b"SYNTHETIC_TRAINING_ARTIFACT_TAMPERED",
        )
    with pytest.raises(PayloadTampered):
        _execute(
            session,
            store,
            agent,
            payload={**SYNTHETIC_PAYLOAD, "note": "SYNTHETIC_CHANGED"},
        )
    with pytest.raises(TargetVersionTampered):
        _execute(session, store, agent, target_object_version="v2")
    assert_session_txn_closed(session)


def test_live_target_version_change_denied(session, store):
    _created, agent, _owner = _approve(session, store)
    live = session.scalars(
        select(TargetObjectVersionRow).where(
            TargetObjectVersionRow.target_object_ref == "p1-03a-target-training-a"
        )
    ).first()
    assert live is not None
    live.target_object_version = "v2"
    session.commit()
    with pytest.raises(TargetVersionTampered):
        _execute(session, store, agent)


def test_target_object_from_foreign_contour_denied(session, store):
    """A → TARGET_B: approval in contour A referencing target bound only to B."""
    agent = issue_gate_bearer(session, store, tenant="A", role="agent")
    with pytest.raises(TargetBindingDenied):
        create_approval_live(
            session,
            store,
            agent,
            make_approval_request(target_object_ref=TARGET_B),
            m02_org_ref=m02_org_ref_a(),
        )
    assert count_artifacts(session, APPROVAL_A_ID) == 0
    assert_session_txn_closed(session)


def test_authority_basis_from_foreign_contour_denied(session, store):
    """A → AUTHORITY_BASIS_B: approval referencing foreign signer/basis."""
    agent = issue_gate_bearer(session, store, tenant="A", role="agent")
    with pytest.raises(AuthorityBasisDenied):
        create_approval_live(
            session,
            store,
            agent,
            make_approval_request(authority_basis_id=AUTHORITY_BASIS_B),
            m02_org_ref=m02_org_ref_a(),
        )
    assert_session_txn_closed(session)


def test_authority_basis_wrong_version_digest_denied_at_execute(session, store):
    _created, agent, _owner = _approve(session, store)
    from app.p1_03a_approval_gate.models import AuthorityBasisBindingRow

    binding = session.get(AuthorityBasisBindingRow, SIGNER_A)
    assert binding is not None
    binding.version = binding.version + 1
    binding.digest = "0" * 64
    session.commit()
    with pytest.raises(AuthorityBasisDenied):
        _execute(session, store, agent)
    assert count_artifacts(session, APPROVAL_A_ID) == 0


def test_revoked_approval_cannot_execute(session, store):
    _created, agent, owner = _approve(session, store)
    revoke_live(session, store, owner, APPROVAL_A_ID)
    with pytest.raises(ApprovalRevoked):
        _execute(session, store, agent)
    assert count_artifacts(session, APPROVAL_A_ID) == 0
    assert_session_txn_closed(session)


def test_invalid_transition_after_reject(session, store):
    _created, _agent, owner = _open_request(session, store)
    decide_live(session, store, owner, simulated_reject_command(session))
    with pytest.raises(InvalidStateTransition):
        decide_live(session, store, owner, simulated_approve_command(session))


def test_cross_contour_typed_ref_required(session, store):
    agent = issue_gate_bearer(session, store, tenant="A", role="agent")
    with pytest.raises(CrossContourLinkDenied):
        create_approval_live(
            session,
            store,
            agent,
            make_approval_request(),
            m02_org_ref={
                "issuer": "m02-test-issuer-a",
                "entity_type": "organization_id",
                "local_id": "unknown-org",
                "tenant_id": "m02-test-tenant-a",
            },
        )


def test_owner_b_scope_org_mismatch_on_tenant_a_request(session, store):
    _created, _agent, _owner = _open_request(session, store)
    owner_b = issue_gate_bearer(session, store, tenant="B", role="owner")
    with pytest.raises((CrossTenantDenied, CrossOrgDenied, LiveAuthDenied)):
        decide_live(session, store, owner_b, simulated_approve_command(session))


def test_wrong_expected_fingerprint_denied(session, store):
    _created, _agent, owner = _open_request(session, store)
    cmd = simulated_approve_command(session)
    cmd["expected_fingerprint"] = "a" * 64
    with pytest.raises(FingerprintMismatch):
        decide_live(session, store, owner, cmd)


def test_tamper_expires_at_blocked_by_trigger(engine_session):
    engine, session, store = engine_session
    _open_request(session, store)
    with pytest.raises(Exception):
        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE p1_03a_approval_requests "
                    "SET expires_at = '2099-01-01T00:00:00Z'"
                )
            )


def test_tamper_assigned_approver_blocked_by_trigger(engine_session):
    engine, session, store = engine_session
    _open_request(session, store)
    with pytest.raises(Exception):
        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE p1_03a_approval_requests "
                    "SET assigned_approver_principal_id = 'p1-03a-owner-b'"
                )
            )


def test_forge_approved_without_decision_row_blocked(engine_session):
    engine, session, store = engine_session
    _created, agent, _owner = _open_request(session, store)
    with pytest.raises(Exception):
        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE p1_03a_approval_requests SET status = 'APPROVED' "
                    "WHERE approval_id = 'p1-03a-approval-a-001'"
                )
            )
    with pytest.raises((ApprovalNotApproved, DecisionBindingDenied)):
        _execute(session, store, agent)
    _ = ApproverRoleDenied
