"""CHAMP-01: heat binding, judge assignment, isolation, protocol RBAC, pack scale."""

from __future__ import annotations

from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.db import get_db
from app.main import create_app
from app.models import Base
from conftest import assign_judge, auth_header, register_payload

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
    return org, event_id, pid, heat_id, other_id, added.json()["id"]


def test_engine_meta_exposes_pack_scale(client):
    org, event_id, _pid, _heat_id, _other, _entry = _event_with_heat(client, "champ01-scale")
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
    org, event_id, pid, heat_id, other_id, _entry = _event_with_heat(client, "champ01-heat")
    judge = auth_header(client, "champ01-heat-j@example.com", "judge")
    assign_judge(client, org, event_id, judge, heat_id)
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


def test_assigned_judge_sees_athlete_name_unassigned_does_not(client):
    org, event_id, pid, heat_id, _other, _entry = _event_with_heat(client, "champ01-name")
    assigned = auth_header(client, "champ01-name-j@example.com", "judge")
    stranger = auth_header(client, "champ01-name-stranger@example.com", "judge")
    assign_judge(client, org, event_id, assigned, heat_id)

    denied = client.get(f"/api/v1/events/{event_id}/participants", headers=stranger)
    assert denied.status_code == 403

    roster = client.get(f"/api/v1/events/{event_id}/participants", headers=assigned)
    assert roster.status_code == 200
    row = next(item for item in roster.json()["items"] if item["id"] == pid)
    assert not str(row["full_name"]).startswith("Участник №")


def test_judge_sees_only_own_sheets(client):
    org, event_id, pid, heat_id, _other, _entry = _event_with_heat(client, "champ01-own")
    j1 = auth_header(client, "champ01-own-j1@example.com", "judge")
    j2 = auth_header(client, "champ01-own-j2@example.com", "judge")
    for headers in (j1, j2):
        assign_judge(client, org, event_id, headers, heat_id)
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
    org, event_id, _pid, _heat_id, _other, _entry = _event_with_heat(client, "champ01-proto")
    judge = auth_header(client, "champ01-proto-j@example.com", "judge")
    denied = client.post(
        f"/api/v1/events/{event_id}/official-protocol/revisions",
        headers=judge,
        json={"note": "judge should not approve"},
    )
    assert denied.status_code == 403
    attempted = client.post(
        f"/api/v1/events/{event_id}/official-protocol/revisions",
        headers=org,
        json={"note": "org"},
    )
    # CHAMP-03.1: organizer без роли главного судьи не утверждает протокол
    assert attempted.status_code in {403, 400}


def test_idempotent_replay_does_not_duplicate_sheet(client):
    org, event_id, pid, heat_id, _other, _entry = _event_with_heat(client, "champ01-idem")
    judge = auth_header(client, "champ01-idem-j@example.com", "judge")
    assign_judge(client, org, event_id, judge, heat_id)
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
    replay = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=headers,
        json={
            "participant_id": pid,
            "heat_id": heat_id,
            "attempt_no": 1,
            "criteria": CRITERIA,
        },
    )
    conflict = client.post(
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
    assert replay.status_code == 201
    assert first.json()["id"] == replay.json()["id"]
    assert conflict.status_code == 409, conflict.text
    assert conflict.json()["error"]["code"] == "idempotency_conflict"
    listed = client.get(f"/api/v1/events/{event_id}/judge-scores", headers=judge)
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["criteria"]["execution"] == CRITERIA["execution"]


def test_unassigned_judge_cannot_write_or_read_heat(client):
    org, event_id, pid, heat_id, _other, _entry = _event_with_heat(client, "champ01-unassigned")
    judge = auth_header(client, "champ01-unassigned-j@example.com", "judge")
    posted = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={
            "participant_id": pid,
            "heat_id": heat_id,
            "attempt_no": 1,
            "criteria": CRITERIA,
        },
    )
    assert posted.status_code == 403
    listed = client.get(f"/api/v1/events/{event_id}/judge-scores", headers=judge)
    assert listed.status_code == 403
    start = client.get(
        f"/api/v1/events/{event_id}/heats/{heat_id}/start-list",
        headers=judge,
    )
    assert start.status_code == 403
    heats = client.get(f"/api/v1/events/{event_id}/heats", headers=judge)
    assert heats.status_code == 200
    assert heats.json()["total"] == 0


def test_same_athlete_in_two_heats_keeps_separate_sheets(client):
    org, event_id, pid, heat_id, _other, _entry = _event_with_heat(client, "champ01-twoheats")
    heat2 = client.post(
        f"/api/v1/events/{event_id}/heats",
        headers=org,
        json={"code": "H2", "title": "Heat 2", "heat_number": 2},
    )
    assert heat2.status_code == 201, heat2.text
    heat2_id = heat2.json()["id"]
    added = client.post(
        f"/api/v1/events/{event_id}/heats/{heat2_id}/start-list",
        headers=org,
        json={"participant_id": pid, "start_order": 1, "bib_number": "21"},
    )
    assert added.status_code == 201, added.text
    judge = auth_header(client, "champ01-twoheats-j@example.com", "judge")
    assign_judge(client, org, event_id, judge, heat_id)
    assign_judge(client, org, event_id, judge, heat2_id)
    first = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={"participant_id": pid, "heat_id": heat_id, "attempt_no": 1, "criteria": CRITERIA},
    )
    second = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={
            "participant_id": pid,
            "heat_id": heat2_id,
            "attempt_no": 1,
            "criteria": {**CRITERIA, "execution": 90},
        },
    )
    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    assert first.json()["id"] != second.json()["id"]
    listed = client.get(f"/api/v1/events/{event_id}/judge-scores", headers=judge)
    assert listed.json()["total"] == 2


def test_two_attempts_are_independent_sheets(client):
    org, event_id, pid, heat_id, _other, _entry = _event_with_heat(client, "champ01-attempts")
    judge = auth_header(client, "champ01-attempts-j@example.com", "judge")
    assign_judge(client, org, event_id, judge, heat_id)
    first = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={"participant_id": pid, "heat_id": heat_id, "attempt_no": 1, "criteria": CRITERIA},
    )
    second = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={
            "participant_id": pid,
            "heat_id": heat_id,
            "attempt_no": 2,
            "criteria": {**CRITERIA, "risk": 60},
        },
    )
    assert first.status_code == 201, first.text
    assert second.status_code == 201, second.text
    assert first.json()["id"] != second.json()["id"]
    listed = client.get(f"/api/v1/events/{event_id}/judge-scores", headers=judge)
    assert listed.json()["total"] == 2


def test_dns_and_dnf_cannot_be_scored(client):
    org, event_id, pid, heat_id, _other, entry_id = _event_with_heat(client, "champ01-dns")
    judge = auth_header(client, "champ01-dns-j@example.com", "judge")
    assign_judge(client, org, event_id, judge, heat_id)
    dns = client.patch(
        f"/api/v1/events/{event_id}/heats/{heat_id}/start-list/{entry_id}/status",
        headers=org,
        json={"status": "dns"},
    )
    assert dns.status_code == 200, dns.text
    denied = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={"participant_id": pid, "heat_id": heat_id, "attempt_no": 1, "criteria": CRITERIA},
    )
    assert denied.status_code == 400
    assert denied.json()["error"]["code"] == "athlete_not_scorable"

    dnf_event = _event_with_heat(client, "champ01-dnf")
    org2, event2, pid2, heat2, _o, entry2 = dnf_event
    judge2 = auth_header(client, "champ01-dnf-j@example.com", "judge")
    assign_judge(client, org2, event2, judge2, heat2)
    marked = client.patch(
        f"/api/v1/events/{event2}/heats/{heat2}/start-list/{entry2}/status",
        headers=org2,
        json={"status": "dnf"},
    )
    assert marked.status_code == 200, marked.text
    denied_dnf = client.post(
        f"/api/v1/events/{event2}/judge-scores",
        headers=judge2,
        json={"participant_id": pid2, "heat_id": heat2, "attempt_no": 1, "criteria": CRITERIA},
    )
    assert denied_dnf.status_code == 400
    assert denied_dnf.json()["error"]["code"] == "athlete_not_scorable"


def test_update_requires_version_and_conflict(client):
    org, event_id, pid, heat_id, _other, _entry = _event_with_heat(client, "champ01-ver")
    judge = auth_header(client, "champ01-ver-j@example.com", "judge")
    assign_judge(client, org, event_id, judge, heat_id)
    created = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={"participant_id": pid, "heat_id": heat_id, "attempt_no": 1, "criteria": CRITERIA},
    )
    assert created.status_code == 201, created.text
    missing = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={
            "participant_id": pid,
            "heat_id": heat_id,
            "attempt_no": 1,
            "criteria": {**CRITERIA, "risk": 71},
        },
    )
    assert missing.status_code == 409
    assert missing.json()["error"]["code"] == "version_required"
    conflict = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={
            "participant_id": pid,
            "heat_id": heat_id,
            "attempt_no": 1,
            "criteria": {**CRITERIA, "risk": 72},
            "expected_version": 99,
        },
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "version_conflict"


def test_assigned_judge_sees_fio_only_for_athletes_in_assigned_heats(client):
    org = auth_header(client, "champ01-fio-org@example.com", "organizer")
    created = client.post(
        "/api/v1/events",
        headers=org,
        json={
            "slug": "champ01-fio",
            "title": "champ01-fio",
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

    athletes = []
    for idx, name in enumerate(("Скрытый Альфа", "Скрытый Браво"), start=1):
        reg = client.post(
            "/api/v1/auth/register",
            json=register_payload(
                email=f"champ01-fio-a{idx}@example.com",
                phone=f"+7900111224{idx}",
                display_name=name,
                accept_publish_name=False,
            ),
        )
        assert reg.status_code in {200, 201}, reg.text
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
        applied = client.post(
            f"/api/v1/events/{event_id}/applications",
            headers=headers,
            json={"category_id": None},
        )
        assert applied.status_code == 201, applied.text
        pid = applied.json()["id"]
        accepted = client.patch(
            f"/api/v1/events/{event_id}/applications/{pid}",
            headers=org,
            json={"status": "accepted"},
        )
        assert accepted.status_code == 200, accepted.text
        athletes.append((pid, name))

    heat_ids = []
    for number, (pid, _name) in enumerate(athletes, start=1):
        heat = client.post(
            f"/api/v1/events/{event_id}/heats",
            headers=org,
            json={"code": f"H{number}", "title": f"Heat {number}", "heat_number": number},
        )
        assert heat.status_code == 201, heat.text
        heat_id = heat.json()["id"]
        added = client.post(
            f"/api/v1/events/{event_id}/heats/{heat_id}/start-list",
            headers=org,
            json={"participant_id": pid, "start_order": 1, "bib_number": str(10 + number)},
        )
        assert added.status_code == 201, added.text
        heat_ids.append(heat_id)

    client.patch(
        f"/api/v1/events/{event_id}/status",
        headers=org,
        json={"status": "live"},
    )
    judge = auth_header(client, "champ01-fio-j@example.com", "judge")
    assign_judge(client, org, event_id, judge, heat_ids[0])

    roster = client.get(f"/api/v1/events/{event_id}/participants", headers=judge)
    assert roster.status_code == 200, roster.text
    by_id = {item["id"]: item["full_name"] for item in roster.json()["items"]}
    assert by_id[athletes[0][0]] == athletes[0][1]
    assert by_id[athletes[1][0]] == f"Участник №{athletes[1][0]}"

    denied_start = client.get(
        f"/api/v1/events/{event_id}/heats/{heat_ids[1]}/start-list",
        headers=judge,
    )
    assert denied_start.status_code == 403


def test_client_cannot_override_engine(client):
    org, event_id, pid, heat_id, _other, _entry = _event_with_heat(client, "champ01-engine")
    judge = auth_header(client, "champ01-engine-j@example.com", "judge")
    assign_judge(client, org, event_id, judge, heat_id)
    denied = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={
            "participant_id": pid,
            "heat_id": heat_id,
            "attempt_no": 1,
            "criteria": CRITERIA,
            "engine": "IWWF_BOAT_EIC",
        },
    )
    assert denied.status_code == 400
    assert denied.json()["error"]["code"] == "engine_mismatch"
    ok = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={
            "participant_id": pid,
            "heat_id": heat_id,
            "attempt_no": 1,
            "criteria": CRITERIA,
            "engine": "WSWS_DRIVE",
        },
    )
    assert ok.status_code == 201, ok.text
    assert ok.json()["engine"] == "WSWS_DRIVE"


def test_aggregate_requires_heat_id_and_keeps_h1_h2_separate(client):
    org, event_id, pid, heat_id, _other, _entry = _event_with_heat(client, "champ01-agg-heats")
    heat2 = client.post(
        f"/api/v1/events/{event_id}/heats",
        headers=org,
        json={"code": "H2", "title": "Heat 2", "heat_number": 2},
    )
    assert heat2.status_code == 201, heat2.text
    heat2_id = heat2.json()["id"]
    added = client.post(
        f"/api/v1/events/{event_id}/heats/{heat2_id}/start-list",
        headers=org,
        json={"participant_id": pid, "start_order": 1, "bib_number": "21"},
    )
    assert added.status_code == 201, added.text
    judge = auth_header(client, "champ01-agg-heats-j@example.com", "judge")
    assign_judge(client, org, event_id, judge, heat_id)
    assign_judge(client, org, event_id, judge, heat2_id)
    h1 = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={"participant_id": pid, "heat_id": heat_id, "attempt_no": 1, "criteria": CRITERIA},
    )
    h2_criteria = {**CRITERIA, "execution": 40, "difficulty": 40}
    h2 = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={"participant_id": pid, "heat_id": heat2_id, "attempt_no": 1, "criteria": h2_criteria},
    )
    assert h1.status_code == 201, h1.text
    assert h2.status_code == 201, h2.text
    assert h1.json()["total"] != h2.json()["total"]

    missing = client.post(
        f"/api/v1/events/{event_id}/judge-scores/aggregate",
        headers=org,
        json={"participant_id": pid, "attempt_no": 1, "write_result_draft": False},
    )
    assert missing.status_code == 400, missing.text
    assert missing.json()["error"]["code"] == "heat_required"

    agg_h1 = client.post(
        f"/api/v1/events/{event_id}/judge-scores/aggregate",
        headers=org,
        json={
            "participant_id": pid,
            "heat_id": heat_id,
            "attempt_no": 1,
            "write_result_draft": False,
        },
    )
    agg_h2 = client.post(
        f"/api/v1/events/{event_id}/judge-scores/aggregate",
        headers=org,
        json={
            "participant_id": pid,
            "heat_id": heat2_id,
            "attempt_no": 1,
            "write_result_draft": False,
        },
    )
    assert agg_h1.status_code == 200, agg_h1.text
    assert agg_h2.status_code == 200, agg_h2.text
    assert agg_h1.json()["panel_score"] == h1.json()["total"]
    assert agg_h2.json()["panel_score"] == h2.json()["total"]
    assert agg_h1.json()["judge_count"] == 1
    assert agg_h2.json()["judge_count"] == 1


@contextmanager
def _file_db_client(tmp_path) -> Generator[TestClient, None, None]:
    get_settings.cache_clear()
    db_path = tmp_path / "champ01-race.db"
    engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    session_local = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    Base.metadata.create_all(bind=engine)
    import app.db as db_module

    app = create_app()

    def _override_get_db() -> Generator[Session, None, None]:
        session = session_local()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        db_module._engine = engine
        db_module._SessionLocal = session_local
        get_settings().data_dir.mkdir(parents=True, exist_ok=True)
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    get_settings.cache_clear()


def test_stale_second_update_keeps_winner_sheet(client):
    org, event_id, pid, heat_id, _other, _entry = _event_with_heat(client, "champ01-stale")
    judge = auth_header(client, "champ01-stale-j@example.com", "judge")
    assign_judge(client, org, event_id, judge, heat_id)
    created = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={"participant_id": pid, "heat_id": heat_id, "attempt_no": 1, "criteria": CRITERIA},
    )
    assert created.status_code == 201, created.text
    winner = client.post(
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
    loser = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={
            "participant_id": pid,
            "heat_id": heat_id,
            "attempt_no": 1,
            "criteria": {**CRITERIA, "risk": 72},
            "expected_version": 1,
        },
    )
    assert winner.status_code == 201, winner.text
    assert loser.status_code == 409, loser.text
    assert loser.json()["error"]["code"] == "version_conflict"
    listed = client.get(f"/api/v1/events/{event_id}/judge-scores", headers=judge)
    sheet = listed.json()["items"][0]
    assert listed.json()["total"] == 1
    assert sheet["version"] == 2
    assert sheet["criteria"]["risk"] == 71
    assert sheet["total"] == winner.json()["total"]


def test_concurrent_update_same_sheet_one_winner(tmp_path):
    with _file_db_client(tmp_path) as client:
        org, event_id, pid, heat_id, _other, _entry = _event_with_heat(client, "champ01-race")
        judge = auth_header(client, "champ01-race-j@example.com", "judge")
        assign_judge(client, org, event_id, judge, heat_id)
        created = client.post(
            f"/api/v1/events/{event_id}/judge-scores",
            headers=judge,
            json={"participant_id": pid, "heat_id": heat_id, "attempt_no": 1, "criteria": CRITERIA},
        )
        assert created.status_code == 201, created.text

        payloads = [
            {
                "participant_id": pid,
                "heat_id": heat_id,
                "attempt_no": 1,
                "criteria": {**CRITERIA, "risk": 71},
                "expected_version": 1,
            },
            {
                "participant_id": pid,
                "heat_id": heat_id,
                "attempt_no": 1,
                "criteria": {**CRITERIA, "risk": 72},
                "expected_version": 1,
            },
        ]

        def _update(body: dict):
            return client.post(
                f"/api/v1/events/{event_id}/judge-scores",
                headers=judge,
                json=body,
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(_update, payloads))

        codes = sorted(item.status_code for item in results)
        assert codes == [201, 409], [item.text for item in results]
        winner = next(item for item in results if item.status_code == 201)
        loser = next(item for item in results if item.status_code == 409)
        assert loser.json()["error"]["code"] == "version_conflict"
        listed = client.get(f"/api/v1/events/{event_id}/judge-scores", headers=judge)
        assert listed.json()["total"] == 1
        sheet = listed.json()["items"][0]
        assert sheet["version"] == 2
        assert sheet["criteria"]["risk"] == winner.json()["criteria"]["risk"]
        assert sheet["total"] == winner.json()["total"]
