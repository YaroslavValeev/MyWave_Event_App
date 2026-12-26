"""CHECKLIST-01: catalog, idempotent import, wishes, previews."""

from __future__ import annotations

from conftest import auth_header


def test_organizer_catalog_has_73_stable_ids(client):
    response = client.get("/api/v1/checklist-templates/organizer")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["item_count"] == 73
    assert body["section_count"] == 11
    ids = [item["id"] for item in body["items"]]
    assert ids[0] == "judge-1-1"
    assert ids[-1] == "partner-11-9"
    assert len(set(ids)) == 73
    assert all(item["legal_requirement"] is False for item in body["items"])


def test_import_consume_is_idempotent_and_keeps_wishes(client):
    created = client.post(
        "/api/v1/checklist-imports",
        json={
            "template_id": "organizer-checklist",
            "template_version": "2026.12.1",
            "idempotency_key": "site-demo-key-001",
            "wished_item_ids": ["judge-1-1", "aqua-2-1"],
            "source": "site_checklist",
        },
    )
    assert created.status_code == 201, created.text
    import_id = created.json()["import_id"]
    assert "token" not in created.text.lower()

    reused = client.post(
        "/api/v1/checklist-imports",
        json={
            "template_id": "organizer-checklist",
            "template_version": "2026.12.1",
            "idempotency_key": "site-demo-key-001",
            "wished_item_ids": ["judge-1-1"],
            "source": "site_checklist",
        },
    )
    assert reused.status_code == 201
    assert reused.json()["import_id"] == import_id
    assert reused.json()["reused"] is True

    preview = client.get(f"/api/v1/checklist-imports/{import_id}")
    assert preview.status_code == 200
    assert preview.json()["item_count"] == 73
    assert preview.json()["wished_count"] == 2

    org = auth_header(client, "checklist-org@example.com", "organizer")
    first = client.post(f"/api/v1/checklist-imports/{import_id}/consume", headers=org)
    assert first.status_code == 200, first.text
    event_id = first.json()["event_id"]
    assert first.json()["reused"] is False
    assert first.json()["status"] == "draft"

    second = client.post(f"/api/v1/checklist-imports/{import_id}/consume", headers=org)
    assert second.status_code == 200
    assert second.json()["event_id"] == event_id
    assert second.json()["reused"] is True

    instance = client.get(f"/api/v1/events/{event_id}/organizer-checklist", headers=org)
    assert instance.status_code == 200, instance.text
    body = instance.json()
    assert body["total"] == 73
    wished = [item for item in body["items"] if item["imported_wish"]]
    assert {item["item_id"] for item in wished} == {"judge-1-1", "aqua-2-1"}
    assert all(item["status"] == "not_started" for item in wished)

    item = next(i for i in body["items"] if i["item_id"] == "aqua-2-1")
    patched = client.patch(
        f"/api/v1/events/{event_id}/organizer-checklist/{item['id']}",
        headers=org,
        json={"status": "in_progress", "comment": "Проверяем акваторию"},
    )
    assert patched.status_code == 200
    assert patched.json()["status"] == "in_progress"

    denied_na = client.patch(
        f"/api/v1/events/{event_id}/organizer-checklist/{item['id']}",
        headers=org,
        json={"status": "not_applicable"},
    )
    assert denied_na.status_code == 400

    custom = client.post(
        f"/api/v1/events/{event_id}/organizer-checklist/custom",
        headers=org,
        json={"title": "Свой пункт организатора", "comment": "Локальная договорённость"},
    )
    assert custom.status_code == 201
    assert custom.json()["is_custom"] is True

    for kind in ("official", "sport", "spectator"):
        preview_resp = client.get(f"/api/v1/events/{event_id}/previews/{kind}", headers=org)
        assert preview_resp.status_code == 200, preview_resp.text
        payload = preview_resp.json()["payload"]
        dumped = str(payload).lower()
        if kind == "spectator":
            assert preview_resp.json()["public_safe"] is True
            assert "phone" not in dumped
            assert "medical_cert" not in dumped
            assert "has_medical_cert" not in dumped
            assert payload["hidden"] == [
                "medical",
                "contacts",
                "closed_tariffs",
                "documents",
                "unpublished_results",
            ]


def _publish_event_with_athlete_and_draft_score(client, db_session, org):
    created = client.post(
        "/api/v1/events",
        headers=org,
        json={
            "slug": "preview-privacy-cup",
            "title": "Preview Privacy Cup",
            "city": "Казань",
            "status": "published",
        },
    )
    assert created.status_code in {200, 201}, created.text
    event_id = created.json()["id"]

    from app.models.participant import Participant
    from app.models.result import Result

    participant = Participant(
        event_id=event_id,
        full_name="Секретный Спортсмен",
        club="Тайный клуб",
        status="accepted",
        phone="+79005550001",
    )
    db_session.add(participant)
    db_session.flush()
    db_session.add(
        Result(
            event_id=event_id,
            participant_id=participant.id,
            status="draft",
            score=91.25,
            place=1,
        )
    )
    db_session.commit()
    return event_id, participant.id


def test_sport_preview_hides_names_and_unpublished_scores_without_auth(client, db_session):
    org = auth_header(client, "preview-org@example.com", "organizer")
    event_id, _participant_id = _publish_event_with_athlete_and_draft_score(client, db_session, org)

    anonymous = client.get(f"/api/v1/events/{event_id}/previews/sport")
    assert anonymous.status_code == 401, anonymous.text
    leaked = anonymous.text
    assert "Секретный Спортсмен" not in leaked
    assert "91.25" not in leaked

    athlete = auth_header(client, "preview-athlete@example.com", "participant")
    denied = client.get(f"/api/v1/events/{event_id}/previews/sport", headers=athlete)
    assert denied.status_code == 403, denied.text
    assert "Секретный Спортсмен" not in denied.text
    assert "91.25" not in denied.text

    allowed = client.get(f"/api/v1/events/{event_id}/previews/sport", headers=org)
    assert allowed.status_code == 200, allowed.text
    payload = allowed.json()["payload"]
    assert any(row["full_name"] == "Секретный Спортсмен" for row in payload["athletes"])
    assert any(row["score"] == 91.25 and row["status"] == "draft" for row in payload["results"])


def test_spectator_preview_hides_names_without_publish_consent(client):
    org = auth_header(client, "spec-org@example.com", "organizer")
    created = client.post(
        "/api/v1/events",
        headers=org,
        json={
            "slug": "spectator-consent-cup",
            "title": "Spectator Consent Cup",
            "status": "registration_open",
        },
    )
    assert created.status_code in {200, 201}, created.text
    event_id = created.json()["id"]

    from conftest import register_payload

    registered = client.post(
        "/api/v1/auth/register",
        json=register_payload(
            email="hidden.spectator@example.com",
            phone="+79001110077",
            display_name="Скрытый Зрительский Атлет",
            accept_publish_name=False,
        ),
    )
    assert registered.status_code == 200, registered.text
    athlete_headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}
    applied = client.post(
        f"/api/v1/events/{event_id}/applications",
        headers=athlete_headers,
        json={"region": "Татарстан"},
    )
    assert applied.status_code == 201, applied.text
    accepted = client.patch(
        f"/api/v1/events/{event_id}/applications/{applied.json()['id']}",
        headers=org,
        json={"status": "accepted"},
    )
    assert accepted.status_code == 200, accepted.text

    hidden = client.get(f"/api/v1/events/{event_id}/previews/spectator")
    assert hidden.status_code == 200, hidden.text
    hidden_text = hidden.text
    assert "Скрытый Зрительский Атлет" not in hidden_text
    names = [row.get("display_name") for row in hidden.json()["payload"]["participants"]]
    assert "Скрытый Зрительский Атлет" not in names

    grant = client.post(
        "/api/v1/me/consents",
        headers=athlete_headers,
        json={"purpose": "publish_name_and_results"},
    )
    assert grant.status_code == 200, grant.text

    visible = client.get(f"/api/v1/events/{event_id}/previews/spectator")
    assert visible.status_code == 200, visible.text
    visible_names = [row.get("display_name") for row in visible.json()["payload"]["participants"]]
    assert "Скрытый Зрительский Атлет" in visible_names


def test_second_event_and_parallel_import_retries(client, db_session, monkeypatch):
    first_payload = {
        "template_id": "organizer-checklist",
        "template_version": "2026.12.1",
        "idempotency_key": "site-event-one-key",
        "wished_item_ids": ["judge-1-1"],
        "source": "site_checklist",
    }
    second_payload = {
        **first_payload,
        "idempotency_key": "site-event-two-key",
        "wished_item_ids": ["aqua-2-1"],
    }

    first = client.post("/api/v1/checklist-imports", json=first_payload)
    retry = client.post("/api/v1/checklist-imports", json=first_payload)
    assert first.status_code == 201, first.text
    assert retry.status_code == 201, retry.text
    first_import_id = first.json()["import_id"]
    assert retry.json()["import_id"] == first_import_id
    assert retry.json()["reused"] is True

    second = client.post("/api/v1/checklist-imports", json=second_payload)
    assert second.status_code == 201, second.text
    second_import_id = second.json()["import_id"]
    assert second_import_id != first_import_id

    from app.schemas.organizer_checklist import ChecklistImportCreate
    from app.services import organizer_checklist_service as import_service

    lookups = {"count": 0}
    real_lookup = import_service._session_by_idempotency_key

    def miss_once(db, key):
        lookups["count"] += 1
        if lookups["count"] == 1:
            return None
        return real_lookup(db, key)

    monkeypatch.setattr(import_service, "_session_by_idempotency_key", miss_once)
    raced, reused = import_service.create_import_session(
        db_session,
        ChecklistImportCreate(**first_payload),
    )
    assert reused is True
    assert raced.import_id == first_import_id

    org = auth_header(client, "second-event-org@example.com", "organizer")
    first_consume = client.post(
        f"/api/v1/checklist-imports/{first_import_id}/consume",
        headers=org,
    )
    first_retry = client.post(
        f"/api/v1/checklist-imports/{first_import_id}/consume",
        headers=org,
    )
    second_consume = client.post(
        f"/api/v1/checklist-imports/{second_import_id}/consume",
        headers=org,
    )
    assert first_consume.status_code == 200, first_consume.text
    assert first_retry.status_code == 200, first_retry.text
    assert second_consume.status_code == 200, second_consume.text
    first_event_id = first_consume.json()["event_id"]
    assert first_retry.json()["event_id"] == first_event_id
    assert first_retry.json()["reused"] is True
    second_event_id = second_consume.json()["event_id"]
    assert second_event_id != first_event_id

    replay_second = client.post(
        f"/api/v1/checklist-imports/{second_import_id}/consume",
        headers=org,
    )
    assert replay_second.json()["event_id"] == second_event_id


def test_participant_cannot_consume_import(client):
    created = client.post(
        "/api/v1/checklist-imports",
        json={
            "idempotency_key": "site-demo-key-002",
            "wished_item_ids": [],
        },
    )
    import_id = created.json()["import_id"]
    part = auth_header(client, "checklist-part@example.com", "participant")
    denied = client.post(f"/api/v1/checklist-imports/{import_id}/consume", headers=part)
    assert denied.status_code == 403


def _published_event_with_internal_checklist(client, org):
    created = client.post(
        "/api/v1/checklist-imports",
        json={"idempotency_key": "site-acl-key-001", "wished_item_ids": ["judge-1-1"]},
    )
    import_id = created.json()["import_id"]
    consumed = client.post(f"/api/v1/checklist-imports/{import_id}/consume", headers=org)
    event_id = consumed.json()["event_id"]
    published = client.patch(
        f"/api/v1/events/{event_id}/status",
        headers=org,
        json={"status": "published"},
    )
    assert published.status_code == 200, published.text
    checklist = client.get(f"/api/v1/events/{event_id}/organizer-checklist", headers=org)
    item = next(row for row in checklist.json()["items"] if row["item_id"] == "judge-1-1")
    patched = client.patch(
        f"/api/v1/events/{event_id}/organizer-checklist/{item['id']}",
        headers=org,
        json={
            "status": "in_progress",
            "assignee": "Главный секретарь",
            "comment": "Внутренний комментарий оргкомитета",
            "evidence": "Закрытая служебная записка",
        },
    )
    assert patched.status_code == 200, patched.text
    return event_id


def _assert_no_internal_checklist_leak(response):
    body = response.text
    assert "Внутренний комментарий оргкомитета" not in body
    assert "Главный секретарь" not in body
    assert "Закрытая служебная записка" not in body


def test_permission_matrix_for_internal_checklist_and_previews(client, db_session):
    from app.models.organizer_checklist import EventOrganizerChecklist

    org = auth_header(client, "acl-org@example.com", "organizer")
    event_id = _published_event_with_internal_checklist(client, org)
    roles = {
        "anonymous": None,
        "athlete": auth_header(client, "acl-athlete@example.com", "participant"),
        "judge": auth_header(client, "acl-judge@example.com", "judge"),
        "organizer": org,
        "admin": auth_header(client, "acl-admin@example.com", "platform_admin"),
    }

    anonymous_checklist = client.get(f"/api/v1/events/{event_id}/organizer-checklist")
    assert anonymous_checklist.status_code == 401
    _assert_no_internal_checklist_leak(anonymous_checklist)

    for role_name in ("athlete", "judge"):
        denied = client.get(
            f"/api/v1/events/{event_id}/organizer-checklist",
            headers=roles[role_name],
        )
        assert denied.status_code == 403, denied.text
        _assert_no_internal_checklist_leak(denied)
        official = client.get(
            f"/api/v1/events/{event_id}/previews/official",
            headers=roles[role_name],
        )
        assert official.status_code == 403, official.text
        sport = client.get(
            f"/api/v1/events/{event_id}/previews/sport",
            headers=roles[role_name],
        )
        assert sport.status_code == 403, sport.text
        spectator = client.get(
            f"/api/v1/events/{event_id}/previews/spectator",
            headers=roles[role_name],
        )
        assert spectator.status_code == 200, spectator.text

    anonymous_official = client.get(f"/api/v1/events/{event_id}/previews/official")
    assert anonymous_official.status_code == 401
    anonymous_sport = client.get(f"/api/v1/events/{event_id}/previews/sport")
    assert anonymous_sport.status_code == 401
    anonymous_spectator = client.get(f"/api/v1/events/{event_id}/previews/spectator")
    assert anonymous_spectator.status_code == 200

    for role_name in ("organizer", "admin"):
        allowed = client.get(
            f"/api/v1/events/{event_id}/organizer-checklist",
            headers=roles[role_name],
        )
        assert allowed.status_code == 200, allowed.text
        item = next(row for row in allowed.json()["items"] if row["item_id"] == "judge-1-1")
        assert item["comment"] == "Внутренний комментарий оргкомитета"
        assert item["assignee"] == "Главный секретарь"
        assert item["evidence"] == "Закрытая служебная записка"
        for kind in ("official", "sport"):
            preview = client.get(
                f"/api/v1/events/{event_id}/previews/{kind}",
                headers=roles[role_name],
            )
            assert preview.status_code == 200, preview.text

    item = client.get(f"/api/v1/events/{event_id}/organizer-checklist", headers=org).json()["items"][0]
    anonymous_patch = client.patch(
        f"/api/v1/events/{event_id}/organizer-checklist/{item['id']}",
        json={"status": "confirmed"},
    )
    assert anonymous_patch.status_code == 401
    for role_name in ("athlete", "judge"):
        denied_patch = client.patch(
            f"/api/v1/events/{event_id}/organizer-checklist/{item['id']}",
            headers=roles[role_name],
            json={"status": "confirmed", "comment": "Попытка чужой правки"},
        )
        assert denied_patch.status_code == 403, denied_patch.text
        _assert_no_internal_checklist_leak(denied_patch)
        denied_custom = client.post(
            f"/api/v1/events/{event_id}/organizer-checklist/custom",
            headers=roles[role_name],
            json={"title": "Чужой пункт"},
        )
        assert denied_custom.status_code == 403, denied_custom.text
    anonymous_custom = client.post(
        f"/api/v1/events/{event_id}/organizer-checklist/custom",
        json={"title": "Чужой пункт"},
    )
    assert anonymous_custom.status_code == 401
    admin_patch = client.patch(
        f"/api/v1/events/{event_id}/organizer-checklist/{item['id']}",
        headers=roles["admin"],
        json={"status": "in_review", "comment": "Внутренний комментарий оргкомитета"},
    )
    assert admin_patch.status_code == 200, admin_patch.text

    created_event = client.post(
        "/api/v1/events",
        headers=org,
        json={
            "slug": "acl-empty-checklist-cup",
            "title": "ACL Empty Checklist Cup",
            "status": "published",
        },
    )
    assert created_event.status_code in {200, 201}, created_event.text
    empty_event_id = created_event.json()["id"]
    athlete_seed = client.get(
        f"/api/v1/events/{empty_event_id}/organizer-checklist",
        headers=roles["athlete"],
    )
    assert athlete_seed.status_code == 403, athlete_seed.text
    db_session.expire_all()
    assert (
        db_session.query(EventOrganizerChecklist).filter_by(event_id=empty_event_id).count()
        == 0
    )
    instances = db_session.query(EventOrganizerChecklist).filter_by(event_id=event_id).all()
    assert len(instances) == 1


def test_consume_retry_by_another_organizer_and_expired_import(client, db_session):
    from datetime import datetime, timedelta, timezone

    from app.models.event import Event
    from app.models.organizer_checklist import ChecklistImportSession

    created = client.post(
        "/api/v1/checklist-imports",
        json={"idempotency_key": "site-other-account-key", "wished_item_ids": []},
    )
    import_id = created.json()["import_id"]
    org_a = auth_header(client, "consume-a@example.com", "organizer")
    org_b = auth_header(client, "consume-b@example.com", "organizer")
    first = client.post(f"/api/v1/checklist-imports/{import_id}/consume", headers=org_a)
    assert first.status_code == 200, first.text
    event_id = first.json()["event_id"]

    other = client.post(f"/api/v1/checklist-imports/{import_id}/consume", headers=org_b)
    assert other.status_code == 200, other.text
    assert other.json()["event_id"] == event_id
    assert other.json()["reused"] is True
    admin = auth_header(client, "consume-admin@example.com", "event_admin")
    admin_retry = client.post(f"/api/v1/checklist-imports/{import_id}/consume", headers=admin)
    assert admin_retry.status_code == 200, admin_retry.text
    assert admin_retry.json()["event_id"] == event_id
    athlete = auth_header(client, "consume-athlete@example.com", "participant")
    judge = auth_header(client, "consume-judge@example.com", "judge")
    assert client.post(f"/api/v1/checklist-imports/{import_id}/consume").status_code == 401
    assert (
        client.post(f"/api/v1/checklist-imports/{import_id}/consume", headers=athlete).status_code
        == 403
    )
    assert (
        client.post(f"/api/v1/checklist-imports/{import_id}/consume", headers=judge).status_code
        == 403
    )
    db_session.expire_all()
    drafts = db_session.query(Event).filter(Event.slug.like("checklist-draft-%")).all()
    assert len(drafts) == 1

    expired = client.post(
        "/api/v1/checklist-imports",
        json={"idempotency_key": "site-expired-import-key", "wished_item_ids": []},
    )
    expired_id = expired.json()["import_id"]
    row = (
        db_session.query(ChecklistImportSession)
        .filter_by(import_id=expired_id)
        .one()
    )
    row.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    db_session.commit()

    preview = client.get(f"/api/v1/checklist-imports/{expired_id}")
    assert preview.status_code == 410, preview.text
    consume = client.post(
        f"/api/v1/checklist-imports/{expired_id}/consume",
        headers=org_a,
    )
    assert consume.status_code == 410, consume.text


def test_concurrent_consume_returns_one_event_on_file_db(tmp_path):
    import os
    from concurrent.futures import ThreadPoolExecutor

    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import sessionmaker

    from app.config import get_settings
    from app.db import get_db
    from app.main import create_app
    from app.models import Base
    from app.models.event import Event

    db_path = tmp_path / "checklist_concurrent.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False, "timeout": 30},
        future=True,
    )
    with engine.begin() as conn:
        conn.execute(text("PRAGMA journal_mode=WAL"))
        conn.execute(text("PRAGMA busy_timeout=30000"))
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    Base.metadata.create_all(bind=engine)

    get_settings.cache_clear()
    os.environ["APP_ENV"] = "test"
    app = create_app()

    def _override_get_db():
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _override_get_db
    import app.db as db_module

    with TestClient(app) as client:
        db_module._engine = engine
        db_module._SessionLocal = session_factory
        created = client.post(
            "/api/v1/checklist-imports",
            json={"idempotency_key": "site-concurrent-consume-key", "wished_item_ids": ["aqua-2-1"]},
        )
        assert created.status_code == 201, created.text
        import_id = created.json()["import_id"]
        org = auth_header(client, "concurrent-org@example.com", "organizer")

        def _consume(_):
            return client.post(
                f"/api/v1/checklist-imports/{import_id}/consume",
                headers=org,
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(_consume, range(2)))

        assert all(item.status_code == 200 for item in responses), [item.text for item in responses]
        event_ids = {item.json()["event_id"] for item in responses}
        assert len(event_ids) == 1
        session = session_factory()
        try:
            drafts = session.query(Event).filter(Event.slug.like("checklist-draft-%")).all()
            assert len(drafts) == 1
        finally:
            session.close()

    app.dependency_overrides.clear()
    engine.dispose()
    get_settings.cache_clear()
