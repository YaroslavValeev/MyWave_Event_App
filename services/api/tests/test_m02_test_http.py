"""P1-01 M02-TEST: HTTP-level checks on the standalone FastAPI test app."""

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


@pytest.fixture()
def m02_client():
    app = create_m02_test_app()
    with TestClient(app) as client:
        yield client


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


def test_http_positive_resource_read(m02_client: TestClient):
    resp = m02_client.post(
        "/m02-test/resources/read",
        json={
            "actor": {
                "issuer": ISSUER_A,
                "entity_type": "user_id",
                "local_id": USER_A_LOCAL_ID,
                "tenant_id": TENANT_A,
            },
            "resource_local_id": RESOURCE_A_LOCAL_ID,
        },
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["tenant_id"] == TENANT_A


def test_http_cross_tenant_returns_403(m02_client: TestClient):
    resp = m02_client.post(
        "/m02-test/resources/read",
        json={
            "actor": {
                "issuer": ISSUER_A,
                "entity_type": "user_id",
                "local_id": USER_A_LOCAL_ID,
                "tenant_id": TENANT_A,
            },
            "resource_local_id": RESOURCE_B_LOCAL_ID,
            "resource_tenant_id": TENANT_B,
        },
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "cross_tenant_denied"


def test_http_bare_id_rejected(m02_client: TestClient):
    resp = m02_client.post(
        "/m02-test/resources/read",
        json={
            "actor": {"user_id": 7},
            "resource_local_id": RESOURCE_A_LOCAL_ID,
        },
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "bare_id_rejected"


def test_http_missing_issuer_mismatch_on_resolve(m02_client: TestClient):
    resp = m02_client.post(
        "/m02-test/resolve",
        json={
            "source": {
                "issuer": ISSUER_A,
                "entity_type": "organization_id",
                "local_id": COLLIDING_LOCAL_ID,
                "tenant_id": TENANT_A,
            },
            "requester_tenant_id": TENANT_B,
        },
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "tenant_scope_denied"


def test_http_bare_id_on_resolve(m02_client: TestClient):
    resp = m02_client.post(
        "/m02-test/resolve",
        json={"source": {"user_id": 7}, "requester_tenant_id": TENANT_A},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "bare_id_rejected"


def test_http_unconfirmed_person_id_403(m02_client: TestClient):
    resp = m02_client.post(
        "/m02-test/resolve",
        json={
            "source": {
                "issuer": ISSUER_A,
                "entity_type": "user_id",
                "local_id": "link-pending-user",
                "tenant_id": TENANT_A,
            },
            "requester_tenant_id": TENANT_A,
        },
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "person_id_unconfirmed"


def test_http_confirmed_person_id_ok(m02_client: TestClient):
    resp = m02_client.post(
        "/m02-test/resolve",
        json={
            "source": {
                "issuer": ISSUER_A,
                "entity_type": "user_id",
                "local_id": "link-confirmed-user",
                "tenant_id": TENANT_A,
            },
            "requester_tenant_id": TENANT_A,
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["link_status"] == "confirmed"
    assert body["person_id"]["entity_type"] == "person_id"


def test_http_wrong_event_role_403(m02_client: TestClient):
    resp = m02_client.post(
        "/m02-test/resources/read",
        json={
            "actor": {
                "issuer": ISSUER_A,
                "entity_type": "user_id",
                "local_id": USER_A_LOCAL_ID,
                "tenant_id": TENANT_A,
            },
            "resource_local_id": RESOURCE_A_LOCAL_ID,
            "event_id": OTHER_EVENT_ID,
        },
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "event_role_wrong_event"


def test_org_b_cannot_read_org_a_resource(m02_client: TestClient):
    resp = m02_client.post(
        "/m02-test/resources/read",
        json={
            "actor": {
                "issuer": ISSUER_B,
                "entity_type": "user_id",
                "local_id": USER_B_LOCAL_ID,
                "tenant_id": TENANT_B,
            },
            "resource_local_id": RESOURCE_A_LOCAL_ID,
            "resource_tenant_id": TENANT_A,
        },
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "cross_tenant_denied"


def test_main_app_does_not_mount_m02_routes():
    """Isolation: production app must not expose M02-TEST routes."""
    main = create_main_app()
    paths = {getattr(r, "path", None) for r in main.routes}
    assert not any(p and str(p).startswith("/m02-test") for p in paths)
