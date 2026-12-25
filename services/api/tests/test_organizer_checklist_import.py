"""CHECKLIST-01: catalog, idempotent import, wishes, previews."""

from __future__ import annotations

from conftest import auth_header


def test_organizer_catalog_has_73_stable_ids(client):
    response = client.get("/api/v1/checklist-templates/organizer")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["item_count"] == 73
    assert body["section_count"] == 11
    ids = [item["id"] for item in body["items"]]
    assert ids[0] == "judge-1-1"
    assert ids[-1] == "partner-11-9"
    assert len(set(ids)) == 73
    assert all(item["legal_requirement"] is False for item in body["items"])


def test_import_consume_is_idempotent_and_keeps_wishes(client):
    created = client.post(
        "/api/v1/checklist-imports",
        json={
            "template_id": "organizer-checklist",
            "template_version": "2026.12.1",
            "idempotency_key": "site-demo-key-001",
            "wished_item_ids": ["judge-1-1", "aqua-2-1"],
            "source": "site_checklist",
        },
    )
    assert created.status_code == 201, created.text
    import_id = created.json()["import_id"]
    assert "token" not in created.text.lower()

    reused = client.post(
        "/api/v1/checklist-imports",
        json={
            "template_id": "organizer-checklist",
            "template_version": "2026.12.1",
            "idempotency_key": "site-demo-key-001",
            "wished_item_ids": ["judge-1-1"],
            "source": "site_checklist",
        },
    )
    assert reused.status_code == 201
    assert reused.json()["import_id"] == import_id
    assert reused.json()["reused"] is True

    preview = client.get(f"/api/v1/checklist-imports/{import_id}")
    assert preview.status_code == 200
    assert preview.json()["item_count"] == 73
    assert preview.json()["wished_count"] == 2

    org = auth_header(client, "checklist-org@example.com", "organizer")
    first = client.post(f"/api/v1/checklist-imports/{import_id}/consume", headers=org)
    assert first.status_code == 200, first.text
    event_id = first.json()["event_id"]
    assert first.json()["reused"] is False
    assert first.json()["status"] == "draft"

    second = client.post(f"/api/v1/checklist-imports/{import_id}/consume", headers=org)
    assert second.status_code == 200
    assert second.json()["event_id"] == event_id
    assert second.json()["reused"] is True

    instance = client.get(f"/api/v1/events/{event_id}/organizer-checklist", headers=org)
    assert instance.status_code == 200, instance.text
    body = instance.json()
    assert body["total"] == 73
    wished = [item for item in body["items"] if item["imported_wish"]]
    assert {item["item_id"] for item in wished} == {"judge-1-1", "aqua-2-1"}
    assert all(item["status"] == "not_started" for item in wished)

    item = next(i for i in body["items"] if i["item_id"] == "aqua-2-1")
    patched = client.patch(
        f"/api/v1/events/{event_id}/organizer-checklist/{item['id']}",
        headers=org,
        json={"status": "in_progress", "comment": "Проверяем акваторию"},
    )
    assert patched.status_code == 200
    assert patched.json()["status"] == "in_progress"

    denied_na = client.patch(
        f"/api/v1/events/{event_id}/organizer-checklist/{item['id']}",
        headers=org,
        json={"status": "not_applicable"},
    )
    assert denied_na.status_code == 400

    custom = client.post(
        f"/api/v1/events/{event_id}/organizer-checklist/custom",
        headers=org,
        json={"title": "Свой пункт организатора", "comment": "Локальная договорённость"},
    )
    assert custom.status_code == 201
    assert custom.json()["is_custom"] is True

    for kind in ("official", "sport", "spectator"):
        preview_resp = client.get(f"/api/v1/events/{event_id}/previews/{kind}", headers=org)
        assert preview_resp.status_code == 200, preview_resp.text
        payload = preview_resp.json()["payload"]
        dumped = str(payload).lower()
        if kind == "spectator":
            assert preview_resp.json()["public_safe"] is True
            assert "phone" not in dumped
            assert "medical_cert" not in dumped
            assert "has_medical_cert" not in dumped
            assert payload["hidden"] == [
                "medical",
                "contacts",
                "closed_tariffs",
                "documents",
                "unpublished_results",
            ]


def test_participant_cannot_consume_import(client):
    created = client.post(
        "/api/v1/checklist-imports",
        json={
            "idempotency_key": "site-demo-key-002",
            "wished_item_ids": [],
        },
    )
    import_id = created.json()["import_id"]
    part = auth_header(client, "checklist-part@example.com", "participant")
    denied = client.post(f"/api/v1/checklist-imports/{import_id}/consume", headers=part)
    assert denied.status_code == 403
