"""POST /events/{id}/categories — organizer rights, audit, conflicts."""

from __future__ import annotations

from tests.conftest import auth_header


def _open_event(client, org, slug: str) -> int:
    res = client.post(
        "/api/v1/events",
        headers=org,
        json={"slug": slug, "title": slug, "status": "registration_open"},
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


def test_create_category_organizer_201_and_list(client):
    org = auth_header(client, "cat-org@example.com", "organizer")
    event_id = _open_event(client, org, "cat-create-ok")
    created = client.post(
        f"/api/v1/events/{event_id}/categories",
        headers=org,
        json={
            "code": "open-m",
            "title": "Мужчины, открытая",
            "discipline": "wakeboard_boat",
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["code"] == "open-m"
    assert body["title"] == "Мужчины, открытая"
    assert body["discipline"] == "wakeboard_boat"
    assert body["event_id"] == event_id

    listed = client.get(f"/api/v1/events/{event_id}/categories", headers=org)
    assert listed.status_code == 200
    codes = {c["code"] for c in listed.json()["items"]}
    assert "open-m" in codes


def test_create_category_forbidden_for_judge_and_participant(client):
    org = auth_header(client, "cat-org2@example.com", "organizer")
    event_id = _open_event(client, org, "cat-forbid")
    judge = auth_header(client, "cat-judge@example.com", "judge")
    part = auth_header(client, "cat-ath@example.com", "participant")
    payload = {"code": "x", "title": "X", "discipline": "wakeboard_boat"}
    assert (
        client.post(f"/api/v1/events/{event_id}/categories", headers=judge, json=payload).status_code
        == 403
    )
    assert (
        client.post(f"/api/v1/events/{event_id}/categories", headers=part, json=payload).status_code
        == 403
    )


def test_create_category_duplicate_code_409(client):
    org = auth_header(client, "cat-dup@example.com", "organizer")
    event_id = _open_event(client, org, "cat-dup")
    first = client.post(
        f"/api/v1/events/{event_id}/categories",
        headers=org,
        json={"code": "same", "title": "One"},
    )
    assert first.status_code == 201, first.text
    dup = client.post(
        f"/api/v1/events/{event_id}/categories",
        headers=org,
        json={"code": "same", "title": "Two"},
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "code_taken"


def test_create_category_audit_logged(client):
    org = auth_header(client, "cat-audit-org@example.com", "organizer")
    event_id = _open_event(client, org, "cat-audit")
    created = client.post(
        f"/api/v1/events/{event_id}/categories",
        headers=org,
        json={"code": "aud", "title": "Audit cat", "discipline": "wakesurf_boat"},
    )
    assert created.status_code == 201, created.text
    admin = auth_header(client, "cat-audit-admin@example.com", "platform_admin")
    audit = client.get("/api/v1/audit", headers=admin)
    assert audit.status_code == 200
    actions = [item["action"] for item in audit.json()["items"]]
    assert "category.create" in actions
