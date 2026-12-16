"""FVLS Contract phases B–F: pack, eligibility, guardian, outbound stub, cancel, dry-run."""

from __future__ import annotations

from conftest import auth_header
from app.domain.consent import PURPOSE_GUARDIAN_SPORT
from app.models.participant import Participant


def _create_event(client, org, slug: str) -> int:
    created = client.post(
        "/api/v1/events",
        headers=org,
        json={
            "slug": slug,
            "title": f"FVLS dry-run {slug}",
            "city": "Казань",
            "venue_id": "venue_nizhny_kaban_kazan",
            "calendar_event_id": f"cal-{slug}",
            "status": "registration_open",
            "rules_profile": {
                "governing_body": "FVLS",
                "sanction_body": "IWWF",
                "discipline_codes": ["wakeboard_boat"],
                "scoring_mode": "structured",
                "require_medical_cert": True,
            },
        },
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


def test_media_opt_out_does_not_block_adult(client, db_session):
    org = auth_header(client, "fvls-b-org@example.com", "organizer")
    event_id = _create_event(client, org, "fvls-adult-media")

    adult = auth_header(client, "fvls-adult@example.com", "participant")
    me = client.get("/api/v1/me", headers=adult).json()
    # Adult has no publish/media consents — must NOT block sport eligibility.

    pack = client.post(f"/api/v1/events/{event_id}/contract-pack", headers=org)
    assert pack.status_code == 200, pack.text
    assert pack.json()["total"] >= 4
    # Sign required sport binding
    signed = client.patch(
        f"/api/v1/events/{event_id}/contract-pack/sport_participation",
        headers=org,
        json={"status": "signed"},
    )
    assert signed.status_code == 200, signed.text

    db_session.add(
        Participant(
            event_id=event_id,
            user_id=int(me["id"]),
            full_name="Взрослый Спортсмен",
            birth_year=1998,
            status="registered",
            has_medical_cert=True,
        )
    )
    db_session.commit()
    pid = db_session.query(Participant).filter_by(event_id=event_id).one().id

    decision = client.post(
        f"/api/v1/events/{event_id}/participants/{pid}/eligibility",
        headers=org,
    )
    assert decision.status_code == 200, decision.text
    body = decision.json()
    assert body["allowed"] is True
    assert body["legal_basis_code"] is None


def test_minor_blocked_without_guardian_then_allowed(client, db_session):
    org = auth_header(client, "fvls-b-org2@example.com", "organizer")
    event_id = _create_event(client, org, "fvls-minor-guard")

    pack = client.post(f"/api/v1/events/{event_id}/contract-pack", headers=org)
    assert pack.status_code == 200
    client.patch(
        f"/api/v1/events/{event_id}/contract-pack/sport_participation",
        headers=org,
        json={"status": "signed"},
    )

    minor_h = auth_header(client, "fvls-minor@example.com", "participant")
    guardian_h = auth_header(client, "fvls-guardian@example.com", "participant")
    minor_id = int(client.get("/api/v1/me", headers=minor_h).json()["id"])
    guardian_id = int(client.get("/api/v1/me", headers=guardian_h).json()["id"])

    db_session.add(
        Participant(
            event_id=event_id,
            user_id=minor_id,
            full_name="Минор Спортсмен",
            birth_year=2012,
            status="registered",
            has_medical_cert=True,
        )
    )
    db_session.commit()
    pid = db_session.query(Participant).filter_by(user_id=minor_id).one().id

    denied = client.post(
        f"/api/v1/events/{event_id}/participants/{pid}/eligibility",
        headers=org,
    )
    assert denied.status_code == 200, denied.text
    assert denied.json()["allowed"] is False
    assert denied.json()["legal_basis_code"] == "GUARD_CONSENT_MISSING"

    link = client.post(
        f"/api/v1/events/{event_id}/guardian-links",
        headers=org,
        json={
            "minor_user_id": minor_id,
            "guardian_user_id": guardian_id,
            "relation": "parent",
        },
    )
    assert link.status_code == 201, link.text
    link_id = link.json()["id"]

    grant = client.post(
        "/api/v1/me/consents",
        headers=guardian_h,
        json={"purpose": PURPOSE_GUARDIAN_SPORT},
    )
    assert grant.status_code == 200, grant.text

    act = client.post(
        f"/api/v1/events/{event_id}/guardian-links/{link_id}/activate",
        headers=guardian_h,
    )
    assert act.status_code == 200, act.text
    assert act.json()["status"] == "active"

    allowed = client.post(
        f"/api/v1/events/{event_id}/participants/{pid}/eligibility",
        headers=org,
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["allowed"] is True


def test_dry_run_four_roles_outbound_and_cancel(client, db_session):
    """Phase F: organizer + judge + adult + minor/guardian + outbound stub + cancel."""
    org = auth_header(client, "fvls-f-org@example.com", "organizer")
    judge = auth_header(client, "fvls-f-judge@example.com", "judge")
    event_id = _create_event(client, org, "fvls-four-roles")

    # Contract pack + sign sport
    assert client.post(f"/api/v1/events/{event_id}/contract-pack", headers=org).status_code == 200
    client.patch(
        f"/api/v1/events/{event_id}/contract-pack/sport_participation",
        headers=org,
        json={"status": "signed"},
    )

    adult_h = auth_header(client, "fvls-f-adult@example.com", "participant")
    minor_h = auth_header(client, "fvls-f-minor2@example.com", "participant")
    guard_h = auth_header(client, "fvls-f-guard2@example.com", "participant")
    adult_id = int(client.get("/api/v1/me", headers=adult_h).json()["id"])
    minor_id = int(client.get("/api/v1/me", headers=minor_h).json()["id"])
    guard_id = int(client.get("/api/v1/me", headers=guard_h).json()["id"])

    db_session.add_all(
        [
            Participant(
                event_id=event_id,
                user_id=adult_id,
                full_name="Adult Dry",
                birth_year=1995,
                has_medical_cert=True,
                status="registered",
            ),
            Participant(
                event_id=event_id,
                user_id=minor_id,
                full_name="Minor Dry",
                birth_year=2013,
                has_medical_cert=True,
                status="registered",
            ),
        ]
    )
    db_session.commit()
    adult_p = db_session.query(Participant).filter_by(user_id=adult_id).one().id
    minor_p = db_session.query(Participant).filter_by(user_id=minor_id).one().id

    # Guardian path
    link = client.post(
        f"/api/v1/events/{event_id}/guardian-links",
        headers=org,
        json={"minor_user_id": minor_id, "guardian_user_id": guard_id, "relation": "parent"},
    ).json()
    client.post(
        "/api/v1/me/consents",
        headers=guard_h,
        json={"purpose": PURPOSE_GUARDIAN_SPORT},
    )
    client.post(
        f"/api/v1/events/{event_id}/guardian-links/{link['id']}/activate",
        headers=guard_h,
    )

    for pid in (adult_p, minor_p):
        d = client.post(
            f"/api/v1/events/{event_id}/participants/{pid}/eligibility",
            headers=org,
        )
        assert d.status_code == 200, d.text
        assert d.json()["allowed"] is True

    # Delegation + media permit (judge present as role token sanity)
    assert judge is not None
    deleg = client.post(
        f"/api/v1/events/{event_id}/delegations",
        headers=org,
        json={"org_name": "Сборная Тест", "participant_ids": [adult_p, minor_p]},
    )
    assert deleg.status_code == 201, deleg.text

    permit = client.post(
        f"/api/v1/events/{event_id}/media-permits",
        headers=org,
        json={"holder_name": "Фотограф Тест", "role": "photo", "scope": "venue"},
    )
    assert permit.status_code == 201, permit.text

    out = client.post(f"/api/v1/events/{event_id}/outbound/push", headers=org)
    assert out.status_code == 200, out.text
    assert out.json()["total"] == 3
    assert all(i["status"] == "stub" for i in out.json()["items"])

    cancel = client.post(
        f"/api/v1/events/{event_id}/cancel-cascade",
        headers=org,
        json={"reason": "Тестовая отмена dry-run"},
    )
    assert cancel.status_code == 200, cancel.text
    assert cancel.json()["cascade_status"] == "closed"

    ev = client.get(f"/api/v1/events/{event_id}", headers=org)
    assert ev.status_code == 200
    assert ev.json()["status"] == "cancelled"

    after = client.post(
        f"/api/v1/events/{event_id}/participants/{adult_p}/eligibility",
        headers=org,
    )
    assert after.json()["allowed"] is False
    assert after.json()["legal_basis_code"] == "EVENT_CANCELLED"
