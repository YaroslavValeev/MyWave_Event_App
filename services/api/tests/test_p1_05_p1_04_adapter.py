"""P1-04 v2 adapter: single-discipline E2E + multi refuse + contract draft."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from app.p1_05_organizer_brief.app import create_p1_05_test_app
from app.p1_05_organizer_brief.seed import fixture_content


@pytest.fixture()
def client():
    with TestClient(create_p1_05_test_app()) as c:
        yield c


def test_multi_discipline_exchange_refused(client: TestClient):
    token = client.post("/p1-05/session", json={"account_key": "alpha-organizer"}).json()[
        "access_token"
    ]
    h = {"Authorization": f"Bearer {token}"}
    data = client.post("/p1-05/briefs/seed-fixture", headers=h).json()
    r = client.post(
        f"/p1-05/briefs/{data['brief_id']}/p1-04-exchange",
        headers=h,
        json={
            "revision_id": data["revision_id"],
            "program_item_id": data["content"]["program_items"][0]["program_item_id"],
        },
    )
    assert r.status_code == 409
    assert r.json()["code"] == "multi_discipline_unsupported"


def test_single_discipline_e2e(client: TestClient):
    token = client.post("/p1-05/session", json={"account_key": "alpha-organizer"}).json()[
        "access_token"
    ]
    h = {"Authorization": f"Bearer {token}"}
    content = fixture_content(multi=False)
    data = client.post("/p1-05/briefs", headers=h, json={"content": content}).json()
    assert len(data["content"]["program_items"]) == 1
    r = client.post(
        f"/p1-05/briefs/{data['brief_id']}/p1-04-exchange",
        headers=h,
        json={
            "revision_id": data["revision_id"],
            "program_item_id": data["content"]["program_items"][0]["program_item_id"],
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["discipline"] == "wakeboard_boat"
    assert body["projection"]["discipline"] == "wakeboard_boat"
    assert body["multi_discipline_exchange_readiness"] == "UNKNOWN"
