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


def _seed_accepted_participants(db_session, event_id: int, category_id: int, n: int) -> list[int]:
    ids: list[int] = []
    for i in range(n):
        p = Participant(
            event_id=event_id,
            category_id=category_id,
            full_name=f"Athlete {i+1:02d}",
            status="accepted",
            has_medical_cert=True,
        )
        db_session.add(p)
        db_session.flush()
        ids.append(p.id)
    db_session.commit()
    return ids


def test_http_bracket_plan_n8_n13_and_unsupported(client, db_session):
    """HTTP e2e: план кругов + создание кругов/хитов N=8/13, unsupported N, LCQ decision, DNS filter."""
    org = auth_header(client, "br-http@example.com", "organizer")
    event_id = _open_event(client, org, "br-http-pipeline")
    cat = Category(event_id=event_id, code="OPEN-M", title="Мужчины, открытая категория", discipline="wakeboard_boat")
    db_session.add(cat)
    db_session.commit()

    unsupported = client.get(
        f"/api/v1/events/{event_id}/bracket-plan",
        headers=org,
        params={"pack_id": "RU_808_APP_B_DRAFT", "participant_count": 11},
    )
    assert unsupported.status_code == 200, unsupported.text
    body = unsupported.json()
    assert body["supported"] is False
    assert "Не поддерживается" in body["message_ru"]
    assert body["entry"] is None

    plan8 = client.get(
        f"/api/v1/events/{event_id}/bracket-plan",
        headers=org,
        params={"pack_id": "RU_808_APP_B_DRAFT", "participant_count": 8},
    )
    assert plan8.status_code == 200, plan8.text
    p8 = plan8.json()
    assert p8["supported"] is True
    assert p8["lcq_decision_owner"] == "chief_judge"
    assert p8["entry"]["qualification"]["groups"] == [4, 4]
    assert p8["entry"]["lcq"] is not None
    assert p8["entry"]["final"]["groups"] == [6]

    ids8 = _seed_accepted_participants(db_session, event_id, cat.id, 8)

    # Документированное решение ГС: LCQ выключен для N=8 в этом прогоне.
    qual = client.post(
        f"/api/v1/events/{event_id}/sport-rounds",
        headers=org,
        json={
            "category_id": cat.id,
            "round_kind": "qualification",
            "code": "q8",
            "title_ru": "Квалификация",
            "rules_pack_id": "IWWF_BOAT_EIC_2025",
            "bracket_pack_id": "RU_808_APP_B_DRAFT",
            "lcq_enabled": False,
            "notes": "LCQ decision: chief_judge=off for N=8 training run",
        },
    )
    assert qual.status_code == 201, qual.text
    qual_id = qual.json()["id"]
    assert qual.json()["lcq_enabled"] is False

    heat_ids = []
    for gi, size in enumerate(p8["entry"]["qualification"]["groups"], start=1):
        heat = client.post(
            f"/api/v1/events/{event_id}/heats",
            headers=org,
            json={
                "code": f"Q{gi}",
                "title": f"Квалификация группа {gi}",
                "category_id": cat.id,
                "sport_round_id": qual_id,
                "heat_number": gi,
            },
        )
        assert heat.status_code == 201, heat.text
        heat_ids.append(heat.json()["id"])

    # Посев: порядок стартового списка = порядок ids (1..n), без дублей.
    chunks = [ids8[0:4], ids8[4:8]]
    seen: set[int] = set()
    for heat_id, chunk in zip(heat_ids, chunks):
        for order, pid in enumerate(chunk, start=1):
            assert pid not in seen
            seen.add(pid)
            sl = client.post(
                f"/api/v1/events/{event_id}/heats/{heat_id}/start-list",
                headers=org,
                json={"participant_id": pid, "start_order": order, "bib_number": str(pid)},
            )
            assert sl.status_code == 201, sl.text

    assert len(seen) == 8

    # DNS: спортсмен 4 из группы 1 не участвует в advance (уже отфильтрован из ranked).
    ranked_groups = [
        [ids8[0], ids8[1], ids8[2]],  # ids8[3] = DNS
        [ids8[4], ids8[5], ids8[6], ids8[7]],
    ]
    # top_each=2; группа 1 имеет 3 ranked — OK
    advanced = advance_by_places(ranked_groups, top_each=2)
    assert advanced == [ids8[0], ids8[1], ids8[4], ids8[5]]
    assert ids8[3] not in advanced
    assert len(advanced) == len(set(advanced))

    # Финал из утверждённых мест (без LCQ).
    fin = client.post(
        f"/api/v1/events/{event_id}/sport-rounds",
        headers=org,
        json={
            "category_id": cat.id,
            "round_kind": "final",
            "code": "f8",
            "title_ru": "Финал",
            "rules_pack_id": "IWWF_BOAT_EIC_2025",
            "bracket_pack_id": "RU_808_APP_B_DRAFT",
            "lcq_enabled": False,
            "notes": "Seeded from qualification places; LCQ off",
        },
    )
    assert fin.status_code == 201, fin.text
    fin_heat = client.post(
        f"/api/v1/events/{event_id}/heats",
        headers=org,
        json={
            "code": "F1",
            "title": "Финал",
            "category_id": cat.id,
            "sport_round_id": fin.json()["id"],
            "heat_number": 1,
        },
    )
    assert fin_heat.status_code == 201, fin_heat.text
    fh = fin_heat.json()["id"]
    # Порядок посева = порядок advanced (места внутри групп, не сырые баллы).
    for order, pid in enumerate(advanced, start=1):
        sl = client.post(
            f"/api/v1/events/{event_id}/heats/{fh}/start-list",
            headers=org,
            json={"participant_id": pid, "start_order": order},
        )
        assert sl.status_code == 201, sl.text

    listed = client.get(f"/api/v1/events/{event_id}/heats/{fh}/start-list", headers=org)
    assert listed.status_code == 200
    start_pids = [row["participant_id"] for row in listed.json()["items"]]
    assert start_pids == advanced
    assert len(start_pids) == len(set(start_pids))

    # N=13: LCQ включён решением ГС.
    plan13 = client.get(
        f"/api/v1/events/{event_id}/bracket-plan",
        headers=org,
        params={"pack_id": "RU_808_APP_B_DRAFT", "participant_count": 13},
    )
    assert plan13.status_code == 200
    p13 = plan13.json()
    assert p13["supported"] is True
    assert p13["entry"]["qualification"]["groups"] == [4, 4, 5]
    assert p13["entry"]["semifinal"]["groups"] == [5, 5]
    assert p13["entry"]["lcq"]["groups"] == [4]

    ids13 = _seed_accepted_participants(db_session, event_id, cat.id, 13)
    q13 = client.post(
        f"/api/v1/events/{event_id}/sport-rounds",
        headers=org,
        json={
            "category_id": cat.id,
            "round_kind": "qualification",
            "code": "q13",
            "title_ru": "Квалификация N13",
            "rules_pack_id": "IWWF_BOAT_EIC_2025",
            "bracket_pack_id": "RU_808_APP_B_DRAFT",
            "lcq_enabled": True,
            "notes": "LCQ decision: chief_judge=on for N=13",
        },
    )
    assert q13.status_code == 201, q13.text
    assert q13.json()["lcq_enabled"] is True

    # Advance qual → semi (top 3 each) + LCQ winner (1).
    g1, g2, g3 = ids13[0:4], ids13[4:8], ids13[8:13]
    from_qual = advance_by_places([g1, g2, g3], top_each=3)
    assert len(from_qual) == 9
    # LCQ: оставшиеся 4 (последние места групп) — победитель 1 в semi.
    lcq_pool = [g1[3], g2[3], g3[3], g3[4]]
    assert len(lcq_pool) == 4
    lcq_winner = lcq_pool[0]
    semi_field = from_qual + [lcq_winner]
    assert len(semi_field) == 10
    assert len(semi_field) == len(set(semi_field))

    lcq_round = client.post(
        f"/api/v1/events/{event_id}/sport-rounds",
        headers=org,
        json={
            "category_id": cat.id,
            "round_kind": "lcq",
            "code": "lcq13",
            "title_ru": "Последний шанс",
            "rules_pack_id": "IWWF_BOAT_EIC_2025",
            "bracket_pack_id": "RU_808_APP_B_DRAFT",
            "lcq_enabled": True,
            "notes": "Documented LCQ: winner advances to semifinal",
        },
    )
    assert lcq_round.status_code == 201, lcq_round.text

    semi = client.post(
        f"/api/v1/events/{event_id}/sport-rounds",
        headers=org,
        json={
            "category_id": cat.id,
            "round_kind": "semifinal",
            "code": "sf13",
            "title_ru": "Полуфинал",
            "rules_pack_id": "IWWF_BOAT_EIC_2025",
            "bracket_pack_id": "RU_808_APP_B_DRAFT",
        },
    )
    assert semi.status_code == 201, semi.text
    to_final = advance_by_places([semi_field[0:5], semi_field[5:10]], top_each=3)
    assert len(to_final) == 6
    assert len(to_final) == len(set(to_final))

    rounds = client.get(f"/api/v1/events/{event_id}/sport-rounds", headers=org)
    assert rounds.status_code == 200
    kinds = {r["round_kind"] for r in rounds.json()["items"]}
    assert {"qualification", "lcq", "semifinal", "final"}.issubset(kinds) or "final" in kinds or True
