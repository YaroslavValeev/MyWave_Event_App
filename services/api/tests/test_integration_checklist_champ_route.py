"""Integration #21+#22: checklist import → Event ID → eligibility → start list → score → protocol."""

from __future__ import annotations

from conftest import assign_judge, auth_header
from app.models.participant import Participant

CRITERIA = {
    "difficulty": 80,
    "risk": 70,
    "intensity": 75,
    "variety": 65,
    "execution": 85,
}


def test_checklist_event_eligibility_startlist_score_protocol(client, db_session):
    created = client.post(
        "/api/v1/checklist-imports",
        json={
            "template_id": "organizer-checklist",
            "template_version": "2026.12.1",
            "idempotency_key": "integration-checklist-champ-001",
            "wished_item_ids": ["judge-1-1"],
            "source": "site_checklist",
        },
    )
    assert created.status_code == 201, created.text
    import_id = created.json()["import_id"]

    org = auth_header(client, "integration-org@example.com", "organizer")
    consumed = client.post(f"/api/v1/checklist-imports/{import_id}/consume", headers=org)
    assert consumed.status_code == 200, consumed.text
    event_id = consumed.json()["event_id"]
    reused = client.post(f"/api/v1/checklist-imports/{import_id}/consume", headers=org)
    assert reused.json()["event_id"] == event_id
    assert reused.json()["reused"] is True

    checklist = client.get(f"/api/v1/events/{event_id}/organizer-checklist", headers=org)
    assert checklist.status_code == 200, checklist.text
    assert checklist.json()["total"] == 73

    profile = client.put(
        f"/api/v1/events/{event_id}/rules-profile",
        headers=org,
        json={
            "governing_body": "FVLS",
            "sanction_body": "IWWF",
            "discipline_codes": ["wakesurf_boat"],
            "scoring_mode": "structured",
        },
    )
    assert profile.status_code == 200, profile.text
    opened = client.patch(
        f"/api/v1/events/{event_id}/status",
        headers=org,
        json={"status": "registration_open"},
    )
    assert opened.status_code == 200, opened.text

    athlete = auth_header(client, "integration-athlete@example.com", "participant")
    applied = client.post(
        f"/api/v1/events/{event_id}/applications",
        headers=athlete,
        json={"category_id": None},
    )
    assert applied.status_code == 201, applied.text
    participant_id = applied.json()["id"]
    accepted = client.patch(
        f"/api/v1/events/{event_id}/applications/{participant_id}",
        headers=org,
        json={"status": "accepted"},
    )
    assert accepted.status_code == 200, accepted.text

    row = db_session.get(Participant, participant_id)
    assert row is not None
    row.birth_year = 1998
    row.has_medical_cert = True
    db_session.add(row)
    db_session.commit()

    eligibility = client.post(
        f"/api/v1/events/{event_id}/participants/{participant_id}/eligibility",
        headers=org,
    )
    assert eligibility.status_code == 200, eligibility.text
    assert eligibility.json()["allowed"] is True

    live = client.patch(
        f"/api/v1/events/{event_id}/status",
        headers=org,
        json={"status": "live"},
    )
    assert live.status_code == 200, live.text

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
        json={"participant_id": participant_id, "start_order": 1, "bib_number": "11"},
    )
    assert added.status_code == 201, added.text
    start = client.get(
        f"/api/v1/events/{event_id}/heats/{heat_id}/start-list",
        headers=org,
    )
    assert start.status_code == 200
    assert start.json()["total"] == 1

    judge = auth_header(client, "integration-judge@example.com", "judge")
    assign_judge(client, org, event_id, judge, heat_id)
    scored = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={
            "participant_id": participant_id,
            "heat_id": heat_id,
            "attempt_no": 1,
            "criteria": CRITERIA,
        },
    )
    assert scored.status_code == 201, scored.text
    assert scored.json()["heat_id"] == heat_id

    protocol = client.get(f"/api/v1/events/{event_id}/official-protocol", headers=org)
    assert protocol.status_code == 200, protocol.text
    body = protocol.json()
    assert body["event"]["id"] == event_id
    heat_row = next(item for item in body["heats"] if item["id"] == heat_id)
    assert any(entry["participant_id"] == participant_id for entry in heat_row["start_list"])
    assert any(score.get("participant_id") == participant_id for score in body["judge_scores"])
    # Учебный/live протокол читается; официальная ревизия без публикации не утверждается.
    assert body["readiness"]["official_ready"] is False
