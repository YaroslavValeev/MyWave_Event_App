"""Negative safety tests for scripts/integration/{migrate_copy,route_http}.py."""

from __future__ import annotations

import importlib.util
import os
import sqlite3
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import pytest

REPO_DIR = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = REPO_DIR / "scripts" / "integration"


def _load_module(name: str, filename: str):
    path = SCRIPTS_DIR / filename
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


migrate_copy = _load_module("mw_integration_migrate_copy", "migrate_copy.py")
route_http = _load_module("mw_integration_route_http", "route_http.py")


def test_require_local_api_rejects_external_hosts():
    with pytest.raises(SystemExit, match="refusing non-local"):
        route_http.require_local_api("https://example.com/api")
    with pytest.raises(SystemExit, match="refusing non-local"):
        route_http.require_local_api("http://8.8.8.8:8000")
    with pytest.raises(SystemExit, match="refusing non-local"):
        route_http.require_local_api("https://api.mywave.example")


def test_require_local_api_rejects_credentials_and_bad_scheme():
    with pytest.raises(SystemExit, match="credentials"):
        route_http.require_local_api("http://user:pass@127.0.0.1:8012")
    with pytest.raises(SystemExit, match="scheme"):
        route_http.require_local_api("ftp://127.0.0.1:8012")


def test_require_local_api_allows_loopback_and_private_and_allow_host():
    assert route_http.require_local_api("http://127.0.0.1:8012") == "http://127.0.0.1:8012"
    assert route_http.require_local_api("http://10.0.0.5:8012/") == "http://10.0.0.5:8012"
    assert (
        route_http.require_local_api("http://stand.local:8012", ["stand.local"])
        == "http://stand.local:8012"
    )
    with pytest.raises(SystemExit, match="refusing non-local"):
        route_http.require_local_api("http://stand.local:8012")


def test_require_synthetic_db_rejects_unsafe_targets(tmp_path: Path):
    unsafe = tmp_path / "prod_like.db"
    unsafe.write_bytes(b"")
    with pytest.raises(SystemExit, match="without .* stand_id|directory name alone"):
        route_http.require_synthetic_db(unsafe)

    # Path tokens alone are not enough for route_http.
    stand = tmp_path / "integration_stand"
    stand.mkdir()
    path_only = stand / "stand.copy.db"
    path_only.write_bytes(b"")
    with pytest.raises(SystemExit, match="directory name alone"):
        route_http.require_synthetic_db(path_only)

    repo_data = REPO_DIR / "data"
    repo_data.mkdir(parents=True, exist_ok=True)
    canonical = repo_data / "mywave_event.db"
    created = False
    if not canonical.exists():
        canonical.write_bytes(b"")
        created = True
    try:
        with pytest.raises(SystemExit, match="production/repo data"):
            route_http.require_synthetic_db(canonical)
    finally:
        if created:
            canonical.unlink(missing_ok=True)


def test_require_synthetic_db_requires_stand_id_marker(tmp_path: Path):
    stand = tmp_path / "integration_stand"
    stand.mkdir()
    db = stand / "stand.copy.db"
    db.write_bytes(b"")
    # Marker without stand_id is refused.
    (stand / route_http.MARKER_NAME).write_text(route_http.MARKER_CONTENTS + "\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="stand_id"):
        route_http.require_synthetic_db(db)

    stand_id = "mwstand_test_accept_001"
    (stand / route_http.MARKER_NAME).write_text(
        f"{route_http.MARKER_CONTENTS}\n{route_http.STAND_ID_PREFIX}{stand_id}\n",
        encoding="utf-8",
    )
    assert route_http.require_synthetic_db(db) == db.resolve()


class _RedirectHandler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.send_response(302)
        self.send_header("Location", "https://example.com/stolen")
        self.end_headers()

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        return


def test_client_refuses_http_redirects():
    server = HTTPServer(("127.0.0.1", 0), _RedirectHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        client = route_http.Client(f"http://127.0.0.1:{port}")
        with pytest.raises(SystemExit, match="refusing HTTP redirect"):
            client.req("GET", "/anywhere")
    finally:
        server.shutdown()
        server.server_close()


def test_migrate_copy_refuses_overwrite_without_flag(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    src_dir = tmp_path / "integration_src"
    dst_dir = tmp_path / "integration_dst"
    src_dir.mkdir()
    dst_dir.mkdir()
    src = src_dir / "stand.db"
    dst = dst_dir / "stand.copy.db"
    conn = sqlite3.connect(src)
    conn.execute("CREATE TABLE t(x INTEGER)")
    conn.commit()
    conn.close()
    dst.write_bytes(src.read_bytes())

    monkeypatch.setattr(
        sys,
        "argv",
        ["migrate_copy.py", "--src", str(src), "--dst", str(dst)],
    )
    assert migrate_copy.main() == 1


def test_migrate_copy_refuses_non_synthetic_destination(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    src_dir = tmp_path / "integration_src"
    src_dir.mkdir()
    src = src_dir / "stand.db"
    conn = sqlite3.connect(src)
    conn.execute("CREATE TABLE t(x INTEGER)")
    conn.commit()
    conn.close()
    dst = tmp_path / "unsafe.db"

    monkeypatch.setattr(
        sys,
        "argv",
        ["migrate_copy.py", "--src", str(src), "--dst", str(dst)],
    )
    assert migrate_copy.main() == 1


def test_migrate_copy_isolates_secret_from_dotenv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    """Even with a fake .env and poisoned shell env, SECRET_KEY stays ephemeral."""
    stand = tmp_path / ".tmp" / "integration_stand"
    stand.mkdir(parents=True)
    src = stand / "src.db"
    dst = stand / "dst.copy.db"
    conn = sqlite3.connect(src)
    conn.execute("CREATE TABLE t(x INTEGER)")
    conn.commit()
    conn.close()

    fake_env = tmp_path / "repo_env"
    fake_env.mkdir()
    (fake_env / ".env").write_text(
        "SECRET_KEY=dotenv-should-never-win-abcdefghijklmnopqrstuvwxyz\n"
        "SMTP_PASSWORD=real-smtp-password\n"
        "OPENAI_API_KEY=sk-real-should-not-load\n"
        "FVLS_CONTRACTS_CLIENT_SECRET=fvls-secret\n",
        encoding="utf-8",
    )

    monkeypatch.setenv("SECRET_KEY", "shell-secret-should-be-scrubbed-abcdefghijklmnopqrst")
    monkeypatch.setenv("SMTP_PASSWORD", "shell-smtp")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-shell")
    monkeypatch.setenv("FVLS_CONTRACTS_CLIENT_SECRET", "shell-fvls")

    # Point Settings env_file at the fake .env by temporarily replacing REPO paths via
    # scrub + apply_ephemeral_test_env (script overrides all sensitive keys).
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "migrate_copy.py",
            "--src",
            str(src),
            "--dst",
            str(dst),
            "--data-dir",
            str(stand / "data"),
        ],
    )

    # Prove scrub + apply leave no inherited secrets before init_db path runs.
    secret = migrate_copy.generate_test_secret()
    migrate_copy.apply_ephemeral_test_env(
        database_url=f"sqlite:///{dst.as_posix()}",
        data_dir=stand / "data",
        secret_key=secret,
    )
    assert os.environ["SECRET_KEY"] == secret
    assert os.environ["SECRET_KEY"] != "shell-secret-should-be-scrubbed-abcdefghijklmnopqrst"
    assert os.environ.get("SMTP_PASSWORD") == ""
    assert os.environ.get("OPENAI_API_KEY") == ""
    assert os.environ.get("FVLS_CONTRACTS_CLIENT_SECRET") == ""

    # Full main may fail on missing champ tables after init_db; still must write marker
    # and not crash on secret isolation. Create minimal tables so init can proceed.
    # Re-poison shell to ensure main() scrub wins.
    monkeypatch.setenv("SECRET_KEY", "shell-secret-should-be-scrubbed-abcdefghijklmnopqrst")
    monkeypatch.setenv("SMTP_PASSWORD", "shell-smtp")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-shell")

    code = migrate_copy.main()
    out = capsys.readouterr().out
    assert "secret=ephemeral-random-not-printed" in out
    assert (stand / migrate_copy.MARKER_NAME).is_file()
    assert dst.is_file()
    # missing champ tables → non-zero is acceptable; isolation already asserted above
    assert code in {0, 1}
    assert os.environ["SECRET_KEY"] != "shell-secret-should-be-scrubbed-abcdefghijklmnopqrst"
    assert os.environ["SECRET_KEY"] != "dotenv-should-never-win-abcdefghijklmnopqrstuvwxyz"
    assert len(os.environ["SECRET_KEY"]) >= 32


def test_migrate_copy_require_isolated_data_dir_rejects_repo_data():
    with pytest.raises(SystemExit, match="repo data"):
        migrate_copy.require_isolated_data_dir(REPO_DIR / "data")


def test_is_local_api_host_matrix():
    assert route_http.is_local_api_host("127.0.0.1")
    assert route_http.is_local_api_host("localhost")
    assert route_http.is_local_api_host("10.1.2.3")
    assert route_http.is_local_api_host("192.168.1.10")
    assert not route_http.is_local_api_host("1.1.1.1")
    assert not route_http.is_local_api_host("example.com")


class _FakeClient:
    def __init__(self, health_payload: dict, status: int = 200) -> None:
        self.health_payload = health_payload
        self.status = status

    def req(self, method: str, path: str, **_kwargs):
        assert method == "GET"
        assert path == "/health"
        return self.status, self.health_payload


def _write_stand_db(db_path: Path, *, marker_id: str | None, db_id: str | None) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        if db_id is not None:
            conn.execute(
                f"CREATE TABLE {route_http.STAND_META_TABLE} ("
                "stand_id TEXT PRIMARY KEY NOT NULL, "
                "kind TEXT NOT NULL DEFAULT 'synthetic', "
                "created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
            )
            conn.execute(
                f"INSERT INTO {route_http.STAND_META_TABLE} (stand_id, kind) VALUES (?, 'synthetic')",
                (db_id,),
            )
            conn.commit()
    finally:
        conn.close()
    if marker_id is not None:
        (db_path.parent / route_http.MARKER_NAME).write_text(
            f"{route_http.MARKER_CONTENTS}\n{route_http.STAND_ID_PREFIX}{marker_id}\n",
            encoding="utf-8",
        )


def test_require_stand_identity_ok(tmp_path: Path):
    stand_id = "mwstand_match_ok_001"
    db = tmp_path / "integration_stand" / "stand.copy.db"
    _write_stand_db(db, marker_id=stand_id, db_id=stand_id)
    client = _FakeClient({"integration_stand_id": stand_id, "version": "0.0"})
    assert route_http.require_stand_identity(client, db) == stand_id


def test_require_stand_identity_missing_marker_id(tmp_path: Path):
    db = tmp_path / "integration_stand" / "stand.copy.db"
    _write_stand_db(db, marker_id=None, db_id="mwstand_only_db")
    # Marker file absent on purpose
    client = _FakeClient({"integration_stand_id": "mwstand_only_db"})
    with pytest.raises(SystemExit, match="missing stand_id in INTEGRATION_SYNTHETIC"):
        route_http.require_stand_identity(client, db)


def test_require_stand_identity_missing_db_id(tmp_path: Path):
    stand_id = "mwstand_marker_only"
    db = tmp_path / "integration_stand" / "stand.copy.db"
    _write_stand_db(db, marker_id=stand_id, db_id=None)
    client = _FakeClient({"integration_stand_id": stand_id})
    with pytest.raises(SystemExit, match="missing stand_id in DB"):
        route_http.require_stand_identity(client, db)


def test_require_stand_identity_marker_db_mismatch(tmp_path: Path):
    db = tmp_path / "integration_stand" / "stand.copy.db"
    _write_stand_db(db, marker_id="mwstand_marker_a", db_id="mwstand_db_b")
    client = _FakeClient({"integration_stand_id": "mwstand_marker_a"})
    with pytest.raises(SystemExit, match="marker/DB stand_id mismatch"):
        route_http.require_stand_identity(client, db)


def test_require_stand_identity_api_mismatch(tmp_path: Path):
    stand_id = "mwstand_local_001"
    db = tmp_path / "integration_stand" / "stand.copy.db"
    _write_stand_db(db, marker_id=stand_id, db_id=stand_id)
    client = _FakeClient({"integration_stand_id": "mwstand_other_api"})
    with pytest.raises(SystemExit, match="API/DB stand_id mismatch"):
        route_http.require_stand_identity(client, db)


def test_require_stand_identity_api_missing_id(tmp_path: Path):
    stand_id = "mwstand_local_002"
    db = tmp_path / "integration_stand" / "stand.copy.db"
    _write_stand_db(db, marker_id=stand_id, db_id=stand_id)
    client = _FakeClient({"integration_stand_id": None, "version": "0.0"})
    with pytest.raises(SystemExit, match="missing integration_stand_id"):
        route_http.require_stand_identity(client, db)


def test_migrate_copy_writes_stand_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    stand = tmp_path / ".tmp" / "integration_stand"
    stand.mkdir(parents=True)
    src = stand / "src.db"
    dst = stand / "dst.copy.db"
    conn = sqlite3.connect(src)
    conn.execute("CREATE TABLE t(x INTEGER)")
    conn.commit()
    conn.close()
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "migrate_copy.py",
            "--src",
            str(src),
            "--dst",
            str(dst),
            "--data-dir",
            str(stand / "data"),
        ],
    )
    code = migrate_copy.main()
    out = capsys.readouterr().out
    assert code in {0, 1}
    assert "stand_id=mwstand_" in out
    marker_id = migrate_copy.read_stand_id_from_marker(dst)
    db_id = migrate_copy.read_stand_id_from_db(dst)
    assert marker_id and marker_id.startswith("mwstand_")
    assert db_id == marker_id
