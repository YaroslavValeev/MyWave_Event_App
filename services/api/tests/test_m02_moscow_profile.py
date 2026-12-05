"""M02 Moscow June 2027 — synthetic event profile (no PII, no production)."""

from __future__ import annotations

import json
from io import BytesIO
from pathlib import Path

from conftest import auth_header

FIXTURE = Path(__file__).parent / "fixtures" / "m02_moscow_2027.json"

# Synthetic labels only — not real athletes.
SYN_ATHLETES = (
    ("syn-m02-a1@example.com", "SYN-M02-A01"),
    ("syn-m02-a2@example.com", "SYN-M02-A02"),
)


def _load_profile() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _create_m02_event(client, *, slug: str, org_email: str = "m02-org@example.com"):
    profile = _load_profile()
    org = auth_header(client, org_email, "organizer")
    payload = {
        "slug": slug,
        "title": profile["title"],
        "description": profile["description"],
        "city": profile["city"],
        "venue": profile["venue"],
        "starts_at": profile["starts_at"],
        "ends_at": profile["ends_at"],
        "status": "draft",
        "rules_profile": profile["rules_profile"],
    }
    created = client.post("/api/v1/events", headers=org, json=payload)
    assert created.status_code == 201, created.text
    return org, created.json(), profile


def test_m02_fixture_disciplines_in_catalog(client):
    catalog = client.get("/api/v1/rules/catalog")
    assert catalog.status_code == 200, catalog.text
    disciplines = catalog.json()["disciplines"]
    packs = catalog.json()["rules_packs"]
    profile = _load_profile()

    for code in profile["rules_profile"]["discipline_codes"]:
        assert code in disciplines, f"missing discipline: {code}"

    for code, pack in profile["expected_rules_packs"].items():
        assert pack in packs, f"missing rules pack: {pack}"
        assert disciplines[code]["default_rules_pack"] == pack


def test_m02_create_synthetic_draft_event(client):
    profile_slug = _load_profile()["slug"]
    org, body, profile = _create_m02_event(client, slug=profile_slug)
    assert body["slug"] == profile_slug
    assert body["city"] == "Москва"
    assert body["status"] == "draft"
    assert "Вейкборд" in (body.get("disciplines") or "")

    event_id = body["id"]
    rules = client.get(f"/api/v1/events/{event_id}/rules-profile", headers=org)
    assert rules.status_code == 200, rules.text
    rules_body = rules.json()
    assert set(rules_body["discipline_codes"]) == set(
        profile["rules_profile"]["discipline_codes"]
    )
    assert rules_body["rules_packs"] == profile["expected_rules_packs"]
    assert rules_body["scoring_mode"] == "photo_protocol"
    assert rules_body["governing_body"] == "FVLS"


def test_m02_participants_then_protocol_capture(client, tmp_path, monkeypatch):
    """Учебный сценарий: открыть регистрацию → принять синтетических → фото-протокол."""
    org, body, _profile = _create_m02_event(
        client, slug="m02-moscow-2027-06-journey", org_email="m02-journey-org@example.com"
    )
    event_id = body["id"]

    opened = client.patch(
        f"/api/v1/events/{event_id}/status",
        headers=org,
        json={"status": "registration_open"},
    )
    assert opened.status_code == 200, opened.text

    accepted_ids: list[int] = []
    for email, _label in SYN_ATHLETES:
        athlete = auth_header(client, email, "participant")
        app = client.post(
            f"/api/v1/events/{event_id}/applications",
            headers=athlete,
            json={"region": "Москва", "club": "SYN-CLUB"},
        )
        assert app.status_code == 201, app.text
        app_id = app.json()["id"]
        accepted = client.patch(
            f"/api/v1/events/{event_id}/applications/{app_id}",
            headers=org,
            json={"status": "accepted"},
        )
        assert accepted.status_code == 200, accepted.text
        accepted_ids.append(app_id)

    roster = client.get(f"/api/v1/events/{event_id}/participants", headers=org)
    assert roster.status_code == 200, roster.text
    items = roster.json()["items"]
    assert len(items) >= 2
    roster_ids = {item["id"] for item in items}
    assert set(accepted_ids).issubset(roster_ids)
    for item in items:
        assert "phone" not in item
        assert "medical_cert_url" not in item

    from app.config import Settings, get_settings

    get_settings.cache_clear()
    monkeypatch.setattr(Settings, "repo_root", property(lambda self: tmp_path))
    get_settings.cache_clear()
    (tmp_path / "data" / "protocols").mkdir(parents=True, exist_ok=True)

    judge = auth_header(client, "m02-journey-judge@example.com", "judge")
    png = BytesIO(b"\x89PNG\r\n\x1a\nm02-syn-protocol")
    upload = client.post(
        f"/api/v1/events/{event_id}/protocol-captures",
        headers=judge,
        files={"file": ("m02-heat1.png", png, "image/png")},
        data={"title": "SYN M02 лист судьи", "kind": "judge_sheet", "notes": "heat-1"},
    )
    assert upload.status_code == 201, upload.text
    capture = upload.json()
    assert capture["status"] == "draft"
    assert capture["kind"] == "judge_sheet"

    verified = client.patch(
        f"/api/v1/events/{event_id}/protocol-captures/{capture['id']}",
        headers=org,
        json={"status": "verified", "extracted": {"note": "synthetic-only"}},
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["status"] == "verified"

    listed = client.get(f"/api/v1/events/{event_id}/protocol-captures", headers=org)
    assert listed.status_code == 200, listed.text
    assert listed.json()["total"] >= 1
