"""CHAMP-01: migrate judge_scores uniqueness on a copied SQLite DB only."""

from __future__ import annotations

import shutil
from pathlib import Path

from sqlalchemy import create_engine, text

from app.db import _ensure_sqlite_columns


def _old_schema(engine) -> None:
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE events (id INTEGER PRIMARY KEY)"))
        conn.execute(text("CREATE TABLE participants (id INTEGER PRIMARY KEY)"))
        conn.execute(text("CREATE TABLE heats (id INTEGER PRIMARY KEY)"))
        conn.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
        conn.execute(
            text(
                """
                CREATE TABLE judge_scores (
                    id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                    event_id INTEGER NOT NULL,
                    participant_id INTEGER NOT NULL,
                    heat_id INTEGER,
                    judge_user_id INTEGER NOT NULL,
                    attempt_no INTEGER NOT NULL,
                    engine VARCHAR(64) NOT NULL,
                    criteria_json TEXT NOT NULL,
                    total FLOAT NOT NULL,
                    notes TEXT,
                    version INTEGER NOT NULL DEFAULT 1,
                    idempotency_key VARCHAR(128),
                    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE (event_id, participant_id, judge_user_id, attempt_no)
                )
                """
            )
        )
        conn.execute(text("INSERT INTO events (id) VALUES (1)"))
        conn.execute(text("INSERT INTO participants (id) VALUES (1)"))
        conn.execute(text("INSERT INTO heats (id) VALUES (10), (20)"))
        conn.execute(text("INSERT INTO users (id) VALUES (7)"))
        conn.execute(
            text(
                """
                INSERT INTO judge_scores (
                    event_id, participant_id, heat_id, judge_user_id, attempt_no,
                    engine, criteria_json, total
                ) VALUES (1, 1, 10, 7, 1, 'WSWS_DRIVE', '{}', 75)
                """
            )
        )


def test_heat_unique_migration_runs_on_db_copy(tmp_path: Path):
    source = tmp_path / "source.db"
    source_engine = create_engine(f"sqlite:///{source.as_posix()}", future=True)
    _old_schema(source_engine)
    source_engine.dispose()

    copy = tmp_path / "copy.db"
    shutil.copy2(source, copy)
    copy_engine = create_engine(f"sqlite:///{copy.as_posix()}", future=True)
    _ensure_sqlite_columns(copy_engine, f"sqlite:///{copy.as_posix()}")

    with copy_engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO judge_scores (
                    event_id, participant_id, heat_id, judge_user_id, attempt_no,
                    engine, criteria_json, total
                ) VALUES (1, 1, 20, 7, 1, 'WSWS_DRIVE', '{}', 80)
                """
            )
        )
        total = conn.execute(text("SELECT count(*) FROM judge_scores")).scalar()
        assert total == 2
        source_count = None
    copy_engine.dispose()

    source_engine = create_engine(f"sqlite:///{source.as_posix()}", future=True)
    with source_engine.begin() as conn:
        source_count = conn.execute(text("SELECT count(*) FROM judge_scores")).scalar()
        failed = False
        try:
            conn.execute(
                text(
                    """
                    INSERT INTO judge_scores (
                        event_id, participant_id, heat_id, judge_user_id, attempt_no,
                        engine, criteria_json, total
                    ) VALUES (1, 1, 20, 7, 1, 'WSWS_DRIVE', '{}', 80)
                    """
                )
            )
        except Exception:
            failed = True
        assert failed
        assert source_count == 1
    source_engine.dispose()
