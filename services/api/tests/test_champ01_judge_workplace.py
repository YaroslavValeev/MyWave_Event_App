"""CHAMP-01: heat binding, judge score isolation, protocol RBAC, pack scale."""

from __future__ import annotations

from conftest import auth_header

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
    outsider = auth_header(client, f"{slug}-out@example.com", "participant")
    other = client.post(
        f"/api/v1/events/{event_id}/applications",
        headers=outsider,
        json={"category_id": None},
    )
    assert other.status_code == 201, other.text
    other_id = other.json()["id"]
    accepted = client.patch(
        f"/api/v1/events/{event_id}/applications/{other_id}",
        headers=org,
        json={"status": "accepted"},
    )
    assert accepted.status_code == 200, accepted.text
    client.patch(
        f"/api/v1/events/{event_id}/status",
        headers=org,
        json={"status": "live"},
    )
    return org, event_id, pid, heat_id, other_id


def test_engine_meta_exposes_pack_scale(client):
    org, event_id, _pid, _heat_id, _other = _event_with_heat(client, "champ01-scale")
    engine = client.get(f"/api/v1/events/{event_id}/scoring/engine", headers=org)
    assert engine.status_code == 200, engine.text
    body = engine.json()
    assert body["engine"] == "WSWS_DRIVE"
    assert body["min_score"] == 0
    assert body["max_score"] == 100
    assert body["score_step"] == 0.1
    assert body["rules_pack"] == "WSWS_WAKESURF_DRIVE"
    assert "rule-pack" in (body.get("scale_note") or "")


def test_heat_required_and_athlete_must_be_on_start_list(client):
    org, event_id, pid, heat_id, other_id = _event_with_heat(client, "champ01-heat")
    judge = auth_header(client, "champ01-heat-j@example.com", "judge")
    missing_heat = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={"participant_id": pid, "attempt_no": 1, "criteria": CRITERIA},
    )
    assert missing_heat.status_code == 400
    not_in_heat = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={
            "participant_id": other_id,
            "heat_id": heat_id,
            "attempt_no": 1,
            "criteria": CRITERIA,
        },
    )
    assert not_in_heat.status_code == 400
    ok = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={
            "participant_id": pid,
            "heat_id": heat_id,
            "attempt_no": 2,
            "criteria": CRITERIA,
        },
    )
    assert ok.status_code == 201, ok.text
    assert ok.json()["attempt_no"] == 2
    assert ok.json()["heat_id"] == heat_id


def test_judge_sees_athlete_name_on_roster(client):
    _org, event_id, pid, _heat_id, _other = _event_with_heat(client, "champ01-name")
    judge = auth_header(client, "champ01-name-j@example.com", "judge")
    roster = client.get(f"/api/v1/events/{event_id}/participants", headers=judge)
    assert roster.status_code == 200
    row = next(item for item in roster.json()["items"] if item["id"] == pid)
    assert not str(row["full_name"]).startswith("Участник №")


def test_judge_sees_only_own_sheets(client):
    _org, event_id, pid, heat_id, _other = _event_with_heat(client, "champ01-own")
    j1 = auth_header(client, "champ01-own-j1@example.com", "judge")
    j2 = auth_header(client, "champ01-own-j2@example.com", "judge")
    for headers in (j1, j2):
        posted = client.post(
            f"/api/v1/events/{event_id}/judge-scores",
            headers=headers,
            json={
                "participant_id": pid,
                "heat_id": heat_id,
                "attempt_no": 1,
                "criteria": CRITERIA,
            },
        )
        assert posted.status_code == 201, posted.text
    listed_j1 = client.get(f"/api/v1/events/{event_id}/judge-scores", headers=j1)
    listed_j2 = client.get(f"/api/v1/events/{event_id}/judge-scores", headers=j2)
    assert listed_j1.json()["total"] == 1
    assert listed_j2.json()["total"] == 1
    assert listed_j1.json()["items"][0]["judge_user_id"] != listed_j2.json()["items"][0]["judge_user_id"]


def test_judge_cannot_approve_protocol(client):
    org, event_id, _pid, _heat_id, _other = _event_with_heat(client, "champ01-proto")
    judge = auth_header(client, "champ01-proto-j@example.com", "judge")
    denied = client.post(
        f"/api/v1/events/{event_id}/official-protocol/revisions",
        headers=judge,
        json={"note": "judge should not approve"},
    )
    assert denied.status_code == 403
    # Organizer is allowed to attempt approval; readiness may still block with 400.
    attempted = client.post(
        f"/api/v1/events/{event_id}/official-protocol/revisions",
        headers=org,
        json={"note": "org"},
    )
    assert attempted.status_code in {201, 400}


def test_idempotent_replay_does_not_duplicate_sheet(client):
    _org, event_id, pid, heat_id, _other = _event_with_heat(client, "champ01-idem")
    judge = auth_header(client, "champ01-idem-j@example.com", "judge")
    headers = {**judge, "Idempotency-Key": "champ01-sheet-1"}
    first = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=headers,
        json={
            "participant_id": pid,
            "heat_id": heat_id,
            "attempt_no": 1,
            "criteria": CRITERIA,
        },
    )
    second = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=headers,
        json={
            "participant_id": pid,
            "heat_id": heat_id,
            "attempt_no": 1,
            "criteria": {**CRITERIA, "execution": 10},
        },
    )
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    listed = client.get(f"/api/v1/events/{event_id}/judge-scores", headers=judge)
    assert listed.json()["total"] == 1
