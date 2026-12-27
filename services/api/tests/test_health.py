"""Health and ready endpoint tests."""

from __future__ import annotations

from sqlalchemy import text


def test_health_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] in {"ok", "degraded"}
    assert "app" in body
    assert "env" in body
    assert "time" in body
    assert "db_ok" in body
    assert body["db_ok"] is True
    assert body["status"] == "ok"
    assert body.get("version")
    assert isinstance(body["version"], str)
    # Default test DB has no integration stand meta.
    assert body.get("integration_stand_id") is None


def test_health_exposes_integration_stand_id(client, db_session):
    stand_id = "mwstand_health_probe_001"
    db_session.execute(
        text(
            "CREATE TABLE IF NOT EXISTS integration_stand_meta ("
            "stand_id TEXT PRIMARY KEY NOT NULL, "
            "kind TEXT NOT NULL DEFAULT 'synthetic', "
            "created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
    )
    db_session.execute(text("DELETE FROM integration_stand_meta"))
    db_session.execute(
        text("INSERT INTO integration_stand_meta (stand_id, kind) VALUES (:sid, 'synthetic')"),
        {"sid": stand_id},
    )
    db_session.commit()

    response = client.get("/health")
    assert response.status_code == 200
    assert response.json().get("integration_stand_id") == stand_id


def test_ready_ok(client):
    response = client.get("/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["db_ok"] is True
