"""P1-01 M02-TEST: membership / event_role / authority enforcement."""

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
    shared_local_id_grants_no_access,
)
from app.m02_test.constants import (
    EVENT_ID,
    ISSUER_A,
    OTHER_EVENT_ID,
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
    engine = create_m02_test_engine("sqlite://")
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


def test_positive_resource_read_same_tenant(m02_session: Session):
    resource = authorize_resource_read(
        m02_session,
        actor_payload=_actor_a().as_dict(),
        resource_local_id=RESOURCE_A_LOCAL_ID,
        at=NOW,
    )
    assert resource.tenant_id == TENANT_A
    assert resource.title == "Synthetic Doc Alpha"


def test_shared_common_id_alone_grants_no_access(m02_session: Session):
    decision = shared_local_id_grants_no_access(m02_session, 7)
    assert decision.allowed is False
    assert decision.code in {"bare_id_rejected", "shared_id_no_access"}


def test_cross_tenant_access_denied(m02_session: Session):
    with pytest.raises(AuthzDenied) as exc:
        authorize_resource_read(
            m02_session,
            actor_payload=_actor_a().as_dict(),
            resource_local_id=RESOURCE_B_LOCAL_ID,
            resource_tenant_hint=TENANT_B,
            at=NOW,
        )
    assert exc.value.code == "cross_tenant_denied"


def test_issuer_mismatch_denied(m02_session: Session):
    # Actor claims issuer B while carrying tenant A identity fields inconsistently.
    bad = {
        "issuer": "m02-test-issuer-b",
        "entity_type": "user_id",
        "local_id": USER_A_LOCAL_ID,
        "tenant_id": TENANT_A,
    }
    with pytest.raises(AuthzDenied) as exc:
        authorize_resource_read(
            m02_session,
            actor_payload=bad,
            resource_local_id=RESOURCE_A_LOCAL_ID,
            at=NOW,
        )
    assert exc.value.code in {
        "issuer_mismatch",
        "membership_missing",
        "cross_tenant_denied",
    }


def test_missing_issuer_or_tenant_rejected(m02_session: Session):
    with pytest.raises(AuthzDenied) as exc:
        authorize_resource_read(
            m02_session,
            actor_payload={"user_id": 7},
            resource_local_id=RESOURCE_A_LOCAL_ID,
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
            at=NOW,
        )
    assert exc.value.code == "membership_missing"


def test_membership_revoked(m02_session: Session):
    actor = user_ref(ISSUER_A, TENANT_A, "u-revoked")
    # Remove any chance of seed membership; add revoked only.
    add_negative_membership(m02_session, actor=actor, status="revoked")
    m02_session.commit()
    with pytest.raises(AuthzDenied) as exc:
        find_active_membership(
            m02_session,
            actor,
            organization_tenant_id=TENANT_A,
            at=NOW,
        )
    assert exc.value.code == "membership_revoked"


def test_membership_inactive(m02_session: Session):
    actor = user_ref(ISSUER_A, TENANT_A, "u-inactive")
    add_negative_membership(m02_session, actor=actor, status="inactive")
    m02_session.commit()
    with pytest.raises(AuthzDenied) as exc:
        find_active_membership(
            m02_session,
            actor,
            organization_tenant_id=TENANT_A,
            at=NOW,
        )
    assert exc.value.code == "membership_inactive"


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
            at=NOW,
        )
    assert exc.value.code == "authority_expired"


def test_membership_not_yet_valid(m02_session: Session):
    actor = user_ref(ISSUER_A, TENANT_A, "u-future-m")
    add_negative_membership(
        m02_session,
        actor=actor,
        status="active",
        valid_from=NOW + timedelta(days=1),
        valid_to=NOW + timedelta(days=10),
    )
    m02_session.commit()
    with pytest.raises(AuthzDenied) as exc:
        find_active_membership(
            m02_session,
            actor,
            organization_tenant_id=TENANT_A,
            at=NOW,
        )
    assert exc.value.code == "authority_not_yet_valid"


def test_event_role_wrong_event(m02_session: Session):
    actor = _actor_a()
    with pytest.raises(AuthzDenied) as exc:
        find_event_role(
            m02_session,
            actor,
            event_id=OTHER_EVENT_ID,
            tenant_id=TENANT_A,
            at=NOW,
        )
    assert exc.value.code == "event_role_wrong_event"


def test_event_role_expired(m02_session: Session):
    actor = user_ref(ISSUER_A, TENANT_A, "u-role-exp")
    add_event_role(
        m02_session,
        actor=actor,
        event_id=EVENT_ID,
        valid_from=NOW - timedelta(days=5),
        valid_to=NOW - timedelta(hours=1),
    )
    m02_session.commit()
    with pytest.raises(AuthzDenied) as exc:
        find_event_role(
            m02_session,
            actor,
            event_id=EVENT_ID,
            tenant_id=TENANT_A,
            at=NOW,
        )
    assert exc.value.code == "authority_expired"


def test_event_role_not_yet_valid(m02_session: Session):
    actor = user_ref(ISSUER_A, TENANT_A, "u-role-future")
    add_event_role(
        m02_session,
        actor=actor,
        event_id=EVENT_ID,
        valid_from=NOW + timedelta(days=1),
        valid_to=NOW + timedelta(days=5),
    )
    m02_session.commit()
    with pytest.raises(AuthzDenied) as exc:
        find_event_role(
            m02_session,
            actor,
            event_id=EVENT_ID,
            tenant_id=TENANT_A,
            at=NOW,
        )
    assert exc.value.code == "authority_not_yet_valid"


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


def test_authority_not_yet_valid(m02_session: Session):
    actor = user_ref(ISSUER_A, TENANT_A, "u-auth-future")
    add_authority(
        m02_session,
        actor=actor,
        action="read_resource",
        basis="m02-test-policy:future",
        valid_from=NOW + timedelta(days=2),
        valid_to=NOW + timedelta(days=10),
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
    assert exc.value.code == "authority_not_yet_valid"


def test_full_stack_denies_when_event_role_wrong_on_read(m02_session: Session):
    # Wipe seeded event role for actor_a and attach wrong-event role only.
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
            resource_local_id=RESOURCE_A_LOCAL_ID,
            at=NOW,
        )
    assert exc.value.code == "event_role_wrong_event"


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
            resource_local_id=RESOURCE_A_LOCAL_ID,
            at=NOW,
        )
    assert exc.value.code == "membership_revoked"


def test_seeded_authority_rows_exist(m02_session: Session):
    count = m02_session.query(AuthorityRow).count()
    assert count >= 3
