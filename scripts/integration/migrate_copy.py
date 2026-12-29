"""Migrate a COPY of a local stand DB. Never touches staging/production.

Safety:
- Does not inherit secrets from repo/.env (scrub + ephemeral SECRET_KEY).
- Uses a separate DATA_DIR next to the destination copy.
- Refuses unless the destination is verifiably synthetic/test (path + marker).
- Refuses to overwrite --dst without --overwrite.
"""

from __future__ import annotations

import argparse
import os
import secrets
import shutil
import sqlite3
import sys
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parents[2]
API_DIR = REPO_DIR / "services" / "api"
REPO_DATA_PATH = (REPO_DIR / "data").resolve()
DEFAULT_DB_NAME = "mywave_event.db"
MARKER_NAME = "INTEGRATION_SYNTHETIC"
MARKER_CONTENTS = "mywave-integration-synthetic"
STAND_ID_PREFIX = "stand_id="
STAND_META_TABLE = "integration_stand_meta"

# Env keys that must never come from a real checkout .env / shell for this script.
SENSITIVE_ENV_KEYS = (
    "SECRET_KEY",
    "DATABASE_URL",
    "DATA_DIR",
    "APP_ENV",
    "REDIS_URL",
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_USER",
    "SMTP_PASSWORD",
    "SMTP_FROM",
    "SMTP_USE_TLS",
    "OPENAI_API_KEY",
    "OPENAI_BASE_URL",
    "OPENAI_MODEL",
    "OPENAI_TIMEOUT_SECONDS",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
    "TELEGRAM_TOKEN",
    "TELEGRAM_API_ID",
    "TELEGRAM_API_HASH",
    "MAX_BOT_TOKEN",
    "MAX_TOKEN",
    "FVLS_CONTRACTS_BASE_URL",
    "FVLS_CONTRACTS_CLIENT_ID",
    "FVLS_CONTRACTS_CLIENT_SECRET",
)

# Strong tokens prove a stand/copy path. Bare system /tmp alone is not enough.
STAND_PATH_TOKENS = (
    "integration",
    "stand",
    "copy",
    "synthetic",
    "champ01",
    "champ02",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Copy SQLite stand DB and run init_db on the copy")
    parser.add_argument("--src", required=True, help="Source stand DB copy, not production")
    parser.add_argument("--dst", required=True, help="Destination copy path")
    parser.add_argument(
        "--data-dir",
        default="",
        help="DATA_DIR for the copy; default is <dst-dir>/data (never repo/data)",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace an existing destination copy. Without this flag an existing --dst is refused.",
    )
    return parser.parse_args()


def marker_path_for(db_path: Path) -> Path:
    return db_path.parent / MARKER_NAME


def generate_stand_id() -> str:
    return "mwstand_" + secrets.token_hex(16)


def parse_stand_id_from_marker_text(text: str) -> str | None:
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(STAND_ID_PREFIX):
            value = stripped[len(STAND_ID_PREFIX) :].strip()
            if value:
                return value
    return None


def read_stand_id_from_marker(db_path: Path) -> str | None:
    marker = marker_path_for(db_path)
    if not marker.is_file():
        return None
    try:
        text = marker.read_text(encoding="utf-8")
    except OSError:
        return None
    if MARKER_CONTENTS not in text:
        return None
    return parse_stand_id_from_marker_text(text)


def has_synthetic_marker(db_path: Path) -> bool:
    return read_stand_id_from_marker(db_path) is not None


def write_synthetic_marker(db_path: Path, stand_id: str) -> Path:
    marker = marker_path_for(db_path)
    marker.write_text(
        f"{MARKER_CONTENTS}\n{STAND_ID_PREFIX}{stand_id}\n",
        encoding="utf-8",
    )
    return marker


def write_stand_id_to_db(db_path: Path, stand_id: str) -> None:
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            f"CREATE TABLE IF NOT EXISTS {STAND_META_TABLE} ("
            "stand_id TEXT PRIMARY KEY NOT NULL, "
            "kind TEXT NOT NULL DEFAULT 'synthetic', "
            "created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        conn.execute(f"DELETE FROM {STAND_META_TABLE}")
        conn.execute(
            f"INSERT INTO {STAND_META_TABLE} (stand_id, kind) VALUES (?, 'synthetic')",
            (stand_id,),
        )
        conn.commit()
    finally:
        conn.close()


def read_stand_id_from_db(db_path: Path) -> str | None:
    conn = sqlite3.connect(db_path)
    try:
        try:
            row = conn.execute(
                f"SELECT stand_id FROM {STAND_META_TABLE} "
                "WHERE stand_id IS NOT NULL AND trim(stand_id) != '' LIMIT 1"
            ).fetchone()
        except sqlite3.Error:
            return None
        if not row:
            return None
        value = str(row[0]).strip()
        return value or None
    finally:
        conn.close()


def _segment_looks_synthetic(part: str) -> bool:
    if part in STAND_PATH_TOKENS or part in {".tmp", "integration_stand"}:
        return True
    for token in ("champ01", "champ02", "integration", "synthetic"):
        if part.startswith(f"{token}_") or part.startswith(f"{token}-"):
            return True
    if part.endswith(("_stand", "-stand")) or part.startswith(("stand_", "stand-")):
        return True
    return False


def _filename_looks_synthetic(name: str) -> bool:
    stem = Path(name).stem.lower()
    dotted = f".{stem}."
    for token in STAND_PATH_TOKENS:
        if stem == token or stem.startswith(f"{token}.") or stem.endswith(f".{token}"):
            return True
        if f".{token}." in dotted:
            return True
    return False


def path_looks_synthetic(path: Path) -> bool:
    """True for intentional stand paths; false for bare /tmp or random folders."""
    resolved = Path(path).expanduser().resolve()
    parts = [part.lower() for part in resolved.parts]
    if any(_segment_looks_synthetic(part) for part in parts):
        return True
    return _filename_looks_synthetic(resolved.name)


def is_forbidden_production_db(path: Path) -> bool:
    resolved = path.resolve()
    if resolved == (REPO_DATA_PATH / DEFAULT_DB_NAME):
        return True
    try:
        resolved.relative_to(REPO_DATA_PATH)
        return True
    except ValueError:
        pass
    lowered = str(resolved).lower().replace("\\", "/")
    forbidden_tokens = ("/staging/", "\\staging\\", "/production/", "\\production\\", "/prod/")
    return any(token in lowered for token in forbidden_tokens)


def require_synthetic_db_target(path: Path, *, role: str) -> None:
    """Refuse paths that are not clearly a synthetic/test stand copy."""
    if is_forbidden_production_db(path):
        raise SystemExit(f"refusing {role} under production/repo data path: {path}")
    if has_synthetic_marker(path) or path_looks_synthetic(path):
        return
    raise SystemExit(
        f"refusing {role} that is not verifiably synthetic/test. "
        f"Use a path under .tmp/ or *integration*/*stand*/*copy*/*champ*, or place "
        f"{MARKER_NAME} next to the DB: {path}"
    )


def require_isolated_data_dir(data_dir: Path) -> Path:
    resolved = data_dir.expanduser().resolve()
    if resolved == REPO_DATA_PATH:
        raise SystemExit(f"refusing DATA_DIR equal to repo data directory: {resolved}")
    try:
        resolved.relative_to(REPO_DATA_PATH)
        raise SystemExit(f"refusing DATA_DIR under repo data directory: {resolved}")
    except ValueError:
        pass
    if not path_looks_synthetic(resolved) and not has_synthetic_marker(resolved):
        # Allow data dir next to a marked/synthetic dst parent even if name is plain "data"
        parent_ok = path_looks_synthetic(resolved.parent) or has_synthetic_marker(resolved.parent)
        if not parent_ok:
            raise SystemExit(
                "refusing DATA_DIR outside a synthetic stand path "
                f"(expected .tmp/ or *integration*/*stand*/*copy*/*champ*): {resolved}"
            )
    return resolved


def scrub_sensitive_environ() -> None:
    """Drop inherited secrets so Settings cannot pick them up from shell or .env."""
    for key in SENSITIVE_ENV_KEYS:
        os.environ.pop(key, None)


def apply_ephemeral_test_env(*, database_url: str, data_dir: Path, secret_key: str) -> None:
    """Force a clean integration env; overrides any leftover shell/.env values."""
    scrub_sensitive_environ()
    os.environ["APP_ENV"] = "test"
    os.environ["DATABASE_URL"] = database_url
    os.environ["DATA_DIR"] = str(data_dir)
    os.environ["SECRET_KEY"] = secret_key
    # Neutralize adapter credentials even if pydantic still opens .env for other keys.
    os.environ["SMTP_HOST"] = ""
    os.environ["SMTP_USER"] = ""
    os.environ["SMTP_PASSWORD"] = ""
    os.environ["SMTP_FROM"] = ""
    os.environ["OPENAI_API_KEY"] = ""
    os.environ["REDIS_URL"] = ""
    os.environ["FVLS_CONTRACTS_BASE_URL"] = ""
    os.environ["FVLS_CONTRACTS_CLIENT_ID"] = ""
    os.environ["FVLS_CONTRACTS_CLIENT_SECRET"] = ""
    os.environ["ENABLE_EVENT_REPORT_LLM"] = "0"
    os.environ["ENABLE_EVENT_REPORT_STT"] = "0"
    os.environ["ENABLE_FVLS_CONTRACTS"] = "0"
    os.environ["ENABLE_FVLS_MEDIA"] = "0"
    os.environ["ENABLE_FVLS_PROFILE"] = "0"
    os.environ["ENABLE_FVLS_FINANCE"] = "0"


def generate_test_secret() -> str:
    return secrets.token_urlsafe(48)


def main() -> int:
    args = parse_args()
    src = Path(args.src).expanduser().resolve()
    dst = Path(args.dst).expanduser().resolve()
    if not src.is_file():
        print(f"source copy missing: {src}", file=sys.stderr)
        return 1
    if src == dst:
        print("refusing to migrate the source file in place", file=sys.stderr)
        return 1
    if dst.exists() and dst.is_dir():
        print(f"destination is a directory, refusing: {dst}", file=sys.stderr)
        return 1
    if dst.exists() and not args.overwrite:
        print(
            f"destination exists, refusing to overwrite without --overwrite: {dst}",
            file=sys.stderr,
        )
        return 1

    try:
        require_synthetic_db_target(src, role="source")
        require_synthetic_db_target(dst, role="destination")
    except SystemExit as exc:
        print(str(exc), file=sys.stderr)
        return 1

    data_dir = (
        Path(args.data_dir).expanduser().resolve()
        if args.data_dir
        else (dst.parent / "data").resolve()
    )
    try:
        data_dir = require_isolated_data_dir(data_dir)
    except SystemExit as exc:
        print(str(exc), file=sys.stderr)
        return 1

    dst.parent.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    stand_id = generate_stand_id()
    write_synthetic_marker(dst, stand_id)

    secret_key = generate_test_secret()
    apply_ephemeral_test_env(
        database_url=f"sqlite:///{dst.as_posix()}",
        data_dir=data_dir,
        secret_key=secret_key,
    )

    sys.path.insert(0, str(API_DIR))
    from app.config import get_settings
    from app.db import init_db

    get_settings.cache_clear()
    settings = get_settings()
    if settings.secret_key != secret_key:
        print("refusing: SECRET_KEY was not isolated from inherited env", file=sys.stderr)
        return 1
    if settings.openai_api_key or settings.smtp_password or settings.fvls_contracts_client_secret:
        print("refusing: adapter secrets leaked into settings from .env", file=sys.stderr)
        return 1
    if Path(settings.data_dir).resolve() != data_dir:
        print(f"refusing: DATA_DIR not isolated ({settings.data_dir})", file=sys.stderr)
        return 1

    init_db(settings)
    write_stand_id_to_db(dst, stand_id)
    db_stand_id = read_stand_id_from_db(dst)
    if db_stand_id != stand_id:
        print("refusing: failed to persist stand_id into DB copy", file=sys.stderr)
        return 1

    conn = sqlite3.connect(dst)
    try:
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        needed = {
            "event_organizer_checklists",
            "event_organizer_checklist_items",
            "checklist_import_sessions",
            "judge_heat_assignments",
            "judge_scores",
            STAND_META_TABLE,
        }
        missing = sorted(needed - tables)
        unique_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='judge_scores'"
        ).fetchone()
        score_count = conn.execute("SELECT count(*) FROM judge_scores").fetchone()[0]
        print(f"copy={dst}")
        print(f"data_dir={data_dir}")
        print(f"marker={marker_path_for(dst)}")
        print(f"stand_id={stand_id}")
        print("secret=ephemeral-random-not-printed")
        print(f"missing_tables={missing}")
        print(f"judge_scores_count={score_count}")
        print(f"judge_scores_sql={unique_sql[0] if unique_sql else None}")
        return 1 if missing else 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
