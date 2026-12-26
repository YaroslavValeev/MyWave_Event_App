"""Migrate a COPY of a local stand DB. Never touches staging/production."""

from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
API_DIR = REPO_ROOT / "services" / "api"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Copy SQLite stand DB and run init_db on the copy")
    parser.add_argument("--src", required=True, help="Source stand DB copy, not production")
    parser.add_argument("--dst", required=True, help="Destination copy path")
    parser.add_argument(
        "--data-dir",
        default="",
        help="DATA_DIR for the copy; default is <dst-dir>/data",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace an existing destination copy. Without this flag an existing --dst is refused.",
    )
    return parser.parse_args()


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

    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    data_dir = Path(args.data_dir).expanduser().resolve() if args.data_dir else dst.parent / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    os.environ["APP_ENV"] = "development"
    os.environ["DATABASE_URL"] = f"sqlite:///{dst.as_posix()}"
    os.environ["DATA_DIR"] = str(data_dir)
    os.environ["SECRET_KEY"] = "integration-local-copy-not-for-production"

    sys.path.insert(0, str(API_DIR))
    from app.config import get_settings
    from app.db import init_db

    get_settings.cache_clear()
    init_db(get_settings())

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
        }
        missing = sorted(needed - tables)
        unique_sql = conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='judge_scores'"
        ).fetchone()
        score_count = conn.execute("SELECT count(*) FROM judge_scores").fetchone()[0]
        print(f"copy={dst}")
        print(f"missing_tables={missing}")
        print(f"judge_scores_count={score_count}")
        print(f"judge_scores_sql={unique_sql[0] if unique_sql else None}")
        return 1 if missing else 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
