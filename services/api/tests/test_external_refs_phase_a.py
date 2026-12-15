"""Phase A: ExternalRef, venue_id, calendar link, catalogs."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.domain.legal_basis import LEGAL_BASIS_CODES, blocks_eligibility


def _dev_login(client: TestClient, email: str, role: str) -> str:
    res = client.post(
        "/api/v1/auth/dev-login",
        json={"email": email, "role": role, "display_name": "PhaseA"},
    )
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def test_legal_basis_media_does_not_block() -> None:
    assert blocks_eligibility("MED_REQUIRED_MISSING") is True
    assert blocks_eligibility("MEDIA_AD_CONSENT_MISSING") is False
    assert blocks_eligibility("PUBLISH_NAME_OPT_OUT") is False
    assert len(LEGAL_BASIS_CODES) >= 10


def test_venues_and_legal_basis_catalogs(client: TestClient) -> None:
    v = client.get("/api/v1/rules/venues")
    assert v.status_code == 200
    body = v.json()
    assert body["total"] >= 1
    assert "venue_nizhny_kaban_kazan" in body["venues"]

    lb = client.get("/api/v1/rules/legal-basis-codes")
    assert lb.status_code == 200
    assert lb.json()["version"] == "v0.1"
    assert lb.json()["codes"]["MEDIA_AD_CONSENT_MISSING"]["blocks_sport_eligibility"] is False


def test_create_event_with_venue_and_calendar_link(client: TestClient) -> None:
    token = _dev_login(client, "phase-a-org@example.com", "organizer")
    headers = {"Authorization": f"Bearer {token}"}

    created = client.post(
        "/api/v1/events",
        headers=headers,
        json={
            "slug": "phase-a-kazan-link",
            "title": "Phase A Kazan",
            "city": "Казань",
            "venue_id": "venue_nizhny_kaban_kazan",
            "calendar_event_id": "cal-fvls-2026-001",
            "status": "draft",
        },
    )
    assert created.status_code == 201, created.text
    event = created.json()
    assert event["venue_id"] == "venue_nizhny_kaban_kazan"
    assert event["venue"] == "Озеро Нижний Кабан, Казань"
    assert event["calendar_event_id"] == "cal-fvls-2026-001"
    event_id = event["id"]

    refs = client.get(f"/api/v1/events/{event_id}/external-refs", headers=headers)
    assert refs.status_code == 200, refs.text
    items = refs.json()["items"]
    assert any(
        r["system"] == "fvls_calendar" and r["external_id"] == "cal-fvls-2026-001" for r in items
    )

    relink = client.put(
        f"/api/v1/events/{event_id}/calendar-link",
        headers=headers,
        json={"calendar_event_id": "cal-fvls-2026-002"},
    )
    assert relink.status_code == 200, relink.text
    assert relink.json()["calendar_event_id"] == "cal-fvls-2026-002"
