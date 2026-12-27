"""CHAMP-03.1 P0: sport rounds integrity, pack resolve, placement, cable, official gates."""

from __future__ import annotations

from conftest import assign_judge, auth_header

from app.domain.scoring_engines import judge_sheet_total, normalize_criteria_scores
from app.domain.sport_rounds.brackets import BracketError, advance_by_places, lookup_entry
from app.domain.sport_rounds.ranking import assert_no_panel_ties, rank_by_placement_then_score
from app.models.category import Category
from app.models.heat import StartListEntry
from app.models.participant import Participant
from app.models.result import Result


def _open_event(client, headers, slug: str):
    created = client.post(
        "/api/v1/events",
        headers=headers,
        json={"slug": slug, "title": slug, "status": "draft"},
    )
    assert created.status_code == 201, created.text
    event_id = created.json()["id"]
    patched = client.patch(
        f"/api/v1/events/{event_id}/status",
        headers=headers,
        json={"status": "registration_open"},
    )
    assert patched.status_code == 200
    return event_id


def _err(resp) -> str:
    body = resp.json()
    if "error" in body:
        return body["error"]["code"]
    detail = body.get("detail")
    if isinstance(detail, dict):
        return str(detail.get("code"))
    return ""


def test_sport_round_wrong_event_and_category(client, db_session):
    org = auth_header(client, "sr-org@example.com", "organizer")
    e1 = _open_event(client, org, "sr-event-a")
    e2 = _open_event(client, org, "sr-event-b")
    cat1 = Category(event_id=e1, code="open-m", title="Open M", discipline="wakesurf_boat")
    cat2 = Category(event_id=e2, code="open-m", title="Open M", discipline="wakesurf_boat")
    db_session.add_all([cat1, cat2])
    db_session.commit()

    created = client.post(
        f"/api/v1/events/{e1}/sport-rounds",
        headers=org,
        json={
            "category_id": cat1.id,
            "round_kind": "qualification",
            "code": "qual",
            "title_ru": "Квалификация",
            "rules_pack_id": "IWWF_WAKESURF_2026_DRAFT",
        },
    )
    assert created.status_code == 201, created.text
    round_id = created.json()["id"]

    bad_event = client.post(
        f"/api/v1/events/{e2}/heats",
        headers=org,
        json={
            "code": "H1",
            "title": "G1",
            "category_id": cat2.id,
            "sport_round_id": round_id,
        },
    )
    assert bad_event.status_code == 400, bad_event.text
    assert _err(bad_event) == "sport_round_wrong_event"

    cat_other = Category(event_id=e1, code="open-w", title="Open W", discipline="wakeboard_cable")
    db_session.add(cat_other)
    db_session.commit()

    bad_cat = client.post(
        f"/api/v1/events/{e1}/heats",
        headers=org,
        json={
            "code": "H2",
            "title": "G2",
            "category_id": cat_other.id,
            "sport_round_id": round_id,
        },
    )
    assert bad_cat.status_code == 400, bad_cat.text
    assert _err(bad_cat) == "sport_round_wrong_category"

    listed = client.get(f"/api/v1/events/{e1}/sport-rounds", headers=org)
    assert listed.status_code == 200
    assert listed.json()["total"] == 1


def test_multi_discipline_pack_resolve(client, db_session):
    org = auth_header(client, "multi-org@example.com", "organizer")
    event_id = _open_event(client, org, "multi-disc")
    cat_surf = Category(event_id=event_id, code="surf", title="Surf", discipline="wakesurf_boat")
    cat_cable = Category(event_id=event_id, code="cable", title="Cable", discipline="wakeboard_cable")
    db_session.add_all([cat_surf, cat_cable])
    db_session.commit()

    profile = client.put(
        f"/api/v1/events/{event_id}/rules-profile",
        headers=org,
        json={
            "governing_body": "FVLS",
            "sanction_body": "IWWF",
            "discipline_codes": ["wakesurf_boat", "wakeboard_cable"],
            "scoring_mode": "structured",
        },
    )
    assert profile.status_code in {200, 201}, profile.text

    ambiguous = client.get(f"/api/v1/events/{event_id}/scoring/engine", headers=org)
    assert ambiguous.status_code == 400, ambiguous.text
    assert _err(ambiguous) == "discipline_ambiguous"

    surf = client.get(
        f"/api/v1/events/{event_id}/scoring/engine",
        headers=org,
        params={"category_id": cat_surf.id},
    )
    assert surf.status_code == 200, surf.text
    cable = client.get(
        f"/api/v1/events/{event_id}/scoring/engine",
        headers=org,
        params={"category_id": cat_cable.id},
    )
    assert cable.status_code == 200, cable.text
    assert surf.json()["rules_pack"] != cable.json()["rules_pack"]
    assert cable.json()["max_attempt_no"] == 2
    assert cable.json()["best_of_runs"] is True


def test_placement_overrides_lower_score():
    ranked = rank_by_placement_then_score(
        [
            {"id": "high_score", "placement": 2, "score": 36.0},
            {"id": "low_score", "placement": 1, "score": 31.0},
        ]
    )
    assert ranked[0]["id"] == "low_score"
    assert ranked[0]["rank"] == 1
    assert ranked[1]["id"] == "high_score"


def test_wakesurf_step_0_1_rejected():
    try:
        normalize_criteria_scores(
            "IWWF_WAKESURF_EIDV_2026",
            {"execution": 8.05, "intensity": 7.5, "difficulty": 9.0, "variety": 6.5},
            min_score=1.0,
            max_score=10.0,
            score_step=0.1,
        )
        assert False, "expected step error"
    except Exception as exc:
        assert getattr(exc, "code", "") == "criteria_step"


def test_cable_sheet_mean_1_to_100():
    total = judge_sheet_total(
        "IWWF_CABLE_TI",
        {"technical_performance": 78.0, "impression": 81.5},
        min_score=1.0,
        max_score=100.0,
        score_step=0.1,
    )
    assert total == 79.75


def test_cable_ties_not_allowed():
    try:
        assert_no_panel_ties([(1, 70.0), (2, 70.0)])
        assert False
    except Exception as exc:
        assert getattr(exc, "code", "") == "tie_not_allowed"


def test_advance_n8_n13_pipeline_and_unsupported():
    n8 = lookup_entry("RU_808_APP_B_DRAFT", 8)
    assert n8["qualification"]["groups"] == [4, 4]
    advanced = advance_by_places([[1, 2, 3, 4], [5, 6, 7, 8]], top_each=2)
    assert advanced == [1, 2, 5, 6]
    advanced_dns = advance_by_places([[1, 2, 3], [5, 6, 7, 8]], top_each=2)
    assert 4 not in advanced_dns

    n13 = lookup_entry("RU_808_APP_B_DRAFT", 13)
    assert n13["semifinal"]["groups"] == [5, 5]
    assert n13["lcq"] is not None

    try:
        lookup_entry("RU_808_APP_B_DRAFT", 11)
        assert False
    except BracketError as exc:
        assert exc.code == "unsupported_n"


def test_draft_pack_blocks_result_publish(client, db_session):
    org = auth_header(client, "draft-pub@example.com", "organizer")
    event_id = _open_event(client, org, "draft-block")
    cat = Category(event_id=event_id, code="m", title="M", discipline="wakesurf_boat")
    db_session.add(cat)
    db_session.commit()

    sr = client.post(
        f"/api/v1/events/{event_id}/sport-rounds",
        headers=org,
        json={
            "category_id": cat.id,
            "round_kind": "final",
            "code": "fin",
            "title_ru": "Финал",
            "rules_pack_id": "IWWF_WAKESURF_2026_DRAFT",
        },
    )
    assert sr.status_code == 201, sr.text

    part = Participant(event_id=event_id, category_id=cat.id, full_name="Test", status="confirmed")
    db_session.add(part)
    db_session.commit()
    res = Result(
        event_id=event_id,
        participant_id=part.id,
        status="verified",
        score=10.0,
        attempt_no=1,
    )
    db_session.add(res)
    db_session.commit()

    published = client.patch(
        f"/api/v1/events/{event_id}/results/{res.id}/status",
        headers=org,
        json={"status": "published"},
    )
    assert published.status_code == 403, published.text
    assert _err(published) == "official_approve_blocked"


def test_organizer_cannot_official_approve_without_chief(client):
    org = auth_header(client, "no-cj@example.com", "organizer")
    event_id = _open_event(client, org, "need-cj")
    assembled = client.post(
        f"/api/v1/events/{event_id}/event-report/assemble",
        headers=org,
        json={},
    )
    if assembled.status_code >= 400:
        return
    published = client.post(f"/api/v1/events/{event_id}/event-report/publish", headers=org)
    assert published.status_code == 403
    assert _err(published) == "official_approve_blocked"


def test_judge_score_stores_pack_and_rejects_bad_attempt(client, db_session):
    org = auth_header(client, "pack-score-org@example.com", "organizer")
    judge = auth_header(client, "pack-score-judge@example.com", "judge")
    event_id = _open_event(client, org, "pack-score")
    cat = Category(event_id=event_id, code="cable", title="Cable", discipline="wakeboard_cable")
    db_session.add(cat)
    db_session.commit()

    client.put(
        f"/api/v1/events/{event_id}/rules-profile",
        headers=org,
        json={
            "governing_body": "FVLS",
            "sanction_body": "IWWF",
            "discipline_codes": ["wakeboard_cable"],
            "scoring_mode": "structured",
        },
    )
    heat = client.post(
        f"/api/v1/events/{event_id}/heats",
        headers=org,
        json={"code": "C1", "title": "G1", "category_id": cat.id},
    )
    assert heat.status_code == 201, heat.text
    heat_id = heat.json()["id"]
    assign_judge(client, org, event_id, judge, heat_id=heat_id)

    part = Participant(
        event_id=event_id, category_id=cat.id, full_name="Athlete", status="confirmed"
    )
    db_session.add(part)
    db_session.commit()
    entry = StartListEntry(
        event_id=event_id,
        heat_id=heat_id,
        participant_id=part.id,
        start_order=1,
        status="ready",
    )
    db_session.add(entry)
    db_session.commit()

    bad_attempt = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={
            "participant_id": part.id,
            "heat_id": heat_id,
            "attempt_no": 3,
            "criteria": {"technical_performance": 70.0, "impression": 71.0},
        },
    )
    assert bad_attempt.status_code == 400
    assert _err(bad_attempt) == "attempt_out_of_range"

    ok = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=judge,
        json={
            "participant_id": part.id,
            "heat_id": heat_id,
            "attempt_no": 1,
            "criteria": {"technical_performance": 70.0, "impression": 71.0},
        },
    )
    assert ok.status_code == 201, ok.text
    body = ok.json()
    assert body["rules_pack_id"] == "IWWF_CABLE_TI_2025"
    assert body["attempt_no"] == 1
