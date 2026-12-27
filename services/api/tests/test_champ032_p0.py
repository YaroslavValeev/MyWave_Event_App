"""CHAMP-03.2 P0: server checklist auto, placement aggregate, advance API, official gates."""

from __future__ import annotations

from datetime import datetime, timezone

from conftest import assign_judge, auth_header

from app.models.category import Category
from app.models.event import Event
from app.models.heat import Heat, StartListEntry
from app.models.official import Official
from app.models.organizer_checklist import EventOrganizerChecklist, EventOrganizerChecklistItem
from app.models.participant import Participant
from app.models.result import Result
from app.models.training_slot import TrainingSlot
from app.models.user import User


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


def test_schedule_hint_from_event_fields_only(client, db_session):
    org = auth_header(client, "sched-org@example.com", "organizer")
    event_id = _open_event(client, org, "sched-empty")
    empty = client.get(f"/api/v1/events/{event_id}/schedule-hint", headers=org)
    assert empty.status_code == 200
    assert empty.json()["summary"] == "Даты не заданы"
    assert "Казань" not in empty.json()["summary"]

    ev = db_session.get(Event, event_id)
    ev.starts_at = datetime(2026, 9, 1, tzinfo=timezone.utc)
    ev.ends_at = datetime(2026, 9, 3, tzinfo=timezone.utc)
    ev.city = "Тестград"
    ev.venue = "База"
    db_session.commit()
    filled = client.get(f"/api/v1/events/{event_id}/schedule-hint", headers=org)
    assert "2026-09-01" in filled.json()["summary"]
    assert "Тестград" in " ".join(filled.json()["notes"])


def test_organizer_checklist_server_auto_confirm_and_revoke(client, db_session):
    org = auth_header(client, "ocl-org@example.com", "organizer")
    event_id = _open_event(client, org, "ocl-auto")
    db_session.add(
        EventOrganizerChecklist(
            event_id=event_id,
            template_id="organizer-checklist",
            template_version="2026.12.1",
        )
    )
    db_session.add(
        EventOrganizerChecklistItem(
            event_id=event_id,
            item_id="app-10-1",
            title="10.1",
            section_title="app",
            status="not_started",
            sort_order=1,
        )
    )
    db_session.commit()

    first = client.get(f"/api/v1/events/{event_id}/organizer-checklist", headers=org)
    assert first.status_code == 200
    item = next(i for i in first.json()["items"] if i["item_id"] == "app-10-1")
    assert item["status"] != "confirmed"

    ev = db_session.get(Event, event_id)
    ev.starts_at = datetime(2026, 8, 1, tzinfo=timezone.utc)
    ev.city = "Тест"
    db_session.add(Category(event_id=event_id, code="o", title="Open", discipline="wakeboard_boat"))
    db_session.commit()

    second = client.get(f"/api/v1/events/{event_id}/organizer-checklist", headers=org)
    item2 = next(i for i in second.json()["items"] if i["item_id"] == "app-10-1")
    assert item2["status"] == "confirmed"
    assert "event_id=" in item2["evidence"]
    assert f"record={item2['id']}" not in item2["evidence"]

    ev.starts_at = None
    db_session.commit()
    third = client.get(f"/api/v1/events/{event_id}/organizer-checklist", headers=org)
    item3 = next(i for i in third.json()["items"] if i["item_id"] == "app-10-1")
    assert item3["status"] == "not_started"


def test_idempotency_conflict_on_placement_change(client, db_session):
    org, event_id, pid, heat_id = _wakesurf_heat(client, db_session)
    judges = [_judge(client, org, event_id, heat_id, n) for n in range(3)]
    criteria = {
        "execution": 8.0,
        "intensity": 7.0,
        "difficulty": 8.0,
        "variety": 7.0,
    }
    headers = {**judges[0], "Idempotency-Key": "pl-idem-1"}
    first = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=headers,
        json={
            "participant_id": pid,
            "heat_id": heat_id,
            "attempt_no": 1,
            "criteria": criteria,
            "judge_placement": 1,
        },
    )
    assert first.status_code == 201
    conflict = client.post(
        f"/api/v1/events/{event_id}/judge-scores",
        headers=headers,
        json={
            "participant_id": pid,
            "heat_id": heat_id,
            "attempt_no": 1,
            "criteria": criteria,
            "judge_placement": 2,
        },
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"


def test_placement_better_rank_lower_score_via_aggregate_api(client, db_session):
    from sqlalchemy import select

    org, event_id, _, heat_id = _wakesurf_heat(client, db_session, count=2)
    participants = list(db_session.scalars(select(Participant).where(Participant.event_id == event_id)).all())
    assert len(participants) >= 2
    pid_a, pid_b = participants[0].id, participants[1].id

    criteria_hi = {"execution": 9.0, "intensity": 9.0, "difficulty": 9.0, "variety": 9.0}
    criteria_lo = {"execution": 7.0, "intensity": 7.0, "difficulty": 7.0, "variety": 7.0}
    judges = [_judge(client, org, event_id, heat_id, n) for n in range(3)]
    placements = {pid_a: [2, 2, 2], pid_b: [1, 1, 1]}
    scores = {pid_a: criteria_hi, pid_b: criteria_lo}
    for j, hdr in enumerate(judges):
        for pid in (pid_a, pid_b):
            post = client.post(
                f"/api/v1/events/{event_id}/judge-scores",
                headers=hdr,
                json={
                    "participant_id": pid,
                    "heat_id": heat_id,
                    "attempt_no": 1,
                    "criteria": scores[pid],
                    "judge_placement": placements[pid][j],
                },
            )
            assert post.status_code == 201, post.text

    agg_lo = client.post(
        f"/api/v1/events/{event_id}/judge-scores/aggregate",
        headers=org,
        json={"participant_id": pid_b, "heat_id": heat_id, "attempt_no": 1},
    )
    agg_hi = client.post(
        f"/api/v1/events/{event_id}/judge-scores/aggregate",
        headers=org,
        json={"participant_id": pid_a, "heat_id": heat_id, "attempt_no": 1},
    )
    assert agg_lo.status_code == 200, agg_lo.text
    assert agg_hi.status_code == 200, agg_hi.text
    assert agg_lo.json()["place"] == 1
    assert agg_hi.json()["place"] == 2
    assert agg_lo.json()["panel_score"] < agg_hi.json()["panel_score"]


def test_cable_best_of_stores_attempt_no_not_index(client, db_session):
    from sqlalchemy import select

    org, event_id, pid, heat_id = _cable_heat(client, db_session)
    crit = {"technical_performance": 70.0, "impression": 71.0}
    crit2 = {"technical_performance": 90.0, "impression": 91.0}
    judges = [_judge(client, org, event_id, heat_id, n) for n in range(3)]
    for hdr in judges:
        for att, c in ((1, crit), (2, crit2)):
            posted = client.post(
                f"/api/v1/events/{event_id}/judge-scores",
                headers=hdr,
                json={"participant_id": pid, "heat_id": heat_id, "attempt_no": att, "criteria": c},
            )
            assert posted.status_code == 201, posted.text
    agg = client.post(
        f"/api/v1/events/{event_id}/judge-scores/aggregate",
        headers=org,
        json={"participant_id": pid, "heat_id": heat_id},
    )
    assert agg.status_code == 200, agg.text
    assert agg.json()["detail"]["best_of_runs"]["best_attempt_no"] == 2
    res = db_session.scalar(
        select(Result).where(Result.event_id == event_id, Result.participant_id == pid)
    )
    assert res is not None
    assert res.attempt_no == 2


def _seed_verified_places(db_session, *, event_id, category_id, heat_id, ordered_pids):
    for place, pid in enumerate(ordered_pids, start=1):
        db_session.add(
            Result(
                event_id=event_id,
                participant_id=pid,
                heat_id=heat_id,
                category_id=category_id,
                status="verified",
                place=place,
                score=float(100 - place),
                attempt_no=1,
            )
        )


def test_form_next_round_n8_e2e_from_scores(client, db_session):
    """N=8 без LCQ: квалификация → финал (4 прямых)."""
    org = auth_header(client, "n8e2e@example.com", "organizer")
    event_id = _open_event(client, org, "n8-e2e")
    cat = Category(event_id=event_id, code="m", title="M", discipline="wakeboard_boat")
    db_session.add(cat)
    db_session.commit()
    pids = []
    for i in range(8):
        p = Participant(event_id=event_id, category_id=cat.id, full_name=f"A{i}", status="accepted")
        db_session.add(p)
        db_session.flush()
        pids.append(p.id)
    db_session.commit()

    packs = {
        "rules_pack_id": "IWWF_BOAT_EIC_2025",
        "bracket_pack_id": "RU_808_APP_B_DRAFT",
    }
    qual = client.post(
        f"/api/v1/events/{event_id}/sport-rounds",
        headers=org,
        json={
            "category_id": cat.id,
            "round_kind": "qualification",
            "code": "q",
            "title_ru": "Квалификация",
            "lcq_enabled": False,
            **packs,
        },
    )
    qual_id = qual.json()["id"]
    heat_ids = []
    for gi, chunk in enumerate((pids[:4], pids[4:]), start=1):
        h = client.post(
            f"/api/v1/events/{event_id}/heats",
            headers=org,
            json={
                "code": f"Q{gi}",
                "title": f"G{gi}",
                "category_id": cat.id,
                "sport_round_id": qual_id,
                "heat_number": gi,
            },
        )
        heat_ids.append(h.json()["id"])
        for order, pid in enumerate(chunk, start=1):
            client.post(
                f"/api/v1/events/{event_id}/heats/{heat_ids[-1]}/start-list",
                headers=org,
                json={"participant_id": pid, "start_order": order},
            )
        _seed_verified_places(
            db_session, event_id=event_id, category_id=cat.id, heat_id=heat_ids[-1], ordered_pids=chunk
        )
    db_session.commit()

    formed = client.post(
        f"/api/v1/events/{event_id}/sport-rounds/form-next-from-places",
        headers=org,
        json={
            "source_sport_round_id": qual_id,
            "target_round_kind": "final",
            "code": "f",
            "title_ru": "Финал",
            "participant_count": 8,
            **packs,
        },
    )
    assert formed.status_code == 201, formed.text
    advanced = formed.json()["advanced_participant_ids"]
    assert advanced == [pids[0], pids[1], pids[4], pids[5]]


def test_form_next_round_n8_with_lcq_to_final(client, db_session):
    """N=8 с LCQ: 4 напрямую + 2 из LCQ = 6 в финале; без дублей, порядок посева."""
    org = auth_header(client, "n8lcq@example.com", "organizer")
    event_id = _open_event(client, org, "n8-lcq")
    cat_res = client.post(
        f"/api/v1/events/{event_id}/categories",
        headers=org,
        json={"code": "m8", "title": "M8", "discipline": "wakeboard_boat"},
    )
    assert cat_res.status_code == 201, cat_res.text
    cat_id = cat_res.json()["id"]
    pids = []
    for i in range(8):
        p = Participant(event_id=event_id, category_id=cat_id, full_name=f"B{i}", status="accepted")
        db_session.add(p)
        db_session.flush()
        pids.append(p.id)
    db_session.commit()

    packs = {
        "rules_pack_id": "IWWF_BOAT_EIC_2025",
        "bracket_pack_id": "RU_808_APP_B_DRAFT",
    }
    qual = client.post(
        f"/api/v1/events/{event_id}/sport-rounds",
        headers=org,
        json={
            "category_id": cat_id,
            "round_kind": "qualification",
            "code": "q8l",
            "title_ru": "Квалификация",
            "lcq_enabled": True,
            **packs,
        },
    )
    qual_id = qual.json()["id"]
    g1, g2 = pids[:4], pids[4:]
    for gi, chunk in enumerate((g1, g2), start=1):
        h = client.post(
            f"/api/v1/events/{event_id}/heats",
            headers=org,
            json={
                "code": f"Q8L{gi}",
                "title": f"G{gi}",
                "category_id": cat_id,
                "sport_round_id": qual_id,
                "heat_number": gi,
            },
        )
        heat_id = h.json()["id"]
        for order, pid in enumerate(chunk, start=1):
            client.post(
                f"/api/v1/events/{event_id}/heats/{heat_id}/start-list",
                headers=org,
                json={"participant_id": pid, "start_order": order},
            )
        _seed_verified_places(
            db_session, event_id=event_id, category_id=cat_id, heat_id=heat_id, ordered_pids=chunk
        )
    db_session.commit()

    lcq = client.post(
        f"/api/v1/events/{event_id}/sport-rounds/form-next-from-places",
        headers=org,
        json={
            "source_sport_round_id": qual_id,
            "target_round_kind": "lcq",
            "code": "lcq8",
            "title_ru": "Последний шанс",
            "participant_count": 8,
            **packs,
        },
    )
    assert lcq.status_code == 201, lcq.text
    lcq_field = lcq.json()["advanced_participant_ids"]
    assert lcq_field == [g1[2], g1[3], g2[2], g2[3]]
    assert len(lcq_field) == len(set(lcq_field))
    lcq_id = lcq.json()["target_sport_round_id"]
    lcq_heat = lcq.json()["heat_ids"][0]
    # LCQ places: winners = first two in ranked order
    _seed_verified_places(
        db_session, event_id=event_id, category_id=cat_id, heat_id=lcq_heat, ordered_pids=lcq_field
    )
    db_session.commit()

    final = client.post(
        f"/api/v1/events/{event_id}/sport-rounds/form-next-from-places",
        headers=org,
        json={
            "source_sport_round_id": lcq_id,
            "target_round_kind": "final",
            "code": "f8l",
            "title_ru": "Финал",
            "participant_count": 8,
            **packs,
        },
    )
    assert final.status_code == 201, final.text
    advanced = final.json()["advanced_participant_ids"]
    direct = [g1[0], g1[1], g2[0], g2[1]]
    lcq_winners = lcq_field[:2]
    assert advanced == direct + lcq_winners
    assert len(advanced) == 6
    assert len(advanced) == len(set(advanced))
    assert set(advanced).isdisjoint(set(lcq_field[2:]))


def test_form_next_round_n13_qual_lcq_semi_final(client, db_session):
    """N=13: 9 напрямую + 1 из LCQ = 10 в полуфинале; затем финал 6."""
    org = auth_header(client, "n13e2e@example.com", "organizer")
    event_id = _open_event(client, org, "n13-e2e")
    cat_res = client.post(
        f"/api/v1/events/{event_id}/categories",
        headers=org,
        json={"code": "m13", "title": "M13", "discipline": "wakeboard_boat"},
    )
    assert cat_res.status_code == 201, cat_res.text
    cat_id = cat_res.json()["id"]
    pids = []
    for i in range(13):
        p = Participant(event_id=event_id, category_id=cat_id, full_name=f"N{i}", status="accepted")
        db_session.add(p)
        db_session.flush()
        pids.append(p.id)
    db_session.commit()

    packs = {
        "rules_pack_id": "IWWF_BOAT_EIC_2025",
        "bracket_pack_id": "RU_808_APP_B_DRAFT",
    }
    qual = client.post(
        f"/api/v1/events/{event_id}/sport-rounds",
        headers=org,
        json={
            "category_id": cat_id,
            "round_kind": "qualification",
            "code": "q13",
            "title_ru": "Квалификация",
            "lcq_enabled": True,
            **packs,
        },
    )
    qual_id = qual.json()["id"]
    chunks = (pids[:4], pids[4:8], pids[8:])
    for gi, chunk in enumerate(chunks, start=1):
        h = client.post(
            f"/api/v1/events/{event_id}/heats",
            headers=org,
            json={
                "code": f"Q{gi}",
                "title": f"G{gi}",
                "category_id": cat_id,
                "sport_round_id": qual_id,
                "heat_number": gi,
            },
        )
        heat_id = h.json()["id"]
        for order, pid in enumerate(chunk, start=1):
            client.post(
                f"/api/v1/events/{event_id}/heats/{heat_id}/start-list",
                headers=org,
                json={"participant_id": pid, "start_order": order},
            )
        _seed_verified_places(
            db_session, event_id=event_id, category_id=cat_id, heat_id=heat_id, ordered_pids=chunk
        )
    db_session.commit()

    g1, g2, g3 = chunks
    direct = [g1[0], g1[1], g1[2], g2[0], g2[1], g2[2], g3[0], g3[1], g3[2]]
    expected_lcq = [g1[3], g2[3], g3[3], g3[4]]

    lcq = client.post(
        f"/api/v1/events/{event_id}/sport-rounds/form-next-from-places",
        headers=org,
        json={
            "source_sport_round_id": qual_id,
            "target_round_kind": "lcq",
            "code": "lcq13",
            "title_ru": "Последний шанс",
            "participant_count": 13,
            **packs,
        },
    )
    assert lcq.status_code == 201, lcq.text
    assert lcq.json()["advanced_participant_ids"] == expected_lcq
    assert len(set(lcq.json()["advanced_participant_ids"])) == 4
    lcq_id = lcq.json()["target_sport_round_id"]
    lcq_heat = lcq.json()["heat_ids"][0]
    # Winner of LCQ = first in ranked order
    _seed_verified_places(
        db_session,
        event_id=event_id,
        category_id=cat_id,
        heat_id=lcq_heat,
        ordered_pids=expected_lcq,
    )
    db_session.commit()
    lcq_winner = expected_lcq[0]

    semi = client.post(
        f"/api/v1/events/{event_id}/sport-rounds/form-next-from-places",
        headers=org,
        json={
            "source_sport_round_id": lcq_id,
            "target_round_kind": "semifinal",
            "code": "sf13",
            "title_ru": "Полуфинал",
            "participant_count": 13,
            **packs,
        },
    )
    assert semi.status_code == 201, semi.text
    advanced = semi.json()["advanced_participant_ids"]
    assert advanced == direct + [lcq_winner]
    assert len(advanced) == 10
    assert len(advanced) == len(set(advanced))
    assert lcq_winner not in direct
    # Seeding order into [5,5]
    semi_id = semi.json()["target_sport_round_id"]
    semi_heats = sorted(
        [
            h
            for h in client.get(f"/api/v1/events/{event_id}/heats", headers=org).json()["items"]
            if h.get("sport_round_id") == semi_id
        ],
        key=lambda h: h["heat_number"],
    )
    assert len(semi_heats) == 2
    sl1 = [
        e["participant_id"]
        for e in client.get(
            f"/api/v1/events/{event_id}/heats/{semi_heats[0]['id']}/start-list", headers=org
        ).json()["items"]
    ]
    sl2 = [
        e["participant_id"]
        for e in client.get(
            f"/api/v1/events/{event_id}/heats/{semi_heats[1]['id']}/start-list", headers=org
        ).json()["items"]
    ]
    assert sl1 == advanced[:5]
    assert sl2 == advanced[5:10]

    for heat in semi_heats:
        entries = client.get(
            f"/api/v1/events/{event_id}/heats/{heat['id']}/start-list",
            headers=org,
        ).json()["items"]
        ordered = [e["participant_id"] for e in sorted(entries, key=lambda x: x["start_order"])]
        _seed_verified_places(
            db_session, event_id=event_id, category_id=cat_id, heat_id=heat["id"], ordered_pids=ordered
        )
    db_session.commit()

    final = client.post(
        f"/api/v1/events/{event_id}/sport-rounds/form-next-from-places",
        headers=org,
        json={
            "source_sport_round_id": semi_id,
            "target_round_kind": "final",
            "code": "f13",
            "title_ru": "Финал",
            "participant_count": 13,
            **packs,
        },
    )
    assert final.status_code == 201, final.text
    assert len(final.json()["advanced_participant_ids"]) == 6
    assert len(final.json()["advanced_participant_ids"]) == len(
        set(final.json()["advanced_participant_ids"])
    )


def test_discipline_codes_appendix_c(client):
    from app.domain.rules_catalog import DISCIPLINES

    short = DISCIPLINES["wakeskim_boat_short"]
    long_ = DISCIPLINES["wakesurf_boat_long"]
    assert short["minsport_code"] == "0640131811Я"
    assert long_["minsport_code"] == "0640141811Я"
    assert short["default_bracket_pack"] == "RU_808_APP_C_DRAFT"
    assert "wakeboard_boat_short" not in DISCIPLINES


def _wakesurf_heat(client, db_session, count: int = 1):
    org = auth_header(client, "ws-org@example.com", "organizer")
    event_id = _open_event(client, org, "ws-plc")
    cat = Category(event_id=event_id, code="w", title="W", discipline="wakesurf_boat")
    db_session.add(cat)
    db_session.flush()
    client.put(
        f"/api/v1/events/{event_id}/rules-profile",
        headers=org,
        json={
            "governing_body": "FVLS",
            "sanction_body": "IWWF",
            "discipline_codes": ["wakesurf_boat"],
            "scoring_mode": "structured",
        },
    )
    sr = client.post(
        f"/api/v1/events/{event_id}/sport-rounds",
        headers=org,
        json={
            "category_id": cat.id,
            "round_kind": "qualification",
            "code": "q",
            "title_ru": "Q",
            "rules_pack_id": "IWWF_WAKESURF_2026_DRAFT",
        },
    )
    heat = client.post(
        f"/api/v1/events/{event_id}/heats",
        headers=org,
        json={
            "code": "H1",
            "title": "G1",
            "category_id": cat.id,
            "sport_round_id": sr.json()["id"],
        },
    )
    heat_id = heat.json()["id"]
    pid = None
    for i in range(count):
        p = Participant(event_id=event_id, category_id=cat.id, full_name=f"P{i}", status="accepted")
        db_session.add(p)
        db_session.flush()
        pid = p.id
        db_session.add(
            StartListEntry(
                event_id=event_id,
                heat_id=heat_id,
                participant_id=pid,
                start_order=i + 1,
                status="completed",
            )
        )
    db_session.commit()
    return org, event_id, pid, heat_id


def _cable_heat(client, db_session):
    org = auth_header(client, "cable-org@example.com", "organizer")
    event_id = _open_event(client, org, "cable-bo")
    cat = Category(event_id=event_id, code="c", title="C", discipline="wakeboard_cable")
    db_session.add(cat)
    db_session.flush()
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
    heat_id = heat.json()["id"]
    p = Participant(event_id=event_id, category_id=cat.id, full_name="Rider", status="accepted")
    db_session.add(p)
    db_session.flush()
    db_session.add(
        StartListEntry(
            event_id=event_id,
            heat_id=heat_id,
            participant_id=p.id,
            start_order=1,
            status="completed",
        )
    )
    db_session.commit()
    return org, event_id, p.id, heat_id


def _judge(client, org, event_id, heat_id, n: int):
    hdr = auth_header(client, f"j{n}-{event_id}@example.com", "judge")
    assign_judge(client, org, event_id, hdr, heat_id)
    return hdr