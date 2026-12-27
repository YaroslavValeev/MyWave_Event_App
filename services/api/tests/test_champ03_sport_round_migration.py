"""CHAMP-03: миграция sport_rounds + Heat.sport_round_id без авто-квалификации."""

from __future__ import annotations

import shutil
from pathlib import Path

from sqlalchemy import create_engine, text

from app.db import _ensure_sqlite_columns
from app.models import Heat, SportRound


def _legacy_heats_schema(engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE events (id INTEGER PRIMARY KEY)"))
        conn.execute(text("CREATE TABLE categories (id INTEGER PRIMARY KEY)"))
        conn.execute(text("CREATE TABLE participants (id INTEGER PRIMARY KEY)"))
        conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
        conn.execute(
            text(
                """
                CREATE TABLE heats (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id INTEGER NOT NULL,
                    category_id INTEGER,
                    code VARCHAR(64) NOT NULL,
                    title VARCHAR(255) NOT NULL,
                    heat_number INTEGER NOT NULL DEFAULT 1,
                    scheduled_at DATETIME,
                    status VARCHAR(32) NOT NULL DEFAULT 'planned',
                    notes TEXT,
                    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
        )
        conn.execute(text("INSERT INTO events (id) VALUES (1)"))
        conn.execute(
            text(
                "INSERT INTO heats (event_id, code, title, heat_number) "
                "VALUES (1, 'H1', 'Legacy heat', 1)"
            )
        )


def test_sport_round_id_added_without_backfill(tmp_path: Path):
    source = tmp_path / "source.db"
    source_engine = create_engine(f"sqlite:///{source.as_posix()}", future=True)
    _legacy_heats_schema(source_engine)
    source_engine.dispose()

    copy = tmp_path / "copy.db"
    shutil.copy2(source, copy)
    copy_engine = create_engine(f"sqlite:///{copy.as_posix()}", future=True)
    _ensure_sqlite_columns(copy_engine, f"sqlite:///{copy.as_posix()}")

    with copy_engine.begin() as conn:
        cols = {row[1] for row in conn.execute(text("PRAGMA table_info(heats)")).fetchall()}
        assert "sport_round_id" in cols
        value = conn.execute(text("SELECT sport_round_id FROM heats WHERE id = 1")).scalar()
        assert value is None


def test_sport_round_model_present():
    assert SportRound.__tablename__ == "sport_rounds"
    assert "sport_round_id" in Heat.__table__.c
