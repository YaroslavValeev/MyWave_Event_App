"""Совместимость дисциплина / буксировка / установка."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.p1_05_organizer_brief.app import create_p1_05_test_app
from app.p1_05_organizer_brief.seed import fixture_content


@pytest.fixture()
def client():
    with TestClient(create_p1_05_test_app()) as c:
        yield c


def test_blocks_boat_discipline_with_cable_towing(client: TestClient):
    token = client.post("/p1-05/session", json={"account_key": "alpha-organizer"}).json()[
        "access_token"
    ]
    h = {"Authorization": f"Bearer {token}"}
    content = fixture_content(multi=False)
    content["towing_method"] = "cable"
    content["installation_id"] = "m02-test-inst-0002"
    r = client.post("/p1-05/briefs", headers=h, json={"content": content})
    assert r.status_code == 422
    assert r.json()["code"] == "incompatible_combination"


def test_blocks_mismatched_installation(client: TestClient):
    token = client.post("/p1-05/session", json={"account_key": "alpha-organizer"}).json()[
        "access_token"
    ]
    h = {"Authorization": f"Bearer {token}"}
    content = fixture_content(multi=False)
    # boat towing but cable installation
    content["installation_id"] = "m02-test-inst-0002"
    r = client.post("/p1-05/briefs", headers=h, json={"content": content})
    assert r.status_code == 422
