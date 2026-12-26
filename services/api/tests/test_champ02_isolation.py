"""CHAMP-02: lost-response retry and LAN isolation of test auth."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import get_settings
from app.db import get_db
from app.main import create_app
from app.models import Base
from conftest import assign_judge, auth_header
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from collections.abc import Generator

CRITERIA = {
    "difficulty": 80,
    "risk": 70,
    "intensity": 75,
    "variety": 65,
    "execution": 85,
}


def _event_with_heat(client, slug: str):
    org = auth_header(client, f"{slug}-org@example.com", "organizer")
    created = client.post(
        "/api/v1/events",
        headers=org,
        json={
            "slug": slug,
            "title": slug,
            "status": "draft",
            "rules_profile": {
                "governing_body": "FVLS",
                "sanction_body": "IWWF",
                "discipline_codes": ["wakesurf_boat"],
                "scoring_mode": "structured",
            },
        },
    )
    assert created.status_code == 201, created.text
    event_id = created.json()["id"]
    client.patch(
        f"/api/v1/events/{event_id}/status",
        headers=org,
        json={"status": "registration_open"},
    )
    athlete = auth_header(client, f"{slug}-ath@example.com", "participant")
    app = client.post(
        f"/api/v1/events/{event_id}/applications",
        headers=athlete,
        json={"category_id": None},
    )
    assert app.status_code == 201, app.text
    pid = app.json()["id"]
    client.patch(
        f"/api/v1/events/{event_id}/applications/{pid}",
        headers=org,
        json={"status": "accepted"},
    )
    heat = client.post(
        f"/api/v1/events/{event_id}/heats",
        headers=org,
        json={"code": "H1", "title": "Heat 1", "heat_number": 1},
    )
    assert heat.status_code == 201, heat.text
    heat_id = heat.json()["id"]
    added = client.post(
        f"/api/v1/events/{event_id}/heats/{heat_id}/start-list",
        headers=org,
        json={"participant_id": pid, "start_order": 1, "bib_number": "11"},
    )
    assert added.status_code == 201, added.text
    client.patch(
        f"/api/v1/events/{event_id}/status",
        headers=org,
        json={"status": "live"},
    )
    return org, event_id, pid, heat_id


def test_lost_response_retry_after_accepted_update_does_not_duplicate(client):
    """Server accepted an update, HTTP response was lost, client retries the same body."""
    org, event_id, pid, heat_id = _event_with_heat(client, "champ02-lost")
    judge = auth_header(client, "champ02-lost-j@example.com", "judge")
    assign_judge(client, org, event_id, judge, heat_id)
    created = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers={**judge, "Idempotency-Key": "create-sheet-1"},
        json={
            "participant_id": pid,
            "heat_id": heat_id,
            "attempt_no": 1,
            "criteria": CRITERIA,
            "idempotency_key": "create-sheet-1",
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["version"] == 1

    update_body = {
        "participant_id": pid,
        "heat_id": heat_id,
        "attempt_no": 1,
        "criteria": {**CRITERIA, "risk": 71},
        "expected_version": 1,
        "idempotency_key": "update-sheet-1",
    }
    accepted = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers={**judge, "Idempotency-Key": "update-sheet-1"},
        json=update_body,
    )
    assert accepted.status_code == 201, accepted.text
    assert accepted.json()["version"] == 2
    accepted_id = accepted.json()["id"]
    accepted_total = accepted.json()["total"]

    # Client never saw `accepted` and retries the identical request.
    retry = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers={**judge, "Idempotency-Key": "update-sheet-1"},
        json=update_body,
    )
    assert retry.status_code == 201, retry.text
    assert retry.json()["id"] == accepted_id
    assert retry.json()["version"] == 2
    assert retry.json()["total"] == accepted_total
    assert retry.json()["criteria"]["risk"] == 71

    listed = client.get(f"/api/v1/events/{event_id}/judge-scores", headers=judge)
    assert listed.json()["total"] == 1
    sheet = listed.json()["items"][0]
    assert sheet["id"] == accepted_id
    assert sheet["version"] == 2
    assert sheet["criteria"]["risk"] == 71


def test_lost_response_retry_with_changed_scores_is_409(client):
    org, event_id, pid, heat_id = _event_with_heat(client, "champ02-lost-conflict")
    judge = auth_header(client, "champ02-lost-conflict-j@example.com", "judge")
    assign_judge(client, org, event_id, judge, heat_id)
    created = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={"participant_id": pid, "heat_id": heat_id, "attempt_no": 1, "criteria": CRITERIA},
    )
    assert created.status_code == 201, created.text
    accepted = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers={**judge, "Idempotency-Key": "update-sheet-conflict"},
        json={
            "participant_id": pid,
            "heat_id": heat_id,
            "attempt_no": 1,
            "criteria": {**CRITERIA, "risk": 71},
            "expected_version": 1,
            "idempotency_key": "update-sheet-conflict",
        },
    )
    assert accepted.status_code == 201, accepted.text

    conflict = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers={**judge, "Idempotency-Key": "update-sheet-conflict"},
        json={
            "participant_id": pid,
            "heat_id": heat_id,
            "attempt_no": 1,
            "criteria": {**CRITERIA, "risk": 72},
            "expected_version": 1,
            "idempotency_key": "update-sheet-conflict",
        },
    )
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["error"]["code"] == "idempotency_conflict"
    assert "тихой перезаписи нет" in conflict.json()["error"]["message"]
    listed = client.get(f"/api/v1/events/{event_id}/judge-scores", headers=judge)
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["version"] == 2
    assert listed.json()["items"][0]["criteria"]["risk"] == 71


def test_stale_retry_without_matching_key_is_409(client):
    org, event_id, pid, heat_id = _event_with_heat(client, "champ02-stale")
    judge = auth_header(client, "champ02-stale-j@example.com", "judge")
    assign_judge(client, org, event_id, judge, heat_id)
    created = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={"participant_id": pid, "heat_id": heat_id, "attempt_no": 1, "criteria": CRITERIA},
    )
    assert created.status_code == 201, created.text
    accepted = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={
            "participant_id": pid,
            "heat_id": heat_id,
            "attempt_no": 1,
            "criteria": {**CRITERIA, "risk": 71},
            "expected_version": 1,
        },
    )
    assert accepted.status_code == 201, accepted.text
    stale = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={
            "participant_id": pid,
            "heat_id": heat_id,
            "attempt_no": 1,
            "criteria": {**CRITERIA, "risk": 73},
            "expected_version": 1,
        },
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["error"]["code"] == "version_conflict"
    assert "silent overwrite" in stale.json()["error"]["message"] or "без silent overwrite" in stale.json()["error"]["message"]
    listed = client.get(f"/api/v1/events/{event_id}/judge-scores", headers=judge)
    assert listed.json()["items"][0]["version"] == 2
    assert listed.json()["items"][0]["criteria"]["risk"] == 71


def _lan_client() -> TestClient:
    get_settings.cache_clear()
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    testing_session_local = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, future=True
    )
    Base.metadata.create_all(bind=engine)
    app = create_app()

    def _override_get_db() -> Generator[Session, None, None]:
        session = testing_session_local()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _override_get_db
    return TestClient(app, client=("192.168.1.50", 41000))


def test_dev_login_forbidden_from_lan_client():
    with _lan_client() as lan:
        response = lan.post(
            "/api/v1/auth/dev-login",
            json={"email": "lan-org@example.com", "role": "organizer"},
        )
        assert response.status_code == 403, response.text
        assert response.json()["error"]["code"] == "dev_login_loopback_only"


def test_otp_not_returned_to_lan_client():
    with _lan_client() as lan:
        # LAN client uses a separate in-memory DB, so register there too.
        lan_reg = lan.post(
            "/api/v1/auth/register",
            json={
                "phone": "+79001000998",
                "email": "champ02-otp-lan@example.com",
                "display_name": "Синтетик OTP LAN",
                "requested_role": "participant",
                "accept_terms": True,
                "accept_privacy": True,
            },
        )
        assert lan_reg.status_code == 200, lan_reg.text
        otp = lan.post("/api/v1/auth/phone/request-otp", json={"phone": "+79001000998"})
        assert otp.status_code == 200, otp.text
        assert otp.json().get("dev_otp") in (None, "")
