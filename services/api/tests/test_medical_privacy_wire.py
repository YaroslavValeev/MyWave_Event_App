"""Wired medical flag privacy: participant sees null; organizer sees bool."""

from __future__ import annotations

from conftest import auth_header
from app.models.participant import Participant


def _published_event_with_medical(client, db_session, *, slug: str) -> int:
    organizer = auth_header(client, f"{slug}-staff@example.com", "organizer")
    created = client.post(
        "/api/v1/events",
        headers=organizer,
        json={
            "slug": slug,
            "title": "Synthetic medical privacy",
            "city": "Moscow",
            "status": "published",
        },
    )
    assert created.status_code == 201, created.text
    event_id = created.json()["id"]
    db_session.add(
        Participant(
            event_id=event_id,
            full_name="SYN-MED-001",
            status="registered",
            has_medical_cert=True,
        )
    )
    db_session.commit()
    return event_id


def test_participant_gets_null_medical_flag(client, db_session):
    event_id = _published_event_with_medical(client, db_session, slug="med-wire-part")
    viewer = auth_header(client, "med-wire-viewer@example.com", "participant")
    response = client.get(f"/api/v1/events/{event_id}/participants", headers=viewer)
    assert response.status_code == 200, response.text
    assert response.json()["total"] >= 1
    item = response.json()["items"][0]
    # Name may be public-masked for non-staff; medical flag must stay unknown.
    assert item["has_medical_cert"] is None
    assert "medical_cert_url" not in item


def test_organizer_still_sees_boolean(client, db_session):
    event_id = _published_event_with_medical(client, db_session, slug="med-wire-org")
    organizer = auth_header(client, "med-wire-org@example.com", "organizer")
    response = client.get(f"/api/v1/events/{event_id}/participants", headers=organizer)
    assert response.status_code == 200, response.text
    item = response.json()["items"][0]
    assert item["has_medical_cert"] is True
    assert "medical_cert_url" not in item


def test_anonymous_still_unauthorized(client, db_session):
    event_id = _published_event_with_medical(client, db_session, slug="med-wire-anon")
    assert client.get(f"/api/v1/events/{event_id}/participants").status_code == 401


def test_project_helpers_unit():
    from app.domain.medical_visibility import project_medical_flag

    assert project_medical_flag(True, allowed=False) is None
    assert project_medical_flag(False, allowed=False) is None
    assert project_medical_flag(True, allowed=True) is True
    assert project_medical_flag(False, allowed=True) is False
    assert project_medical_flag("yes", allowed=True) is None
