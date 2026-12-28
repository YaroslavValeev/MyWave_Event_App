"""P1-02 M02-TEST: HTTP-level authn/authz on the standalone FastAPI test app."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.m02_test.app import create_m02_test_app
from app.m02_test.constants import (
    COLLIDING_LOCAL_ID,
    EVENT_ID,
    ISSUER_A,
    ISSUER_B,
    OTHER_EVENT_ID,
    RESOURCE_A_LOCAL_ID,
    RESOURCE_B_LOCAL_ID,
    TENANT_A,
    TENANT_B,
    USER_A_LOCAL_ID,
    USER_B_LOCAL_ID,
)
from app.main import create_app as create_main_app


def _actor_a() -> dict:
    return {
        "issuer": ISSUER_A,
        "entity_type": "user_id",
        "local_id": USER_A_LOCAL_ID,
        "tenant_id": TENANT_A,
    }


def _actor_b() -> dict:
    return {
        "issuer": ISSUER_B,
        "entity_type": "user_id",
        "local_id": USER_B_LOCAL_ID,
        "tenant_id": TENANT_B,
    }


@pytest.fixture()
def m02_client():
    app = create_m02_test_app()
    with TestClient(app) as client:
        yield client


def _login(client: TestClient, actor: dict) -> dict:
    resp = client.post("/m02-test/auth/session", json={"actor": actor})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def headers_a(m02_client: TestClient) -> dict:
    return _login(m02_client, _actor_a())


@pytest.fixture()
def headers_b(m02_client: TestClient) -> dict:
    return _login(m02_client, _actor_b())


def test_health(m02_client: TestClient):
    resp = m02_client.get("/m02-test/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["contour"] == "M02-TEST"
    assert body["event_id"] == EVENT_ID


def test_org_collision_endpoint(m02_client: TestClient):
    resp = m02_client.get("/m02-test/orgs/collision")
    assert resp.status_code == 200
    body = resp.json()
    assert body["colliding_local_id"] == COLLIDING_LOCAL_ID
    assert body["count"] == 2
    refs = body["typed_refs"]
    keys = {(r["issuer"], r["tenant_id"], r["local_id"]) for r in refs}
    assert (ISSUER_A, TENANT_A, COLLIDING_LOCAL_ID) in keys
    assert (ISSUER_B, TENANT_B, COLLIDING_LOCAL_ID) in keys


def test_session_issue_ok(m02_client: TestClient):
    resp = m02_client.post("/m02-test/auth/session", json={"actor": _actor_a()})
    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert body["tenant_id"] == TENANT_A
    assert body["actor"]["local_id"] == USER_A_LOCAL_ID


def test_session_unknown_principal_401(m02_client: TestClient):
    resp = m02_client.post(
        "/m02-test/auth/session",
        json={
            "actor": {
                "issuer": ISSUER_A,
                "entity_type": "user_id",
                "local_id": "u-does-not-exist",
                "tenant_id": TENANT_A,
            }
        },
    )
    assert resp.status_code == 401


def test_unauthenticated_resource_read_401(m02_client: TestClient):
    resp = m02_client.post(
        "/m02-test/resources/read",
        json={"resource_local_id": RESOURCE_A_LOCAL_ID},
    )
    assert resp.status_code == 401


def test_unauthenticated_resolve_401(m02_client: TestClient):
    resp = m02_client.post(
        "/m02-test/resolve",
        json={
            "source": {
                "issuer": ISSUER_A,
                "entity_type": "organization_id",
                "local_id": COLLIDING_LOCAL_ID,
                "tenant_id": TENANT_A,
            }
        },
    )
    assert resp.status_code == 401


def test_invalid_bearer_401(m02_client: TestClient):
    resp = m02_client.post(
        "/m02-test/resources/read",
        headers={"Authorization": "Bearer totally-invalid-token"},
        json={"resource_local_id": RESOURCE_A_LOCAL_ID},
    )
    assert resp.status_code == 401


def test_http_positive_resource_read_org_a(m02_client: TestClient, headers_a: dict):
    resp = m02_client.post(
        "/m02-test/resources/read",
        headers=headers_a,
        json={"resource_local_id": RESOURCE_A_LOCAL_ID},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["tenant_id"] == TENANT_A


def test_http_positive_resource_read_org_b(m02_client: TestClient, headers_b: dict):
    resp = m02_client.post(
        "/m02-test/resources/read",
        headers=headers_b,
        json={"resource_local_id": RESOURCE_B_LOCAL_ID},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["tenant_id"] == TENANT_B


def test_session_a_cannot_spoof_actor_b_in_body(
    m02_client: TestClient, headers_a: dict
):
    """Session A + body.actor=B must still act as A — cannot read B's resource."""
    resp = m02_client.post(
        "/m02-test/resources/read",
        headers=headers_a,
        json={
            "actor": _actor_b(),
            "requester_tenant_id": TENANT_B,
            "resource_local_id": RESOURCE_B_LOCAL_ID,
            "resource_tenant_id": TENANT_B,
        },
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "cross_tenant_denied"
    # No resource payload leakage.
    assert "title" not in resp.json()


def test_session_a_cannot_resolve_org_b_mapping(
    m02_client: TestClient, headers_a: dict
):
    resp = m02_client.post(
        "/m02-test/resolve",
        headers=headers_a,
        json={
            "source": {
                "issuer": ISSUER_B,
                "entity_type": "organization_id",
                "local_id": COLLIDING_LOCAL_ID,
                "tenant_id": TENANT_B,
            },
            # Spoof fields ignored:
            "requester_tenant_id": TENANT_B,
            "actor": _actor_b(),
        },
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "access_denied"
    assert "target" not in resp.json()


def test_session_a_cannot_swap_event_id(
    m02_client: TestClient, headers_a: dict
):
    resp = m02_client.post(
        "/m02-test/resources/read",
        headers=headers_a,
        json={
            "resource_local_id": RESOURCE_A_LOCAL_ID,
            "event_id": OTHER_EVENT_ID,
        },
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "event_id_mismatch"


def test_http_cross_tenant_returns_403(m02_client: TestClient, headers_a: dict):
    resp = m02_client.post(
        "/m02-test/resources/read",
        headers=headers_a,
        json={
            "resource_local_id": RESOURCE_B_LOCAL_ID,
            "resource_tenant_id": TENANT_B,
        },
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "cross_tenant_denied"


def test_http_bare_id_on_session_rejected(m02_client: TestClient):
    resp = m02_client.post(
        "/m02-test/auth/session",
        json={"actor": {"user_id": 7}},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "bare_id_rejected"


def test_http_unconfirmed_person_id_403(m02_client: TestClient, headers_a: dict):
    resp = m02_client.post(
        "/m02-test/resolve",
        headers=headers_a,
        json={
            "source": {
                "issuer": ISSUER_A,
                "entity_type": "user_id",
                "local_id": "link-pending-user",
                "tenant_id": TENANT_A,
            }
        },
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "link_not_confirmed"


def test_http_confirmed_missing_evidence_403(m02_client: TestClient, headers_a: dict):
    resp = m02_client.post(
        "/m02-test/resolve",
        headers=headers_a,
        json={
            "source": {
                "issuer": ISSUER_A,
                "entity_type": "user_id",
                "local_id": "link-confirmed-no-evidence",
                "tenant_id": TENANT_A,
            }
        },
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "confirmation_evidence_missing"


def test_http_revoked_link_403(m02_client: TestClient, headers_a: dict):
    resp = m02_client.post(
        "/m02-test/resolve",
        headers=headers_a,
        json={
            "source": {
                "issuer": ISSUER_A,
                "entity_type": "user_id",
                "local_id": "link-revoked-user",
                "tenant_id": TENANT_A,
            }
        },
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "link_not_confirmed"


def test_http_confirmed_person_id_ok(m02_client: TestClient, headers_a: dict):
    resp = m02_client.post(
        "/m02-test/resolve",
        headers=headers_a,
        json={
            "source": {
                "issuer": ISSUER_A,
                "entity_type": "user_id",
                "local_id": "link-confirmed-user",
                "tenant_id": TENANT_A,
            }
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["link_status"] == "confirmed"
    assert body["person_id"]["entity_type"] == "person_id"
    assert body["confirmed_by"]
    assert body["confirmed_at"]


def test_http_positive_resolve_org_a(m02_client: TestClient, headers_a: dict):
    resp = m02_client.post(
        "/m02-test/resolve",
        headers=headers_a,
        json={
            "source": {
                "issuer": ISSUER_A,
                "entity_type": "organization_id",
                "local_id": COLLIDING_LOCAL_ID,
                "tenant_id": TENANT_A,
            }
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["target"]["tenant_id"] == TENANT_A


def test_http_positive_resolve_org_b(m02_client: TestClient, headers_b: dict):
    resp = m02_client.post(
        "/m02-test/resolve",
        headers=headers_b,
        json={
            "source": {
                "issuer": ISSUER_B,
                "entity_type": "organization_id",
                "local_id": COLLIDING_LOCAL_ID,
                "tenant_id": TENANT_B,
            }
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["target"]["tenant_id"] == TENANT_B


def test_org_b_cannot_read_org_a_resource(m02_client: TestClient, headers_b: dict):
    resp = m02_client.post(
        "/m02-test/resources/read",
        headers=headers_b,
        json={
            "resource_local_id": RESOURCE_A_LOCAL_ID,
            "resource_tenant_id": TENANT_A,
        },
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "cross_tenant_denied"


def test_matching_event_id_filter_ok(m02_client: TestClient, headers_a: dict):
    resp = m02_client.post(
        "/m02-test/resources/read",
        headers=headers_a,
        json={
            "resource_local_id": RESOURCE_A_LOCAL_ID,
            "event_id": EVENT_ID,
        },
    )
    assert resp.status_code == 200, resp.text


def test_http_membership_revoked_403(m02_client: TestClient, headers_a: dict):
    from app.m02_test.models import MembershipRow

    factory = m02_client.app.state.session_factory
    session = factory()
    try:
        session.query(MembershipRow).filter(
            MembershipRow.actor_local_id == USER_A_LOCAL_ID,
            MembershipRow.tenant_id == TENANT_A,
        ).update({"status": "revoked"})
        session.commit()
    finally:
        session.close()

    resp = m02_client.post(
        "/m02-test/resources/read",
        headers=headers_a,
        json={"resource_local_id": RESOURCE_A_LOCAL_ID},
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "membership_revoked"


def test_http_authority_missing_403(m02_client: TestClient, headers_a: dict):
    from app.m02_test.models import AuthorityRow

    factory = m02_client.app.state.session_factory
    session = factory()
    try:
        session.query(AuthorityRow).filter(
            AuthorityRow.actor_local_id == USER_A_LOCAL_ID,
            AuthorityRow.tenant_id == TENANT_A,
            AuthorityRow.action == "read_resource",
        ).delete()
        session.commit()
    finally:
        session.close()

    resp = m02_client.post(
        "/m02-test/resources/read",
        headers=headers_a,
        json={"resource_local_id": RESOURCE_A_LOCAL_ID},
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] in {
        "authority_missing",
        "authority_resource_mismatch",
    }


def test_http_event_role_removed_403(m02_client: TestClient, headers_a: dict):
    from app.m02_test.models import EventRoleRow

    factory = m02_client.app.state.session_factory
    session = factory()
    try:
        session.query(EventRoleRow).filter(
            EventRoleRow.actor_local_id == USER_A_LOCAL_ID,
            EventRoleRow.tenant_id == TENANT_A,
        ).delete()
        session.commit()
    finally:
        session.close()

    resp = m02_client.post(
        "/m02-test/resources/read",
        headers=headers_a,
        json={"resource_local_id": RESOURCE_A_LOCAL_ID},
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "event_role_missing"


def test_main_app_does_not_mount_m02_routes():
    """Isolation: production app must not expose M02-TEST routes."""
    main = create_main_app()
    paths = {getattr(r, "path", None) for r in main.routes}
    assert not any(p and str(p).startswith("/m02-test") for p in paths)
