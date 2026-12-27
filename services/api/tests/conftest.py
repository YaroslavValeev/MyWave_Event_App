"""Pytest fixtures for API Stage 1."""

from __future__ import annotations

import os
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

# Ensure test env before app import
os.environ["APP_ENV"] = "test"
os.environ["SECRET_KEY"] = "test-secret-key-not-for-production"
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["ENABLE_AUDIT_LOG"] = "1"
os.environ["CORS_ORIGINS"] = "http://testclient"

from app.config import get_settings
from app.db import get_db
from app.main import create_app
from app.models import Base


@pytest.fixture()
def client() -> Generator[TestClient, None, None]:
    get_settings.cache_clear()

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    testing_session_local = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        future=True,
    )
    Base.metadata.create_all(bind=engine)

    import app.db as db_module

    app = create_app()

    def _override_get_db() -> Generator[Session, None, None]:
        session = testing_session_local()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _override_get_db

    with TestClient(app) as test_client:
        # Lifespan init_db may create a separate in-memory engine — rebind to ours.
        db_module._engine = engine
        db_module._SessionLocal = testing_session_local
        get_settings().data_dir.mkdir(parents=True, exist_ok=True)
        yield test_client

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    get_settings.cache_clear()


@pytest.fixture()
def db_session(client: TestClient) -> Generator[Session, None, None]:
    """Shared DB session bound to the same in-memory engine as the TestClient."""
    import app.db as db_module

    assert db_module._SessionLocal is not None
    session = db_module._SessionLocal()
    try:
        yield session
    finally:
        session.close()


def register_payload(**overrides):
    data = {
        "phone": "+79001112233",
        "email": "athlete@example.com",
        "display_name": "Тест Участник",
        "requested_role": "participant",
        "accept_terms": True,
        "accept_privacy": True,
    }
    data.update(overrides)
    return data


def auth_header(client: TestClient, email: str, role: str) -> dict[str, str]:
    response = client.post("/api/v1/auth/dev-login", json={"email": email, "role": role})
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def assign_judge(
    client: TestClient,
    org_headers: dict[str, str],
    event_id: int,
    judge_headers: dict[str, str],
    heat_id: int | None = None,
) -> dict:
    me = client.get("/api/v1/me", headers=judge_headers)
    assert me.status_code == 200, me.text
    payload: dict = {"judge_user_id": me.json()["id"]}
    if heat_id is not None:
        payload["heat_id"] = heat_id
    assigned = client.post(
        f"/api/v1/events/{event_id}/judge-assignments",
        headers=org_headers,
        json=payload,
    )
    assert assigned.status_code == 201, assigned.text
    return assigned.json()


def appoint_chief_judge(db_session: Session, *, event_id: int, user_email: str) -> None:
    from sqlalchemy import select

    from app.models.event import Event
    from app.models.official import Official
    from app.models.user import User

    user = db_session.scalar(select(User).where(User.email == user_email))
    assert user is not None, f"user {user_email} not found"
    event = db_session.get(Event, event_id)
    assert event is not None
    event.competition_start_type = "official"
    db_session.add(
        Official(
            event_id=event_id,
            full_name="Главный судья",
            position="chief_judge",
            user_id=user.id,
            sort_order=1,
        )
    )
    db_session.commit()
