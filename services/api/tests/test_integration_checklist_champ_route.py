"""Integration #21+#22: Site import → Event ID → heats/judges/scores → protocol = табло."""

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
CRITERIA_H2 = {**CRITERIA, "execution": 40, "difficulty": 40}
CRITERIA_J2 = {**CRITERIA, "risk": 60}
SITE_IMPORT_KEY = "site-126-checklist-champ-001"


def _tick_item(client, org, event_id: int, item_code: str, status: str) -> dict:
    checklist = client.get(f"/api/v1/events/{event_id}/organizer-checklist", headers=org)
    assert checklist.status_code == 200, checklist.text
    item = next(row for row in checklist.json()["items"] if row["item_id"] == item_code)
    patched = client.patch(
        f"/api/v1/events/{event_id}/organizer-checklist/{item['id']}",
        headers=org,
        json={"status": status, "comment": "Галочка организатора после импорта"},
    )
    assert patched.status_code == 200, patched.text
    return patched.json()


def _accept_athlete(client, db_session, org, event_id: int, email: str) -> int:
    athlete = auth_header(client, email, "participant")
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
    return participant_id


def _add_start(client, org, event_id: int, heat_id: int, participant_id: int, order: int, bib: str):
    added = client.post(
        f"/api/v1/events/{event_id}/heats/{heat_id}/start-list",
        headers=org,
        json={"participant_id": participant_id, "start_order": order, "bib_number": bib},
    )
    assert added.status_code == 201, added.text
    return added.json()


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

    participant_id = _accept_athlete(
        client, db_session, org, event_id, "integration-athlete@example.com"
    )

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
    _add_start(client, org, event_id, heat_id, participant_id, 1, "11")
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


def test_site_126_reimport_heats_offline_aggregate_protocol_matches_scoreboard(client, db_session):
    created = client.post(
        "/api/v1/checklist-imports",
        json={
            "template_id": "organizer-checklist",
            "template_version": "2026.12.1",
            "idempotency_key": SITE_IMPORT_KEY,
            "wished_item_ids": ["judge-1-1", "aqua-2-1"],
            "source": "site_checklist",
        },
    )
    assert created.status_code == 201, created.text
    import_id = created.json()["import_id"]

    org = auth_header(client, "site126-org@example.com", "organizer")
    consumed = client.post(f"/api/v1/checklist-imports/{import_id}/consume", headers=org)
    assert consumed.status_code == 200, consumed.text
    event_id = consumed.json()["event_id"]

    ticked = _tick_item(client, org, event_id, "aqua-2-1", "in_progress")
    confirmed = _tick_item(client, org, event_id, "judge-1-1", "confirmed")

    reimported = client.post(
        "/api/v1/checklist-imports",
        json={
            "template_id": "organizer-checklist",
            "template_version": "2026.12.1",
            "idempotency_key": SITE_IMPORT_KEY,
            "wished_item_ids": ["judge-1-1"],
            "source": "site_checklist",
        },
    )
    assert reimported.status_code == 201, reimported.text
    assert reimported.json()["import_id"] == import_id
    assert reimported.json()["reused"] is True
    reconsumed = client.post(f"/api/v1/checklist-imports/{import_id}/consume", headers=org)
    assert reconsumed.status_code == 200, reconsumed.text
    assert reconsumed.json()["event_id"] == event_id
    assert reconsumed.json()["reused"] is True

    after = client.get(f"/api/v1/events/{event_id}/organizer-checklist", headers=org)
    assert after.status_code == 200, after.text
    by_code = {row["item_id"]: row for row in after.json()["items"]}
    assert by_code["aqua-2-1"]["status"] == "in_progress"
    assert by_code["aqua-2-1"]["comment"] == ticked["comment"]
    assert by_code["judge-1-1"]["status"] == "confirmed"
    assert by_code["judge-1-1"]["id"] == confirmed["id"]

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

    athlete_a = _accept_athlete(client, db_session, org, event_id, "site126-a@example.com")
    athlete_b = _accept_athlete(client, db_session, org, event_id, "site126-b@example.com")
    athlete_c = _accept_athlete(client, db_session, org, event_id, "site126-c@example.com")

    live = client.patch(f"/api/v1/events/{event_id}/status", headers=org, json={"status": "live"})
    assert live.status_code == 200, live.text

    heat1 = client.post(
        f"/api/v1/events/{event_id}/heats",
        headers=org,
        json={"code": "H1", "title": "Heat 1", "heat_number": 1},
    )
    heat2 = client.post(
        f"/api/v1/events/{event_id}/heats",
        headers=org,
        json={"code": "H2", "title": "Heat 2", "heat_number": 2},
    )
    assert heat1.status_code == 201, heat1.text
    assert heat2.status_code == 201, heat2.text
    heat1_id = heat1.json()["id"]
    heat2_id = heat2.json()["id"]

    _add_start(client, org, event_id, heat1_id, athlete_a, 1, "11")
    dns_entry = _add_start(client, org, event_id, heat1_id, athlete_b, 2, "12")
    _add_start(client, org, event_id, heat2_id, athlete_a, 1, "21")
    dnf_entry = _add_start(client, org, event_id, heat2_id, athlete_c, 2, "22")

    dns = client.patch(
        f"/api/v1/events/{event_id}/heats/{heat1_id}/start-list/{dns_entry['id']}/status",
        headers=org,
        json={"status": "dns"},
    )
    dnf = client.patch(
        f"/api/v1/events/{event_id}/heats/{heat2_id}/start-list/{dnf_entry['id']}/status",
        headers=org,
        json={"status": "dnf"},
    )
    assert dns.status_code == 200, dns.text
    assert dnf.status_code == 200, dnf.text

    judge1 = auth_header(client, "site126-j1@example.com", "judge")
    judge2 = auth_header(client, "site126-j2@example.com", "judge")
    stranger = auth_header(client, "site126-j-out@example.com", "judge")
    for heat_id in (heat1_id, heat2_id):
        assign_judge(client, org, event_id, judge1, heat_id)
        assign_judge(client, org, event_id, judge2, heat_id)

    denied_score = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=stranger,
        json={
            "participant_id": athlete_a,
            "heat_id": heat1_id,
            "attempt_no": 1,
            "criteria": CRITERIA,
        },
    )
    assert denied_score.status_code == 403, denied_score.text
    denied_roster = client.get(f"/api/v1/events/{event_id}/participants", headers=stranger)
    assert denied_roster.status_code == 403, denied_roster.text

    dns_score = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge1,
        json={
            "participant_id": athlete_b,
            "heat_id": heat1_id,
            "attempt_no": 1,
            "criteria": CRITERIA,
        },
    )
    dnf_score = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge1,
        json={
            "participant_id": athlete_c,
            "heat_id": heat2_id,
            "attempt_no": 1,
            "criteria": CRITERIA,
        },
    )
    assert dns_score.status_code == 400, dns_score.text
    assert dnf_score.status_code == 400, dnf_score.text

    offline_headers = {**judge1, "Idempotency-Key": "site126-offline-h1-a1"}
    first = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=offline_headers,
        json={
            "participant_id": athlete_a,
            "heat_id": heat1_id,
            "attempt_no": 1,
            "criteria": CRITERIA,
        },
    )
    assert first.status_code == 201, first.text
    replay = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=offline_headers,
        json={
            "participant_id": athlete_a,
            "heat_id": heat1_id,
            "attempt_no": 1,
            "criteria": CRITERIA,
        },
    )
    assert replay.status_code in {200, 201}, replay.text
    assert replay.json()["id"] == first.json()["id"]
    conflict = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=offline_headers,
        json={
            "participant_id": athlete_a,
            "heat_id": heat1_id,
            "attempt_no": 1,
            "criteria": {**CRITERIA, "execution": 10},
        },
    )
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["error"]["code"] == "idempotency_conflict"

    j1_h1_a2 = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge1,
        json={
            "participant_id": athlete_a,
            "heat_id": heat1_id,
            "attempt_no": 2,
            "criteria": CRITERIA,
        },
    )
    j2_h1_a1 = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge2,
        json={
            "participant_id": athlete_a,
            "heat_id": heat1_id,
            "attempt_no": 1,
            "criteria": CRITERIA_J2,
        },
    )
    j1_h2_a1 = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge1,
        json={
            "participant_id": athlete_a,
            "heat_id": heat2_id,
            "attempt_no": 1,
            "criteria": CRITERIA_H2,
        },
    )
    j2_h2_a1 = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge2,
        json={
            "participant_id": athlete_a,
            "heat_id": heat2_id,
            "attempt_no": 1,
            "criteria": CRITERIA_H2,
        },
    )
    for response in (j1_h1_a2, j2_h1_a1, j1_h2_a1, j2_h2_a1):
        assert response.status_code == 201, response.text

    stale = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge1,
        json={
            "participant_id": athlete_a,
            "heat_id": heat1_id,
            "attempt_no": 1,
            "criteria": {**CRITERIA, "risk": 11},
            "expected_version": 99,
        },
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["error"]["code"] == "version_conflict"

    listed_j1 = client.get(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge1,
        params={"heat_id": heat1_id, "participant_id": athlete_a},
    )
    listed_j2 = client.get(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge2,
        params={"heat_id": heat1_id, "participant_id": athlete_a},
    )
    assert listed_j1.status_code == 200, listed_j1.text
    assert listed_j2.status_code == 200, listed_j2.text
    j1_attempt1 = [
        row
        for row in listed_j1.json()["items"]
        if row["attempt_no"] == 1 and row["heat_id"] == heat1_id
    ]
    assert len(j1_attempt1) == 1
    assert j1_attempt1[0]["id"] == first.json()["id"]
    assert j1_attempt1[0]["criteria"]["execution"] == CRITERIA["execution"]
    assert all(row["judge_user_id"] != j1_attempt1[0]["judge_user_id"] for row in listed_j2.json()["items"])
    assert listed_j2.json()["total"] == 1

    missing_heat = client.post(
        f"/api/v1/events/{event_id}/judge-scores/aggregate",
        headers=org,
        json={"participant_id": athlete_a, "attempt_no": 1, "write_result_draft": False},
    )
    assert missing_heat.status_code == 400, missing_heat.text
    assert missing_heat.json()["error"]["code"] == "heat_required"

    agg_h1 = client.post(
        f"/api/v1/events/{event_id}/judge-scores/aggregate",
        headers=org,
        json={
            "participant_id": athlete_a,
            "heat_id": heat1_id,
            "attempt_no": 1,
            "write_result_draft": True,
        },
    )
    agg_h2 = client.post(
        f"/api/v1/events/{event_id}/judge-scores/aggregate",
        headers=org,
        json={
            "participant_id": athlete_a,
            "heat_id": heat2_id,
            "attempt_no": 1,
            "write_result_draft": True,
        },
    )
    assert agg_h1.status_code == 200, agg_h1.text
    assert agg_h2.status_code == 200, agg_h2.text
    assert agg_h1.json()["judge_count"] == 2
    assert agg_h2.json()["judge_count"] == 2
    assert agg_h1.json()["panel_score"] != agg_h2.json()["panel_score"]

    protocol = client.get(f"/api/v1/events/{event_id}/official-protocol", headers=org)
    assert protocol.status_code == 200, protocol.text
    body = protocol.json()
    assert body["event"]["id"] == event_id
    heat_ids = {item["id"] for item in body["heats"]}
    assert {heat1_id, heat2_id} <= heat_ids
    h1_row = next(item for item in body["heats"] if item["id"] == heat1_id)
    h2_row = next(item for item in body["heats"] if item["id"] == heat2_id)
    assert any(
        entry["participant_id"] == athlete_b and entry["status"] == "dns"
        for entry in h1_row["start_list"]
    )
    assert any(
        entry["participant_id"] == athlete_c and entry["status"] == "dnf"
        for entry in h2_row["start_list"]
    )

    board = client.get(
        f"/api/v1/events/{event_id}/scoreboard",
        headers=org,
        params={"include_unofficial": True},
    )
    assert board.status_code == 200, board.text
    board_by_result = {
        row["result_id"]: row for row in board.json()["entries"] if row["result_id"] > 0
    }
    for result in body["results"]:
        matched = board_by_result.get(result["id"])
        assert matched is not None, result
        assert matched["participant_id"] == result["participant_id"]
        assert matched["status"] == result["status"]
        assert matched["score"] == result["score"]
        assert matched["place"] == result["place"]

    flags = {
        row["participant_id"]: row.get("run_flag")
        for row in board.json()["entries"]
        if row.get("run_flag")
    }
    assert flags.get(athlete_b) == "DNS"
    assert flags.get(athlete_c) == "DNF"
    assert body["readiness"]["official_ready"] is False
