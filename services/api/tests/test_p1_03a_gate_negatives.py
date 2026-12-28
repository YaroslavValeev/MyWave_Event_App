"""P1-03a: negative guards — scope, state, live re-verify, tamper, spoof."""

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
from app.p1_03a_approval_gate.constants import APPROVAL_A_ID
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
    AuthorityDenied,
    ConsentDenied,
    CrossContourLinkDenied,
    CrossOrgDenied,
    CrossTenantDenied,
    DecisionBindingDenied,
    FingerprintMismatch,
    InvalidStateTransition,
    LegalProfileDenied,
    PayloadTampered,
    SelfApprovalDenied,
    SpoofedActorDenied,
    TargetVersionTampered,
)
from app.p1_03a_approval_gate.fixtures import (
    SYNTHETIC_ARTIFACT_BYTES,
    SYNTHETIC_PAYLOAD,
    TARGET_VERSION_A,
    make_approval_request,
    m02_org_ref_a,
    m02_org_ref_b,
    prepare_gate_session,
    scope_agent_a,
    scope_agent_b,
    scope_owner_a,
    scope_owner_b,
    scope_viewer_a,
    simulated_approve_command,
    simulated_reject_command,
    simulated_rework_command,
)
from app.p1_03a_approval_gate.models import TargetObjectVersionRow
from app.p1_03a_approval_gate.store import (
    create_approval_request,
    decide,
    execute_approved_action,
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
        yield engine, sess
    finally:
        sess.close()
        engine.dispose()


@pytest.fixture()
def session(engine_session):
    return engine_session[1]


def _open_request(session):
    created = create_approval_request(
        session,
        make_approval_request(),
        scope=scope_agent_a(session),
        m02_org_ref=m02_org_ref_a(),
    )
    session.commit()
    return created


def _approve(session):
    created = _open_request(session)
    decide(session, simulated_approve_command(session), scope=scope_owner_a(session))
    session.commit()
    return created


def _execute(session, **overrides):
    kwargs = dict(
        scope=scope_agent_a(session),
        idempotency_key="p1-03a-idem-neg-001",
        artifact_bytes=SYNTHETIC_ARTIFACT_BYTES,
        payload=SYNTHETIC_PAYLOAD,
        target_object_version=TARGET_VERSION_A,
        m02_org_ref=m02_org_ref_a(),
    )
    kwargs.update(overrides)
    return execute_approved_action(session, APPROVAL_A_ID, **kwargs)


def test_execute_before_approval_denied(session):
    _open_request(session)
    with pytest.raises((ApprovalNotApproved, DecisionBindingDenied)):
        _execute(session)


def test_foreign_tenant_cannot_decide_or_execute(session):
    _approve(session)
    with pytest.raises(CrossTenantDenied):
        decide(session, simulated_approve_command(session), scope=scope_owner_b(session))
    with pytest.raises(CrossTenantDenied):
        _execute(session, scope=scope_agent_b(session), m02_org_ref=m02_org_ref_b())


def test_foreign_org_ref_link_mismatch_denied(session):
    with pytest.raises(CrossContourLinkDenied):
        create_approval_request(
            session,
            make_approval_request(),
            scope=scope_agent_a(session),
            m02_org_ref=m02_org_ref_b(),
        )


def test_wrong_role_viewer_cannot_approve_or_execute(session):
    _open_request(session)
    with pytest.raises(ApproverRoleDenied):
        decide(session, simulated_approve_command(session), scope=scope_viewer_a(session))
    decide(session, simulated_approve_command(session), scope=scope_owner_a(session))
    session.commit()
    with pytest.raises(ApproverRoleDenied):
        _execute(session, scope=scope_viewer_a(session))


def test_expired_approval_denied(session):
    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    create_approval_request(
        session,
        make_approval_request(expires_at=datetime.now(timezone.utc) + timedelta(hours=1)),
        scope=scope_agent_a(session),
        m02_org_ref=m02_org_ref_a(),
    )
    session.commit()
    with pytest.raises(ApprovalExpired):
        decide(
            session,
            simulated_approve_command(session),
            scope=scope_owner_a(session),
            now=past + timedelta(hours=2),
        )


def test_expired_live_authority_denied_at_execute(session):
    _approve(session)
    row = session.scalars(
        select(AuthorityRegistryRow).where(AuthorityRegistryRow.signer_id == SIGNER_A)
    ).first()
    assert row is not None
    row.valid_to = datetime.now(timezone.utc) - timedelta(seconds=1)
    session.commit()
    with pytest.raises(AuthorityDenied):
        _execute(session)


def test_revoked_authority_denied_at_execute(session):
    _approve(session)
    row = session.scalars(
        select(AuthorityRegistryRow).where(AuthorityRegistryRow.signer_id == SIGNER_A)
    ).first()
    assert row is not None
    row.status = "REVOKED"
    session.commit()
    with pytest.raises(AuthorityDenied):
        _execute(session)


def test_revoked_consent_denied_at_execute(session):
    _approve(session)
    revoke_consent(
        session,
        CONSENT_ID_A,
        CONSENT_VERSION_A,
        scope=legal_scope_a(),
    )
    session.commit()
    with pytest.raises(ConsentDenied):
        _execute(session)


def test_revoked_legal_profile_denied_at_execute(session):
    _approve(session)
    revoke_profile(
        session,
        "p1-03-profile-a",
        scope=legal_scope_a(),
        reason="SYNTHETIC_OWNER_REVOKE",
    )
    session.commit()
    with pytest.raises(LegalProfileDenied):
        _execute(session)


def test_revoked_evidence_denied_at_execute(session):
    _approve(session)
    revoke_evidence(session, EVIDENCE_CHARTER_A)
    session.commit()
    with pytest.raises(LegalProfileDenied):
        _execute(session)


def test_revoked_legal_entity_denied_at_execute(session):
    _approve(session)
    row = session.get(LegalEntityRegistryRow, LEGAL_ENTITY_A)
    assert row is not None
    row.status = "REVOKED"
    session.commit()
    with pytest.raises(LegalProfileDenied):
        _execute(session)


def test_revoked_pd_operator_denied_at_execute(session):
    _approve(session)
    row = session.get(PDOperatorRegistryRow, PD_OPERATOR_A)
    assert row is not None
    row.status = "REVOKED"
    session.commit()
    with pytest.raises(LegalProfileDenied):
        _execute(session)


def test_broken_entity_link_denied_at_execute(session):
    _approve(session)
    break_entity_link(
        session,
        legal_entity_id=LEGAL_ENTITY_A,
        organization_id="p1-03-org-a",
        pd_operator_id=PD_OPERATOR_A,
        tenant_id="p1-03-tenant-a",
    )
    session.commit()
    with pytest.raises(LegalProfileDenied):
        _execute(session)


def test_changed_signer_role_denied_at_execute(session):
    _approve(session)
    row = session.scalars(
        select(AuthorityRegistryRow).where(AuthorityRegistryRow.signer_id == SIGNER_A)
    ).first()
    assert row is not None
    row.role = "SYNTHETIC_ORG_ADMIN"
    session.commit()
    with pytest.raises(AuthorityDenied):
        _execute(session)


def test_rejected_and_rework_cannot_execute(session):
    _open_request(session)
    decide(session, simulated_reject_command(session), scope=scope_owner_a(session))
    session.commit()
    with pytest.raises((ApprovalNotApproved, DecisionBindingDenied)):
        _execute(session)

    engine = create_p1_03a_engine()
    init_p1_03a_integration_db(engine)
    factory = make_session_factory(engine)
    other = factory()
    prepare_gate_session(other)
    other.commit()
    create_approval_request(
        other,
        make_approval_request(),
        scope=scope_agent_a(other),
        m02_org_ref=m02_org_ref_a(),
    )
    other.commit()
    decide(other, simulated_rework_command(other), scope=scope_owner_a(other))
    other.commit()
    with pytest.raises((ApprovalNotApproved, DecisionBindingDenied)):
        execute_approved_action(
            other,
            APPROVAL_A_ID,
            scope=scope_agent_a(other),
            idempotency_key="p1-03a-idem-rework",
            artifact_bytes=SYNTHETIC_ARTIFACT_BYTES,
            payload=SYNTHETIC_PAYLOAD,
            target_object_version=TARGET_VERSION_A,
            m02_org_ref=m02_org_ref_a(),
        )
    other.close()
    engine.dispose()


def test_agent_self_approval_and_spoofed_actor_denied(session):
    create_approval_request(
        session,
        make_approval_request(
            initiator_principal_id="p1-03a-owner-a",
            assigned_approver_principal_id="p1-03a-owner-a",
        ),
        scope=scope_owner_a(session),
        m02_org_ref=m02_org_ref_a(),
    )
    session.commit()
    with pytest.raises(SelfApprovalDenied):
        decide(session, simulated_approve_command(session), scope=scope_owner_a(session))

    engine = create_p1_03a_engine()
    init_p1_03a_integration_db(engine)
    factory = make_session_factory(engine)
    other = factory()
    prepare_gate_session(other)
    other.commit()
    create_approval_request(
        other,
        make_approval_request(),
        scope=scope_agent_a(other),
        m02_org_ref=m02_org_ref_a(),
    )
    other.commit()
    with pytest.raises(ApproverRoleDenied):
        decide(other, simulated_approve_command(other), scope=scope_agent_a(other))
    with pytest.raises(SpoofedActorDenied):
        decide(
            other,
            simulated_approve_command(other),
            scope=scope_owner_a(other),
            client_actor_id="p1-03a-owner-a",
        )
    other.close()
    engine.dispose()


def test_tamper_artifact_payload_target_after_approval(session):
    _approve(session)
    with pytest.raises(ArtifactTampered):
        _execute(session, artifact_bytes=b"SYNTHETIC_TRAINING_ARTIFACT_TAMPERED")
    with pytest.raises(PayloadTampered):
        _execute(session, payload={**SYNTHETIC_PAYLOAD, "note": "SYNTHETIC_CHANGED"})
    with pytest.raises(TargetVersionTampered):
        _execute(session, target_object_version="v2")


def test_live_target_version_change_denied(session):
    _approve(session)
    live = session.get(TargetObjectVersionRow, "p1-03a-target-training-a")
    assert live is not None
    live.target_object_version = "v2"
    session.commit()
    with pytest.raises(TargetVersionTampered):
        _execute(session)


def test_revoked_approval_cannot_execute(session):
    _approve(session)
    revoke_approval(session, APPROVAL_A_ID, scope=scope_owner_a(session))
    session.commit()
    with pytest.raises(ApprovalRevoked):
        _execute(session)


def test_invalid_transition_after_reject(session):
    _open_request(session)
    decide(session, simulated_reject_command(session), scope=scope_owner_a(session))
    session.commit()
    with pytest.raises(InvalidStateTransition):
        decide(session, simulated_approve_command(session), scope=scope_owner_a(session))


def test_cross_contour_typed_ref_required(session):
    with pytest.raises(CrossContourLinkDenied):
        create_approval_request(
            session,
            make_approval_request(),
            scope=scope_agent_a(session),
            m02_org_ref={
                "issuer": "m02-test-issuer-a",
                "entity_type": "organization_id",
                "local_id": "unknown-org",
                "tenant_id": "m02-test-tenant-a",
            },
        )


def test_owner_b_scope_org_mismatch_on_tenant_a_request(session):
    _open_request(session)
    with pytest.raises((CrossTenantDenied, CrossOrgDenied)):
        decide(session, simulated_approve_command(session), scope=scope_owner_b(session))


def test_wrong_expected_fingerprint_denied(session):
    _open_request(session)
    cmd = simulated_approve_command(session)
    cmd["expected_fingerprint"] = "a" * 64
    with pytest.raises(FingerprintMismatch):
        decide(session, cmd, scope=scope_owner_a(session))


def test_tamper_expires_at_blocked_by_trigger(engine_session):
    engine, session = engine_session
    _open_request(session)
    with pytest.raises(Exception):
        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE p1_03a_approval_requests "
                    "SET expires_at = '2099-01-01T00:00:00Z'"
                )
            )


def test_tamper_assigned_approver_blocked_by_trigger(engine_session):
    engine, session = engine_session
    _open_request(session)
    with pytest.raises(Exception):
        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE p1_03a_approval_requests "
                    "SET assigned_approver_principal_id = 'p1-03a-owner-b'"
                )
            )


def test_forge_approved_without_decision_row_blocked(engine_session):
    engine, session = engine_session
    _open_request(session)
    with pytest.raises(Exception):
        with engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE p1_03a_approval_requests SET status = 'APPROVED' "
                    "WHERE approval_id = 'p1-03a-approval-a-001'"
                )
            )
    with pytest.raises((ApprovalNotApproved, DecisionBindingDenied)):
        _execute(session)
