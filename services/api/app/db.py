"""Database engine and session helpers."""

from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings

_engine = None
_SessionLocal: sessionmaker[Session] | None = None


def _make_engine(database_url: str):
    connect_args = {}
    if database_url.startswith("sqlite"):
        connect_args = {"check_same_thread": False}
    return create_engine(database_url, connect_args=connect_args, future=True)


def init_db(settings: Settings | None = None) -> None:
    """Create engine, ensure data dir, and create tables."""
    global _engine, _SessionLocal

    settings = settings or get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    (settings.data_dir / ".gitkeep").touch(exist_ok=True)

    _engine = _make_engine(settings.database_url)
    _SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False, future=True)

    from app.models import Base  # noqa: WPS433 — late import after engine ready

    Base.metadata.create_all(bind=_engine)
    _ensure_sqlite_columns(_engine, settings.database_url)


def _sqlite_unique_column_sets(conn, table: str) -> list[tuple[str, ...]]:
    unique_sets: list[tuple[str, ...]] = []
    for row in conn.execute(text(f"PRAGMA index_list({table})")).fetchall():
        # row: seq, name, unique, origin, partial
        if not row[2]:
            continue
        cols = tuple(
            info[2]
            for info in conn.execute(text(f"PRAGMA index_info({row[1]})")).fetchall()
        )
        unique_sets.append(cols)
    return unique_sets


def _ensure_heats_sport_round_fk(conn) -> None:
    """Rebuild heats so sport_round_id has a real FK (SQLite ALTER cannot add FK)."""
    table_sql = conn.execute(
        text("SELECT sql FROM sqlite_master WHERE type='table' AND name='heats'")
    ).scalar()
    if not table_sql:
        return
    # Already has FK text?
    if "REFERENCES sport_rounds" in (table_sql or ""):
        return
    # sport_rounds must exist before we can add FK
    sr = conn.execute(
        text("SELECT name FROM sqlite_master WHERE type='table' AND name='sport_rounds'")
    ).scalar()
    if not sr:
        return
    cols = {row[1] for row in conn.execute(text("PRAGMA table_info(heats)")).fetchall()}
    if "sport_round_id" not in cols:
        return

    conn.execute(text("PRAGMA foreign_keys=OFF"))
    conn.execute(
        text(
            """
            CREATE TABLE heats_sport_round_fk (
                id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                event_id INTEGER NOT NULL,
                category_id INTEGER,
                sport_round_id INTEGER,
                code VARCHAR(64) NOT NULL,
                title VARCHAR(255) NOT NULL,
                heat_number INTEGER NOT NULL,
                scheduled_at DATETIME,
                status VARCHAR(32) NOT NULL,
                notes TEXT,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(event_id) REFERENCES events (id) ON DELETE CASCADE,
                FOREIGN KEY(category_id) REFERENCES categories (id) ON DELETE SET NULL,
                FOREIGN KEY(sport_round_id) REFERENCES sport_rounds (id) ON DELETE SET NULL,
                UNIQUE (event_id, code)
            )
            """
        )
    )
    conn.execute(
        text(
            """
            INSERT INTO heats_sport_round_fk (
                id, event_id, category_id, sport_round_id, code, title, heat_number,
                scheduled_at, status, notes, created_at, updated_at
            )
            SELECT
                id, event_id, category_id, sport_round_id, code, title, heat_number,
                scheduled_at, status, notes, created_at, updated_at
            FROM heats
            """
        )
    )
    conn.execute(text("DROP TABLE heats"))
    conn.execute(text("ALTER TABLE heats_sport_round_fk RENAME TO heats"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_heats_event_id ON heats (event_id)"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_heats_category_id ON heats (category_id)"))
    conn.execute(
        text("CREATE INDEX IF NOT EXISTS ix_heats_sport_round_id ON heats (sport_round_id)")
    )
    conn.execute(text("PRAGMA foreign_keys=ON"))


def _ensure_judge_score_heat_unique(conn) -> None:
    """Rebuild SQLite unique so one athlete can have sheets in two heats.

    Safe to run on a copy/test DB. Does not drop score rows.
    """
    table_sql = conn.execute(
        text("SELECT sql FROM sqlite_master WHERE type='table' AND name='judge_scores'")
    ).scalar()
    if not table_sql:
        return
    unique_sets = _sqlite_unique_column_sets(conn, "judge_scores")
    has_heat_unique = any(
        cols == ("event_id", "heat_id", "participant_id", "judge_user_id", "attempt_no")
        or cols == ("event_id", "participant_id", "judge_user_id", "attempt_no", "heat_id")
        for cols in unique_sets
    )
    old_unique = any(
        cols == ("event_id", "participant_id", "judge_user_id", "attempt_no")
        for cols in unique_sets
    )
    if old_unique:
        conn.execute(text("PRAGMA foreign_keys=OFF"))
        conn.execute(
            text(
                """
                CREATE TABLE judge_scores_heat_uq (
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
                    FOREIGN KEY(event_id) REFERENCES events (id) ON DELETE CASCADE,
                    FOREIGN KEY(participant_id) REFERENCES participants (id) ON DELETE CASCADE,
                    FOREIGN KEY(heat_id) REFERENCES heats (id) ON DELETE SET NULL,
                    FOREIGN KEY(judge_user_id) REFERENCES users (id) ON DELETE CASCADE,
                    UNIQUE (event_id, heat_id, participant_id, judge_user_id, attempt_no),
                    UNIQUE (event_id, judge_user_id, idempotency_key)
                )
                """
            )
        )
        conn.execute(
            text(
                """
                INSERT INTO judge_scores_heat_uq (
                    id, event_id, participant_id, heat_id, judge_user_id, attempt_no,
                    engine, criteria_json, total, notes, version, idempotency_key,
                    created_at, updated_at
                )
                SELECT
                    id, event_id, participant_id, heat_id, judge_user_id, attempt_no,
                    engine, criteria_json, total, notes, version, idempotency_key,
                    created_at, updated_at
                FROM judge_scores
                """
            )
        )
        conn.execute(text("DROP TABLE judge_scores"))
        conn.execute(text("ALTER TABLE judge_scores_heat_uq RENAME TO judge_scores"))
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_judge_scores_event_id ON judge_scores (event_id)"))
        conn.execute(
            text("CREATE INDEX IF NOT EXISTS ix_judge_scores_participant_id ON judge_scores (participant_id)")
        )
        conn.execute(text("CREATE INDEX IF NOT EXISTS ix_judge_scores_heat_id ON judge_scores (heat_id)"))
        conn.execute(
            text("CREATE INDEX IF NOT EXISTS ix_judge_scores_judge_user_id ON judge_scores (judge_user_id)")
        )
        conn.execute(text("PRAGMA foreign_keys=ON"))
        has_heat_unique = True
    if has_heat_unique or not old_unique:
        conn.execute(
            text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_judge_score_sheet_heat "
                "ON judge_scores (event_id, ifnull(heat_id, 0), participant_id, judge_user_id, attempt_no)"
            )
        )


def _ensure_sqlite_columns(engine, database_url: str) -> None:
    """Best-effort ALTER for Stage-1 SQLite without Alembic."""
    if not database_url.startswith("sqlite"):
        return
    with engine.begin() as conn:
        cols = {
            row[1]
            for row in conn.execute(text("PRAGMA table_info(participants)")).fetchall()
        }
        if "user_id" not in cols:
            conn.execute(text("ALTER TABLE participants ADD COLUMN user_id INTEGER"))
        if "phone" not in cols:
            conn.execute(text("ALTER TABLE participants ADD COLUMN phone VARCHAR(32)"))
        if "has_medical_cert" not in cols:
            conn.execute(
                text("ALTER TABLE participants ADD COLUMN has_medical_cert BOOLEAN DEFAULT 0 NOT NULL")
            )
        if "medical_cert_url" not in cols:
            conn.execute(text("ALTER TABLE participants ADD COLUMN medical_cert_url VARCHAR(1024)"))
        if "name_latin" not in cols:
            conn.execute(text("ALTER TABLE participants ADD COLUMN name_latin VARCHAR(255)"))

        user_cols = {
            row[1]
            for row in conn.execute(text("PRAGMA table_info(users)")).fetchall()
        }
        if "athlete_id" not in user_cols:
            conn.execute(text("ALTER TABLE users ADD COLUMN athlete_id VARCHAR(32)"))
            conn.execute(
                text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_athlete_id ON users (athlete_id)")
            )

        judge_cols = {
            row[1]
            for row in conn.execute(text("PRAGMA table_info(judge_scores)")).fetchall()
        }
        if judge_cols:
            if "version" not in judge_cols:
                conn.execute(
                    text("ALTER TABLE judge_scores ADD COLUMN version INTEGER DEFAULT 1 NOT NULL")
                )
            if "idempotency_key" not in judge_cols:
                conn.execute(
                    text("ALTER TABLE judge_scores ADD COLUMN idempotency_key VARCHAR(128)")
                )
            conn.execute(
                text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_judge_score_idempotency "
                    "ON judge_scores (event_id, judge_user_id, idempotency_key)"
                )
            )
            _ensure_judge_score_heat_unique(conn)

        assignment_cols = {
            row[1]
            for row in conn.execute(text("PRAGMA table_info(judge_heat_assignments)")).fetchall()
        }
        if assignment_cols:
            conn.execute(
                text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_judge_heat_assignment_nullsafe "
                    "ON judge_heat_assignments (event_id, ifnull(heat_id, 0), judge_user_id)"
                )
            )

        event_cols = {
            row[1]
            for row in conn.execute(text("PRAGMA table_info(events)")).fetchall()
        }
        if event_cols:
            if "venue_id" not in event_cols:
                conn.execute(text("ALTER TABLE events ADD COLUMN venue_id VARCHAR(128)"))
                conn.execute(
                    text("CREATE INDEX IF NOT EXISTS ix_events_venue_id ON events (venue_id)")
                )
            if "calendar_event_id" not in event_cols:
                conn.execute(text("ALTER TABLE events ADD COLUMN calendar_event_id VARCHAR(255)"))
                conn.execute(
                    text(
                        "CREATE INDEX IF NOT EXISTS ix_events_calendar_event_id "
                        "ON events (calendar_event_id)"
                    )
                )
            if "competition_start_type" not in event_cols:
                conn.execute(
                    text(
                        "ALTER TABLE events ADD COLUMN competition_start_type VARCHAR(16) "
                        "NOT NULL DEFAULT 'test'"
                    )
                )

        rules_cols = {
            row[1]
            for row in conn.execute(text("PRAGMA table_info(event_rules_profiles)")).fetchall()
        }
        if rules_cols and "require_medical_cert" not in rules_cols:
            conn.execute(
                text(
                    "ALTER TABLE event_rules_profiles "
                    "ADD COLUMN require_medical_cert BOOLEAN DEFAULT 0 NOT NULL"
                )
            )

        checklist_cols = {
            row[1]
            for row in conn.execute(text("PRAGMA table_info(event_organizer_checklists)")).fetchall()
        }
        if checklist_cols:
            conn.execute(
                text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_event_organizer_checklist_import "
                    "ON event_organizer_checklists (import_id)"
                )
            )

        # CHAMP-03: Heat.sport_round_id nullable; never backfill qualification onto legacy heats.
        heat_cols = {
            row[1]
            for row in conn.execute(text("PRAGMA table_info(heats)")).fetchall()
        }
        if heat_cols and "sport_round_id" not in heat_cols:
            conn.execute(
                text("ALTER TABLE heats ADD COLUMN sport_round_id INTEGER")
            )
            conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_heats_sport_round_id "
                    "ON heats (sport_round_id)"
                )
            )
        if heat_cols:
            _ensure_heats_sport_round_fk(conn)

        # CHAMP-03.1: pack + placement on judge sheets
        judge_cols2 = {
            row[1]
            for row in conn.execute(text("PRAGMA table_info(judge_scores)")).fetchall()
        }
        if judge_cols2:
            if "rules_pack_id" not in judge_cols2:
                conn.execute(text("ALTER TABLE judge_scores ADD COLUMN rules_pack_id VARCHAR(64)"))
            if "rules_pack_version" not in judge_cols2:
                conn.execute(
                    text("ALTER TABLE judge_scores ADD COLUMN rules_pack_version VARCHAR(32)")
                )
            if "judge_placement" not in judge_cols2:
                conn.execute(text("ALTER TABLE judge_scores ADD COLUMN judge_placement INTEGER"))


def get_engine():
    if _engine is None:
        init_db()
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    if _SessionLocal is None:
        init_db()
    assert _SessionLocal is not None
    return _SessionLocal


def get_db() -> Generator[Session, None, None]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def check_db() -> bool:
    """Return True if a simple SELECT 1 succeeds."""
    try:
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def read_integration_stand_id() -> str | None:
    """Return stand_id from integration_stand_meta when present (isolated stands only)."""
    try:
        engine = get_engine()
        with engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT stand_id FROM integration_stand_meta "
                    "WHERE stand_id IS NOT NULL AND trim(stand_id) != '' "
                    "LIMIT 1"
                )
            ).fetchone()
        if not row:
            return None
        value = str(row[0]).strip()
        return value or None
    except Exception:
        return None
