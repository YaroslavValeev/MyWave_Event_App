"""P1-02 M02-TEST: membership / event_role / authority enforcement."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.orm import Session

from app.m02_test.authz import (
    AuthzDenied,
    authorize_resource_read,
    find_active_membership,
    find_authority,
    find_event_role,
    resolve_mapping_scope_ref,
    shared_local_id_grants_no_access,
)
from app.m02_test.constants import (
    COLLIDING_LOCAL_ID,
    EVENT_ID,
    ISSUER_A,
    ISSUER_A2,
    ISSUER_ALT,
    ISSUER_B,
    ORG_A2_LOCAL_ID,
    OTHER_EVENT_ID,
    RESOURCE_A2_LOCAL_ID,
    RESOURCE_ALT_LOCAL_ID,
    RESOURCE_A_LOCAL_ID,
    RESOURCE_B_LOCAL_ID,
    TENANT_A,
    TENANT_B,
    USER_A_LOCAL_ID,
)
from app.m02_test.db import create_m02_test_engine, init_m02_test_db, make_session_factory
from app.m02_test.models import AuthorityRow, EventRoleRow, MembershipRow
from app.m02_test.seed import add_authority, add_event_role, add_negative_membership, seed_m02_test_contour, user_ref
from app.m02_test.typed_ref import TypedRef


NOW = datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc)


@pytest.fixture()
def m02_session():
    engine = create_m02_test_engine("sqlite:///:memory:")
    init_m02_test_db(engine)
    factory = make_session_factory(engine)
    session = factory()
    seed_m02_test_contour(session, now=NOW)
    session.commit()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _actor_a() -> TypedRef:
    return user_ref(ISSUER_A, TENANT_A, USER_A_LOCAL_ID)


def _resource_ref(
    local_id=RESOURCE_A_LOCAL_ID,
    issuer=ISSUER_A,
    tenant_id=TENANT_A,
    entity_type="document_id",
) -> TypedRef:
    return TypedRef(
        issuer=issuer,
        entity_type=entity_type,
        local_id=local_id,
        tenant_id=tenant_id,
    )


def test_positive_resource_read_same_tenant(m02_session: Session):
    resource = authorize_resource_read(
        m02_session,
        actor_payload=_actor_a().as_dict(),
        resource_ref=_resource_ref(),
        at=NOW,
    )
    assert resource.tenant_id == TENANT_A
    assert resource.issuer == ISSUER_A
    assert resource.organization_local_id == str(COLLIDING_LOCAL_ID)


def test_same_tenant_two_orgs_member_of_org1_denied_org2_resource(m02_session: Session):
    with pytest.raises(AuthzDenied) as exc:
        authorize_resource_read(
            m02_session,
            actor_payload=_actor_a().as_dict(),
            resource_ref=_resource_ref(local_id=RESOURCE_A2_LOCAL_ID),
            at=NOW,
        )
    # Same issuer ISSUER_A, different owning org → membership_missing.
    assert exc.value.code == "membership_missing"


def test_typed_ref_disambiguates_same_local_id_different_issuers(m02_session: Session):
    """Same local_id + tenant, different issuers: lookup is by full TypedRef."""
    resource = authorize_resource_read(
        m02_session,
        actor_payload=_actor_a().as_dict(),
        resource_ref=_resource_ref(issuer=ISSUER_A, local_id=RESOURCE_A_LOCAL_ID),
        at=NOW,
    )
    assert resource.issuer == ISSUER_A
    assert resource.local_id == RESOURCE_A_LOCAL_ID
    assert resource.title == "Synthetic Doc Alpha"

    with pytest.raises(AuthzDenied) as exc:
        authorize_resource_read(
            m02_session,
            actor_payload=_actor_a().as_dict(),
            resource_ref=_resource_ref(
                issuer=ISSUER_ALT,
                local_id=RESOURCE_ALT_LOCAL_ID,
            ),
            at=NOW,
        )
    # Alt resource exists but actor A has no authority on it — must not return RESOURCE_A.
    assert exc.value.code in {
        "access_denied",
        "authority_missing",
        "authority_resource_mismatch",
    }


def test_wrong_issuer_typed_ref_does_not_return_colliding_resource(m02_session: Session):
    with pytest.raises(AuthzDenied) as exc:
        authorize_resource_read(
            m02_session,
            actor_payload=_actor_a().as_dict(),
            resource_ref=_resource_ref(
                issuer="m02-test-issuer-unknown",
                local_id=RESOURCE_A_LOCAL_ID,
            ),
            at=NOW,
        )
    assert exc.value.code == "access_denied"
    assert exc.value.message == "access denied"


def test_document_scoped_authority_not_global_for_resolve(m02_session: Session):
    actor = _actor_a()
    # Remove explicit resolve scope authority; leave only document-scoped read authority.
    m02_session.query(AuthorityRow).filter(
        AuthorityRow.actor_local_id == actor.normalized_local_id(),
        AuthorityRow.action == "resolve_mapping",
    ).delete()
    m02_session.commit()

    scope = resolve_mapping_scope_ref(issuer=ISSUER_A, tenant_id=TENANT_A)
    with pytest.raises(AuthzDenied) as exc:
        find_authority(
            m02_session,
            actor,
            action="resolve_mapping",
            tenant_id=TENANT_A,
            resource=scope,
            require_explicit_resource_scope=True,
            at=NOW,
        )
    assert exc.value.code in {"authority_missing", "authority_resource_mismatch"}


def test_unknown_action_default_deny(m02_session: Session):
    with pytest.raises(AuthzDenied) as exc:
        find_authority(
            m02_session,
            _actor_a(),
            action="totally_unknown_action",
            tenant_id=TENANT_A,
            at=NOW,
        )
    assert exc.value.code == "action_unknown"


def test_shared_common_id_alone_grants_no_access(m02_session: Session):
    decision = shared_local_id_grants_no_access(m02_session, "7")
    assert decision.allowed is False


def test_cross_tenant_uniform_access_denied(m02_session: Session):
    with pytest.raises(AuthzDenied) as exc:
        authorize_resource_read(
            m02_session,
            actor_payload=_actor_a().as_dict(),
            resource_ref=_resource_ref(
                local_id=RESOURCE_B_LOCAL_ID,
                issuer=ISSUER_B,
                tenant_id=TENANT_B,
            ),
            resource_tenant_hint=TENANT_B,
            at=NOW,
        )
    assert exc.value.code == "access_denied"


def test_missing_resource_same_code_as_cross_tenant(m02_session: Session):
    missing = None
    foreign = None
    try:
        authorize_resource_read(
            m02_session,
            actor_payload=_actor_a().as_dict(),
            resource_ref=_resource_ref(local_id="nope"),
            at=NOW,
        )
    except AuthzDenied as exc:
        missing = (exc.code, exc.message)
    try:
        authorize_resource_read(
            m02_session,
            actor_payload=_actor_a().as_dict(),
            resource_ref=_resource_ref(
                local_id=RESOURCE_B_LOCAL_ID,
                issuer=ISSUER_B,
                tenant_id=TENANT_B,
            ),
            resource_tenant_hint=TENANT_B,
            at=NOW,
        )
    except AuthzDenied as exc:
        foreign = (exc.code, exc.message)
    assert missing == foreign == ("access_denied", "access denied")


def test_client_event_id_mismatch_denied(m02_session: Session):
    with pytest.raises(AuthzDenied) as exc:
        authorize_resource_read(
            m02_session,
            actor_payload=_actor_a().as_dict(),
            resource_ref=_resource_ref(),
            event_id=OTHER_EVENT_ID,
            at=NOW,
        )
    assert exc.value.code == "event_id_mismatch"


def test_missing_issuer_or_tenant_rejected(m02_session: Session):
    with pytest.raises(AuthzDenied) as exc:
        authorize_resource_read(
            m02_session,
            actor_payload={"user_id": "7"},
            resource_ref=_resource_ref(),
            at=NOW,
        )
    assert exc.value.code == "bare_id_rejected"


def test_membership_missing(m02_session: Session):
    stranger = user_ref(ISSUER_A, TENANT_A, "u-stranger")
    with pytest.raises(AuthzDenied) as exc:
        find_active_membership(
            m02_session,
            stranger,
            organization_tenant_id=TENANT_A,
            organization_issuer=ISSUER_A,
            organization_local_id=str(COLLIDING_LOCAL_ID),
            at=NOW,
        )
    assert exc.value.code == "membership_missing"


def test_membership_wrong_organization(m02_session: Session):
    with pytest.raises(AuthzDenied) as exc:
        find_active_membership(
            m02_session,
            _actor_a(),
            organization_tenant_id=TENANT_A,
            organization_issuer=ISSUER_A2,
            organization_local_id=ORG_A2_LOCAL_ID,
            at=NOW,
        )
    assert exc.value.code == "membership_missing"


def test_membership_revoked(m02_session: Session):
    actor = user_ref(ISSUER_A, TENANT_A, "u-revoked")
    add_negative_membership(m02_session, actor=actor, status="revoked")
    m02_session.commit()
    with pytest.raises(AuthzDenied) as exc:
        find_active_membership(
            m02_session,
            actor,
            organization_tenant_id=TENANT_A,
            organization_issuer=ISSUER_A,
            organization_local_id=str(COLLIDING_LOCAL_ID),
            at=NOW,
        )
    assert exc.value.code == "membership_revoked"


def test_membership_expired(m02_session: Session):
    actor = user_ref(ISSUER_A, TENANT_A, "u-expired-m")
    add_negative_membership(
        m02_session,
        actor=actor,
        status="active",
        valid_from=NOW - timedelta(days=10),
        valid_to=NOW - timedelta(days=1),
    )
    m02_session.commit()
    with pytest.raises(AuthzDenied) as exc:
        find_active_membership(
            m02_session,
            actor,
            organization_tenant_id=TENANT_A,
            organization_issuer=ISSUER_A,
            organization_local_id=str(COLLIDING_LOCAL_ID),
            at=NOW,
        )
    assert exc.value.code == "authority_expired"


def test_event_role_wrong_event(m02_session: Session):
    with pytest.raises(AuthzDenied) as exc:
        find_event_role(
            m02_session,
            _actor_a(),
            event_id=OTHER_EVENT_ID,
            tenant_id=TENANT_A,
            action="read_resource",
            at=NOW,
        )
    assert exc.value.code == "event_role_wrong_event"


def test_event_role_not_allowed_for_action(m02_session: Session):
    actor = user_ref(ISSUER_A, TENANT_A, "u-viewer-only")
    add_event_role(
        m02_session,
        actor=actor,
        event_id=EVENT_ID,
        role="viewer",
        valid_from=NOW - timedelta(days=1),
        valid_to=NOW + timedelta(days=1),
    )
    m02_session.commit()
    with pytest.raises(AuthzDenied) as exc:
        find_event_role(
            m02_session,
            actor,
            event_id=EVENT_ID,
            tenant_id=TENANT_A,
            action="manage_event",
            at=NOW,
        )
    assert exc.value.code == "event_role_not_allowed"


def test_authority_expired(m02_session: Session):
    actor = user_ref(ISSUER_A, TENANT_A, "u-auth-exp")
    add_authority(
        m02_session,
        actor=actor,
        action="read_resource",
        basis="m02-test-policy:expired",
        valid_from=NOW - timedelta(days=3),
        valid_to=NOW - timedelta(days=1),
    )
    m02_session.commit()
    with pytest.raises(AuthzDenied) as exc:
        find_authority(
            m02_session,
            actor,
            action="read_resource",
            tenant_id=TENANT_A,
            at=NOW,
        )
    assert exc.value.code == "authority_expired"


def test_authority_wrong_action(m02_session: Session):
    with pytest.raises(AuthzDenied) as exc:
        find_authority(
            m02_session,
            _actor_a(),
            action="manage_event",
            tenant_id=TENANT_A,
            at=NOW,
        )
    assert exc.value.code in {"authority_missing", "authority_resource_mismatch"}


def test_full_stack_denies_when_membership_revoked(m02_session: Session):
    actor = _actor_a()
    m02_session.query(MembershipRow).filter(
        MembershipRow.actor_local_id == actor.normalized_local_id(),
        MembershipRow.tenant_id == TENANT_A,
    ).update({"status": "revoked"})
    m02_session.commit()
    with pytest.raises(AuthzDenied) as exc:
        authorize_resource_read(
            m02_session,
            actor_payload=actor.as_dict(),
            resource_ref=_resource_ref(),
            at=NOW,
        )
    assert exc.value.code == "membership_revoked"


def test_full_stack_denies_when_event_role_wrong_on_read(m02_session: Session):
    actor = _actor_a()
    m02_session.query(EventRoleRow).filter(
        EventRoleRow.actor_local_id == actor.normalized_local_id(),
        EventRoleRow.tenant_id == TENANT_A,
    ).delete()
    add_event_role(
        m02_session,
        actor=actor,
        event_id=OTHER_EVENT_ID,
        valid_from=NOW - timedelta(days=1),
        valid_to=NOW + timedelta(days=1),
    )
    m02_session.commit()
    with pytest.raises(AuthzDenied) as exc:
        authorize_resource_read(
            m02_session,
            actor_payload=actor.as_dict(),
            resource_ref=_resource_ref(),
            at=NOW,
        )
    assert exc.value.code == "event_role_wrong_event"


def test_seeded_authority_rows_exist(m02_session: Session):
    assert m02_session.query(AuthorityRow).count() >= 3
