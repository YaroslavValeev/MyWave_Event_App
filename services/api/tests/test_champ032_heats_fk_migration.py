"""CHAMP-03.2 P0#8: FK rebuild of heats on a full DB copy — IDs/counts/relations intact."""

from __future__ import annotations

import shutil
from pathlib import Path

from sqlalchemy import create_engine, text

from app.db import _ensure_sqlite_columns


def _build_full_legacy_db(engine) -> dict:
    """Schema with heats lacking FK to sport_rounds, plus related competition rows."""
    with engine.begin() as conn:
        conn.execute(text("PRAGMA foreign_keys=OFF"))
        for stmt in (
            "CREATE TABLE events (id INTEGER PRIMARY KEY, slug TEXT)",
            "CREATE TABLE categories (id INTEGER PRIMARY KEY, event_id INTEGER)",
            "CREATE TABLE participants (id INTEGER PRIMARY KEY, event_id INTEGER)",
            "CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT)",
            """
            CREATE TABLE sport_rounds (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id INTEGER NOT NULL,
                category_id INTEGER NOT NULL,
                discipline_code VARCHAR(64),
                round_kind VARCHAR(32) NOT NULL,
                code VARCHAR(64) NOT NULL,
                title_ru VARCHAR(255) NOT NULL,
                sort_order INTEGER NOT NULL DEFAULT 0,
                status VARCHAR(32) NOT NULL DEFAULT 'planned',
                rules_pack_id VARCHAR(64) NOT NULL,
                bracket_pack_id VARCHAR(64),
                bracket_version VARCHAR(32),
                lcq_enabled BOOLEAN,
                notes TEXT,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """,
            # heats WITHOUT FK to sport_rounds (pre-migration shape with column already present)
            """
            CREATE TABLE heats (
                id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                event_id INTEGER NOT NULL,
                category_id INTEGER,
                sport_round_id INTEGER,
                code VARCHAR(64) NOT NULL,
                title VARCHAR(255) NOT NULL,
                heat_number INTEGER NOT NULL DEFAULT 1,
                scheduled_at DATETIME,
                status VARCHAR(32) NOT NULL DEFAULT 'planned',
                notes TEXT,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (event_id, code)
            )
            """,
            """
            CREATE TABLE start_list_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id INTEGER NOT NULL,
                heat_id INTEGER NOT NULL,
                participant_id INTEGER NOT NULL,
                start_order INTEGER NOT NULL,
                bib_number VARCHAR(32),
                status VARCHAR(32) NOT NULL DEFAULT 'scheduled'
            )
            """,
            """
            CREATE TABLE judge_assignments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id INTEGER NOT NULL,
                judge_user_id INTEGER NOT NULL,
                heat_id INTEGER,
                role VARCHAR(32)
            )
            """,
            """
            CREATE TABLE judge_scores (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id INTEGER NOT NULL,
                participant_id INTEGER NOT NULL,
                heat_id INTEGER,
                judge_user_id INTEGER NOT NULL,
                attempt_no INTEGER NOT NULL DEFAULT 1,
                engine VARCHAR(64) NOT NULL,
                criteria_json TEXT NOT NULL,
                total REAL NOT NULL,
                version INTEGER NOT NULL DEFAULT 1
            )
            """,
            """
            CREATE TABLE results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id INTEGER NOT NULL,
                participant_id INTEGER NOT NULL,
                heat_id INTEGER,
                score REAL,
                place INTEGER,
                status VARCHAR(32) NOT NULL DEFAULT 'draft',
                attempt_no INTEGER NOT NULL DEFAULT 1
            )
            """,
        ):
            conn.execute(text(stmt))

        conn.execute(text("INSERT INTO events (id, slug) VALUES (1, 'mig-full')"))
        conn.execute(text("INSERT INTO categories (id, event_id) VALUES (10, 1)"))
        conn.execute(text("INSERT INTO participants (id, event_id) VALUES (100, 1), (101, 1)"))
        conn.execute(text("INSERT INTO users (id, email) VALUES (7, 'j@example.com')"))
        conn.execute(
            text(
                """
                INSERT INTO sport_rounds (
                    id, event_id, category_id, round_kind, code, title_ru, rules_pack_id
                ) VALUES (5, 1, 10, 'qualification', 'q1', 'Qual', 'IWWF_CABLE_TI_2025')
                """
            )
        )
        conn.execute(
            text(
                """
                INSERT INTO heats (
                    id, event_id, category_id, sport_round_id, code, title, heat_number, status
                ) VALUES
                (42, 1, 10, 5, 'G1', 'Group 1', 1, 'planned'),
                (43, 1, 10, 5, 'G2', 'Group 2', 2, 'planned')
                """
            )
        )
        conn.execute(
            text(
                """
                INSERT INTO start_list_entries
                (id, event_id, heat_id, participant_id, start_order, bib_number, status)
                VALUES
                (1, 1, 42, 100, 1, '1', 'ready'),
                (2, 1, 42, 101, 2, '2', 'ready'),
                (3, 1, 43, 100, 1, '1', 'ready')
                """
            )
        )
        conn.execute(
            text(
                """
                INSERT INTO judge_assignments (id, event_id, judge_user_id, heat_id, role)
                VALUES (1, 1, 7, 42, 'panel'), (2, 1, 7, 43, 'panel')
                """
            )
        )
        conn.execute(
            text(
                """
                INSERT INTO judge_scores
                (id, event_id, participant_id, heat_id, judge_user_id, attempt_no, engine, criteria_json, total, version)
                VALUES
                (11, 1, 100, 42, 7, 1, 'IWWF_CABLE_TI', '{}', 70.0, 1),
                (12, 1, 101, 42, 7, 1, 'IWWF_CABLE_TI', '{}', 71.0, 1)
                """
            )
        )
        conn.execute(
            text(
                """
                INSERT INTO results (id, event_id, participant_id, heat_id, score, place, status, attempt_no)
                VALUES (21, 1, 100, 42, 70.0, 2, 'verified', 1),
                       (22, 1, 101, 42, 71.0, 1, 'verified', 1)
                """
            )
        )

    return {
        "heats": 2,
        "start_list": 3,
        "assignments": 2,
        "scores": 2,
        "results": 2,
        "heat_ids": [42, 43],
        "score_ids": [11, 12],
        "result_ids": [21, 22],
    }


def _snapshot(conn) -> dict:
    return {
        "heats": list(
            conn.execute(
                text(
                    "SELECT id, event_id, category_id, sport_round_id, code, title, heat_number, status "
                    "FROM heats ORDER BY id"
                )
            ).fetchall()
        ),
        "start_list": list(
            conn.execute(
                text(
                    "SELECT id, heat_id, participant_id, start_order FROM start_list_entries ORDER BY id"
                )
            ).fetchall()
        ),
        "assignments": list(
            conn.execute(
                text("SELECT id, heat_id, judge_user_id FROM judge_assignments ORDER BY id")
            ).fetchall()
        ),
        "scores": list(
            conn.execute(
                text("SELECT id, heat_id, participant_id, total FROM judge_scores ORDER BY id")
            ).fetchall()
        ),
        "results": list(
            conn.execute(
                text("SELECT id, heat_id, participant_id, score, place FROM results ORDER BY id")
            ).fetchall()
        ),
        "fk_check": list(conn.execute(text("PRAGMA foreign_key_check")).fetchall()),
        "heat_sql": conn.execute(
            text("SELECT sql FROM sqlite_master WHERE type='table' AND name='heats'")
        ).scalar(),
    }


def test_heats_fk_rebuild_preserves_full_graph(tmp_path: Path):
    source = tmp_path / "full_source.db"
    eng = create_engine(f"sqlite:///{source.as_posix()}", future=True)
    expected_counts = _build_full_legacy_db(eng)
    with eng.begin() as conn:
        before = _snapshot(conn)
        assert "REFERENCES sport_rounds" not in (before["heat_sql"] or "")
        assert len(before["heats"]) == expected_counts["heats"]
    eng.dispose()

    copy = tmp_path / "full_copy.db"
    shutil.copy2(source, copy)
    copy_url = f"sqlite:///{copy.as_posix()}"
    copy_eng = create_engine(copy_url, future=True)

    # First migration pass
    _ensure_sqlite_columns(copy_eng, copy_url)
    with copy_eng.begin() as conn:
        after = _snapshot(conn)
        assert "REFERENCES sport_rounds" in (after["heat_sql"] or "")
        assert after["heats"] == before["heats"]
        assert after["start_list"] == before["start_list"]
        assert after["assignments"] == before["assignments"]
        assert after["scores"] == before["scores"]
        assert after["results"] == before["results"]
        assert after["fk_check"] == []
        assert [row[0] for row in after["heats"]] == expected_counts["heat_ids"]
        assert [row[0] for row in after["scores"]] == expected_counts["score_ids"]
        assert [row[0] for row in after["results"]] == expected_counts["result_ids"]

    # Idempotent second pass
    _ensure_sqlite_columns(copy_eng, copy_url)
    with copy_eng.begin() as conn:
        again = _snapshot(conn)
        assert again["heats"] == after["heats"]
        assert again["fk_check"] == []
        assert "REFERENCES sport_rounds" in (again["heat_sql"] or "")
    copy_eng.dispose()
