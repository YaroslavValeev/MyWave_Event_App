"""P1-03: explicit #28 ↔ #29 TypedRef links and ServerScope provenance."""

from __future__ import annotations

import pytest

from app.m02_test.constants import (
    COLLIDING_LOCAL_ID,
    ISSUER_A,
    ISSUER_B,
    TENANT_A as M02_TENANT_A,
    TENANT_B as M02_TENANT_B,
    USER_A_LOCAL_ID,
    USER_B_LOCAL_ID,
)
from app.m02_test.typed_ref import TypedRef
from app.p1_03_legal_profile.constants import ORG_A, ORG_B, TENANT_A, TENANT_B
from app.p1_03_legal_profile.cross_contour import build_server_scope_from_principal
from app.p1_03_legal_profile.db import create_p1_03_engine, init_p1_03_db, make_session_factory
from app.p1_03_legal_profile.errors import CrossContourLinkRejected
from app.p1_03_legal_profile.fixtures import prepare_session, scope_a
from app.p1_03_legal_profile.schemas import ServerScope


@pytest.fixture()
def session():
    engine = create_p1_03_engine()
    init_p1_03_db(engine)
    factory = make_session_factory(engine)
    sess = factory()
    prepare_session(sess)
    try:
        yield sess
        sess.commit()
    finally:
        sess.close()
        engine.dispose()


def _user_a() -> TypedRef:
    return TypedRef(
        issuer=ISSUER_A,
        entity_type="user_id",
        local_id=USER_A_LOCAL_ID,
        tenant_id=M02_TENANT_A,
    )


def _org_a() -> TypedRef:
    return TypedRef(
        issuer=ISSUER_A,
        entity_type="organization_id",
        local_id=str(COLLIDING_LOCAL_ID),
        tenant_id=M02_TENANT_A,
    )


def _user_b() -> TypedRef:
    return TypedRef(
        issuer=ISSUER_B,
        entity_type="user_id",
        local_id=USER_B_LOCAL_ID,
        tenant_id=M02_TENANT_B,
    )


def test_linked_principal_builds_correct_server_scope(session):
    scope = build_server_scope_from_principal(
        session,
        _user_a(),
        organization_typed_ref=_org_a(),
    )
    assert scope.tenant_id == TENANT_A
    assert scope.organization_id == ORG_A
    assert scope == scope_a()


def test_linked_principal_b_builds_tenant_b_scope(session):
    org_b = TypedRef(
        issuer=ISSUER_B,
        entity_type="organization_id",
        local_id=str(COLLIDING_LOCAL_ID),
        tenant_id=M02_TENANT_B,
    )
    scope = build_server_scope_from_principal(
        session,
        _user_b(),
        organization_typed_ref=org_b,
    )
    assert scope.tenant_id == TENANT_B
    assert scope.organization_id == ORG_B


def test_unlinked_principal_rejected(session):
    unlinked = TypedRef(
        issuer=ISSUER_A,
        entity_type="user_id",
        local_id="u-unlinked-9999",
        tenant_id=M02_TENANT_A,
    )
    with pytest.raises(CrossContourLinkRejected):
        build_server_scope_from_principal(session, unlinked)


def test_prefix_stripping_without_registered_link_fails(session):
    """Inventing p1-03 ids by replacing m02-test- prefixes is not a link."""
    stripped_guess = TypedRef(
        issuer="p1-03-issuer-a",
        entity_type="user_id",
        local_id=USER_A_LOCAL_ID,
        tenant_id=TENANT_A,  # looks like prefix-stripped m02-test-tenant-a
    )
    with pytest.raises(CrossContourLinkRejected):
        build_server_scope_from_principal(session, stripped_guess)

    # Same local_id as org A but tenant rewritten by string replace — still unlinked.
    rewritten_tenant = TypedRef(
        issuer=ISSUER_A,
        entity_type="organization_id",
        local_id=str(COLLIDING_LOCAL_ID),
        tenant_id=M02_TENANT_A.replace("m02-test-", "p1-03-"),
    )
    with pytest.raises(CrossContourLinkRejected):
        build_server_scope_from_principal(session, rewritten_tenant)


def test_client_supplied_server_scope_rejected(session):
    with pytest.raises(CrossContourLinkRejected):
        build_server_scope_from_principal(session, scope_a())
    with pytest.raises(CrossContourLinkRejected):
        build_server_scope_from_principal(
            session,
            ServerScope(tenant_id=TENANT_A, organization_id=ORG_A),
        )


def test_membership_org_must_match_principal_link(session):
    membership = {
        "organization_issuer": ISSUER_A,
        "organization_local_id": str(COLLIDING_LOCAL_ID),
        "tenant_id": M02_TENANT_A,
    }
    scope = build_server_scope_from_principal(
        session,
        _user_a(),
        membership=membership,
    )
    assert scope.tenant_id == TENANT_A
    assert scope.organization_id == ORG_A
