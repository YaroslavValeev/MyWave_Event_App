"""P1-02 M02-TEST: HTTP-level authn/authz on the standalone FastAPI test app."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.m02_test.app import create_m02_test_app
from app.m02_test.constants import (
    COLLIDING_LOCAL_ID,
    CREDENTIAL_A,
    CREDENTIAL_B,
    EVENT_ID,
    ISSUER_A,
    ISSUER_ALT,
    ISSUER_B,
    OTHER_EVENT_ID,
    RESOURCE_A2_LOCAL_ID,
    RESOURCE_ALT_LOCAL_ID,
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


def _resource_ref(
    local_id=RESOURCE_A_LOCAL_ID,
    issuer=ISSUER_A,
    tenant_id=TENANT_A,
    entity_type="document_id",
) -> dict:
    return {
        "issuer": issuer,
        "entity_type": entity_type,
        "local_id": local_id,
        "tenant_id": tenant_id,
    }


@pytest.fixture()
def m02_client():
    app = create_m02_test_app()
    with TestClient(app) as client:
        yield client


def _login(client: TestClient, actor: dict, credential: str) -> dict:
    resp = client.post(
        "/m02-test/auth/session",
        json={"actor": actor, "credential": credential},
    )
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, token


@pytest.fixture()
def headers_a(m02_client: TestClient) -> dict:
    headers, _ = _login(m02_client, _actor_a(), CREDENTIAL_A)
    return headers


@pytest.fixture()
def headers_b(m02_client: TestClient) -> dict:
    headers, _ = _login(m02_client, _actor_b(), CREDENTIAL_B)
    return headers


def test_health(m02_client: TestClient):
    resp = m02_client.get("/m02-test/health")
    assert resp.status_code == 200
    assert resp.json()["event_id"] == EVENT_ID


def test_org_collision_endpoint(m02_client: TestClient):
    resp = m02_client.get("/m02-test/orgs/collision")
    assert resp.status_code == 200
    body = resp.json()
    assert body["colliding_local_id"] == COLLIDING_LOCAL_ID
    assert body["count"] == 2


def test_session_requires_credential(m02_client: TestClient):
    resp = m02_client.post("/m02-test/auth/session", json={"actor": _actor_a()})
    assert resp.status_code == 422


def test_session_issue_ok(m02_client: TestClient):
    resp = m02_client.post(
        "/m02-test/auth/session",
        json={"actor": _actor_a(), "credential": CREDENTIAL_A},
    )
    assert resp.status_code == 200
    assert resp.json()["tenant_id"] == TENANT_A


def test_actor_a_cannot_mint_actor_b_token_with_typedref_only(m02_client: TestClient):
    """Knowing B's TypedRef without B's credential must not mint B's token."""
    resp = m02_client.post(
        "/m02-test/auth/session",
        json={"actor": _actor_b(), "credential": CREDENTIAL_A},
    )
    assert resp.status_code == 401
    assert "access_token" not in resp.json()


def test_wrong_credential_401(m02_client: TestClient):
    resp = m02_client.post(
        "/m02-test/auth/session",
        json={"actor": _actor_a(), "credential": "wrong-credential-value"},
    )
    assert resp.status_code == 401


def test_expired_session_token_401(m02_client: TestClient):
    headers, token = _login(m02_client, _actor_a(), CREDENTIAL_A)
    store = m02_client.app.state.session_store
    assert store.force_expire(token) is True
    resp = m02_client.post(
        "/m02-test/resources/read",
        headers=headers,
        json={"resource_ref": _resource_ref()},
    )
    assert resp.status_code == 401


def test_revoked_session_token_401(m02_client: TestClient):
    headers, token = _login(m02_client, _actor_a(), CREDENTIAL_A)
    store = m02_client.app.state.session_store
    assert store.revoke(token) is True
    resp = m02_client.post(
        "/m02-test/resources/read",
        headers=headers,
        json={"resource_ref": _resource_ref()},
    )
    assert resp.status_code == 401


def test_unauthenticated_resource_read_401(m02_client: TestClient):
    resp = m02_client.post(
        "/m02-test/resources/read",
        json={"resource_ref": _resource_ref()},
    )
    assert resp.status_code == 401


def test_http_positive_resource_read_org_a(m02_client: TestClient, headers_a: dict):
    resp = m02_client.post(
        "/m02-test/resources/read",
        headers=headers_a,
        json={"resource_ref": _resource_ref()},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["tenant_id"] == TENANT_A


def test_http_positive_resource_read_org_b(m02_client: TestClient, headers_b: dict):
    resp = m02_client.post(
        "/m02-test/resources/read",
        headers=headers_b,
        json={
            "resource_ref": _resource_ref(
                local_id=RESOURCE_B_LOCAL_ID,
                issuer=ISSUER_B,
                tenant_id=TENANT_B,
            )
        },
    )
    assert resp.status_code == 200, resp.text


def test_session_a_cannot_spoof_actor_b_in_body(m02_client: TestClient, headers_a: dict):
    resp = m02_client.post(
        "/m02-test/resources/read",
        headers=headers_a,
        json={
            "actor": _actor_b(),
            "requester_tenant_id": TENANT_B,
            "resource_ref": _resource_ref(
                local_id=RESOURCE_B_LOCAL_ID,
                issuer=ISSUER_B,
                tenant_id=TENANT_B,
            ),
            "resource_tenant_id": TENANT_B,
        },
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "access_denied"
    assert "title" not in resp.json()


def test_uniform_denial_missing_vs_cross_tenant(m02_client: TestClient, headers_a: dict):
    missing = m02_client.post(
        "/m02-test/resources/read",
        headers=headers_a,
        json={"resource_ref": _resource_ref(local_id="does-not-exist-xyz")},
    )
    foreign = m02_client.post(
        "/m02-test/resources/read",
        headers=headers_a,
        json={
            "resource_ref": _resource_ref(
                local_id=RESOURCE_B_LOCAL_ID,
                issuer=ISSUER_B,
                tenant_id=TENANT_B,
            ),
            "resource_tenant_id": TENANT_B,
        },
    )
    assert missing.status_code == 403
    assert foreign.status_code == 403
    assert missing.json()["error"] == foreign.json()["error"]
    assert missing.json()["error"]["code"] == "access_denied"


def test_same_tenant_org1_cannot_read_org2_resource(
    m02_client: TestClient, headers_a: dict
):
    """Actor A (Org 1) cannot read Org A2 resource in the same tenant."""
    resp = m02_client.post(
        "/m02-test/resources/read",
        headers=headers_a,
        json={"resource_ref": _resource_ref(local_id=RESOURCE_A2_LOCAL_ID)},
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "membership_missing"


def test_http_typed_ref_disambiguates_colliding_local_id(
    m02_client: TestClient, headers_a: dict
):
    ok = m02_client.post(
        "/m02-test/resources/read",
        headers=headers_a,
        json={"resource_ref": _resource_ref()},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["issuer"] == ISSUER_A
    assert ok.json()["title"] == "Synthetic Doc Alpha"

    wrong = m02_client.post(
        "/m02-test/resources/read",
        headers=headers_a,
        json={
            "resource_ref": _resource_ref(
                local_id=RESOURCE_ALT_LOCAL_ID,
                issuer=ISSUER_ALT,
            )
        },
    )
    assert wrong.status_code == 403
    assert "title" not in wrong.json()
    assert wrong.json()["error"]["code"] in {
        "access_denied",
        "authority_missing",
        "authority_resource_mismatch",
    }

    unknown = m02_client.post(
        "/m02-test/resources/read",
        headers=headers_a,
        json={
            "resource_ref": _resource_ref(
                local_id=RESOURCE_A_LOCAL_ID,
                issuer="m02-test-issuer-unknown",
            )
        },
    )
    assert unknown.status_code == 403
    assert unknown.json()["error"]["code"] == "access_denied"


def test_session_a_cannot_resolve_org_b_mapping(m02_client: TestClient, headers_a: dict):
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
            "requester_tenant_id": TENANT_B,
            "actor": _actor_b(),
        },
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "access_denied"


def test_session_a_cannot_swap_event_id(m02_client: TestClient, headers_a: dict):
    resp = m02_client.post(
        "/m02-test/resources/read",
        headers=headers_a,
        json={
            "resource_ref": _resource_ref(),
            "event_id": OTHER_EVENT_ID,
        },
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "event_id_mismatch"


def test_http_future_confirmed_at_403(m02_client: TestClient, headers_a: dict):
    resp = m02_client.post(
        "/m02-test/resolve",
        headers=headers_a,
        json={
            "source": {
                "issuer": ISSUER_A,
                "entity_type": "user_id",
                "local_id": "link-future-confirmed",
                "tenant_id": TENANT_A,
            }
        },
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "confirmation_in_future"


def test_http_revoked_evidence_403(m02_client: TestClient, headers_a: dict):
    resp = m02_client.post(
        "/m02-test/resolve",
        headers=headers_a,
        json={
            "source": {
                "issuer": ISSUER_A,
                "entity_type": "user_id",
                "local_id": "link-revoked-evidence",
                "tenant_id": TENANT_A,
            }
        },
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "confirmation_evidence_revoked"


def test_http_missing_target_403(m02_client: TestClient, headers_a: dict):
    resp = m02_client.post(
        "/m02-test/resolve",
        headers=headers_a,
        json={
            "source": {
                "issuer": ISSUER_A,
                "entity_type": "user_id",
                "local_id": "link-missing-target",
                "tenant_id": TENANT_A,
            }
        },
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "target_missing"


def test_http_revoked_target_403(m02_client: TestClient, headers_a: dict):
    resp = m02_client.post(
        "/m02-test/resolve",
        headers=headers_a,
        json={
            "source": {
                "issuer": ISSUER_A,
                "entity_type": "user_id",
                "local_id": "link-revoked-target",
                "tenant_id": TENANT_A,
            }
        },
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "target_revoked"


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
    assert resp.json()["person_id"]["entity_type"] == "person_id"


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
        json={"resource_ref": _resource_ref()},
    )
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "membership_revoked"


def test_main_app_does_not_mount_m02_routes():
    main = create_main_app()
    paths = {getattr(r, "path", None) for r in main.routes}
    assert not any(p and str(p).startswith("/m02-test") for p in paths)
