"""Walk Site import → Event ID → heats/judges/scores → protocol vs scoreboard.

Safety:
- Targets exactly one isolated local stand (loopback/private LAN, or --allow-host).
- Does not follow HTTP redirects (blocks open-redirect / host switching).
- Requires INTEGRATION_SYNTHETIC marker with stand_id (directory name alone is not enough).
- Before the first POST, proves API and --db share the same stand_id.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import sqlite3
import ssl
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

CRITERIA = {
    "difficulty": 80,
    "risk": 70,
    "intensity": 75,
    "variety": 65,
    "execution": 85,
}
CRITERIA_H2 = {**CRITERIA, "execution": 40, "difficulty": 40}
DEFAULT_ALLOWED_HOSTS = {"localhost", "127.0.0.1", "::1"}
MARKER_NAME = "INTEGRATION_SYNTHETIC"
MARKER_CONTENTS = "mywave-integration-synthetic"
STAND_ID_PREFIX = "stand_id="
STAND_META_TABLE = "integration_stand_meta"
STAND_PATH_TOKENS = (
    "integration",
    "stand",
    "copy",
    "synthetic",
    "champ01",
    "champ02",
)
REPO_DIR = Path(__file__).resolve().parents[2]
REPO_DATA_PATH = (REPO_DIR / "data").resolve()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Local integration HTTP route on a stand copy")
    parser.add_argument("--api", required=True, help="API origin, e.g. http://127.0.0.1:8012")
    parser.add_argument("--db", required=True, help="SQLite copy used by that API")
    parser.add_argument("--ca", default="", help="Optional local CA for HTTPS stand")
    parser.add_argument(
        "--allow-host",
        action="append",
        default=[],
        help="Extra allowed API hostname or IP. Default allowlist is loopback and private LAN addresses.",
    )
    return parser.parse_args()


def is_local_api_host(host: str) -> bool:
    lowered = host.strip().lower().rstrip(".")
    if lowered in DEFAULT_ALLOWED_HOSTS:
        return True
    try:
        ip = ipaddress.ip_address(lowered)
    except ValueError:
        return False
    return bool(ip.is_loopback or ip.is_private or ip.is_link_local)


def require_local_api(api: str, extra_hosts: list[str] | None = None) -> str:
    parsed = urlparse(api)
    if parsed.scheme not in {"http", "https"}:
        raise SystemExit(f"refusing API URL with scheme {parsed.scheme!r}: {api}")
    if parsed.username or parsed.password:
        raise SystemExit(f"refusing API URL with credentials: {api}")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise SystemExit(f"refusing API URL without host: {api}")
    allowed_extra = {
        item.strip().lower().rstrip(".") for item in (extra_hosts or []) if item.strip()
    }
    if host not in allowed_extra and not is_local_api_host(host):
        raise SystemExit(
            "refusing non-local API URL; use loopback/private LAN or --allow-host: "
            f"{api}"
        )
    return api.rstrip("/")


def parse_stand_id_from_marker_text(text: str) -> str | None:
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(STAND_ID_PREFIX):
            value = stripped[len(STAND_ID_PREFIX) :].strip()
            if value:
                return value
    return None


def read_stand_id_from_marker(db_path: Path) -> str | None:
    marker = db_path.parent / MARKER_NAME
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
    try:
        resolved.relative_to(REPO_DATA_PATH)
        return True
    except ValueError:
        pass
    lowered = str(resolved).lower().replace("\\", "/")
    forbidden_tokens = ("/staging/", "\\staging\\", "/production/", "\\production\\", "/prod/")
    return any(token in lowered for token in forbidden_tokens)


def require_synthetic_db(db_path: Path) -> Path:
    """Require a marker with stand_id — directory name alone is not enough."""
    resolved = db_path.expanduser().resolve()
    if is_forbidden_production_db(resolved):
        raise SystemExit(f"refusing production/repo data DB: {resolved}")
    stand_id = read_stand_id_from_marker(resolved)
    if not stand_id:
        raise SystemExit(
            f"refusing DB without {MARKER_NAME} stand_id "
            f"(directory name alone is not enough): {resolved}"
        )
    return resolved


def require_stand_identity(client: "Client", db_path: Path) -> str:
    """Prove API and local DB copy belong to the same isolated stand before POSTs."""
    marker_id = read_stand_id_from_marker(db_path)
    if not marker_id:
        raise SystemExit(f"refusing: missing stand_id in {MARKER_NAME}")
    db_id = read_stand_id_from_db(db_path)
    if not db_id:
        raise SystemExit(f"refusing: missing stand_id in DB table {STAND_META_TABLE}")
    if marker_id != db_id:
        raise SystemExit(
            f"refusing: marker/DB stand_id mismatch: marker={marker_id} db={db_id}"
        )

    status, health = client.req("GET", "/health")
    if status != 200:
        raise SystemExit(f"health -> {status}: {health}")
    api_id = health.get("integration_stand_id")
    if not api_id or not str(api_id).strip():
        raise SystemExit("refusing: API /health missing integration_stand_id")
    api_id = str(api_id).strip()
    if api_id != marker_id:
        raise SystemExit(
            f"refusing: API/DB stand_id mismatch: api={api_id} stand={marker_id}"
        )
    return marker_id


class RejectRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Never follow redirects — keeps the client on one isolated stand origin."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        raise urllib.error.HTTPError(
            req.full_url,
            code,
            f"refusing HTTP redirect to {newurl}",
            headers,
            fp,
        )


def build_opener(ca: str = "") -> urllib.request.OpenerDirector:
    handlers: list[urllib.request.BaseHandler] = [RejectRedirectHandler()]
    if ca:
        ctx = ssl.create_default_context(cafile=ca)
        handlers.append(urllib.request.HTTPSHandler(context=ctx))
    return urllib.request.build_opener(*handlers)


class Client:
    def __init__(self, api: str, ca: str = "", *, opener: urllib.request.OpenerDirector | None = None) -> None:
        self.api = api.rstrip("/")
        self.opener = opener or build_opener(ca)

    def req(self, method: str, path: str, *, token: str | None = None, body: dict | None = None, extra_headers: dict | None = None):
        data = None if body is None else json.dumps(body).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if extra_headers:
            headers.update(extra_headers)
        request = urllib.request.Request(self.api + path, data=data, headers=headers, method=method)
        try:
            with self.opener.open(request, timeout=30) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace") if exc.fp is not None else ""
            # Redirect refusals are hard failures — do not treat as API payload.
            if 300 <= exc.code < 400 and "refusing HTTP redirect" in str(exc.reason):
                raise SystemExit(f"refusing HTTP redirect from {self.api}{path}: {exc.reason}") from exc
            try:
                payload = json.loads(detail) if detail else {}
            except json.JSONDecodeError:
                payload = {"raw": detail}
            return exc.code, payload


def login(client: Client, email: str, role: str) -> str:
    status, payload = client.req("POST", "/api/v1/auth/dev-login", body={"email": email, "role": role})
    if status != 200:
        raise SystemExit(f"dev-login {email} -> {status}: {payload}")
    return str(payload["access_token"])


def expect(status: int, payload: dict, wanted: int, label: str) -> dict:
    if status != wanted:
        raise SystemExit(f"{label} -> {status}: {payload}")
    return payload


def accept_athlete(client: Client, db_path: Path, org: str, event_id: int, email: str) -> int:
    athlete = login(client, email, "participant")
    applied = expect(
        *client.req(
            "POST",
            f"/api/v1/events/{event_id}/applications",
            token=athlete,
            body={"category_id": None},
        ),
        201,
        f"apply {email}",
    )
    pid = int(applied["id"])
    expect(
        *client.req(
            "PATCH",
            f"/api/v1/events/{event_id}/applications/{pid}",
            token=org,
            body={"status": "accepted"},
        ),
        200,
        f"accept {email}",
    )
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "UPDATE participants SET birth_year=1998, has_medical_cert=1 WHERE id=?",
            (pid,),
        )
        conn.commit()
    finally:
        conn.close()
    eligibility = expect(
        *client.req(
            "POST",
            f"/api/v1/events/{event_id}/participants/{pid}/eligibility",
            token=org,
        ),
        200,
        f"eligibility {email}",
    )
    if eligibility.get("allowed") is not True:
        raise SystemExit(f"eligibility not allowed for {email}: {eligibility}")
    return pid


def main() -> int:
    args = parse_args()
    try:
        db_path = require_synthetic_db(Path(args.db))
    except SystemExit as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if not db_path.is_file():
        print(f"db copy missing: {db_path}", file=sys.stderr)
        return 1
    try:
        api = require_local_api(args.api, args.allow_host)
    except SystemExit as exc:
        print(str(exc), file=sys.stderr)
        return 1
    client = Client(api, args.ca)
    stamp = str(int(time.time()))

    try:
        stand_id = require_stand_identity(client, db_path)
    except SystemExit as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"stand_id={stand_id}")
    print("stand_identity=ok")

    created = expect(
        *client.req(
            "POST",
            "/api/v1/checklist-imports",
            body={
                "template_id": "organizer-checklist",
                "template_version": "2026.12.1",
                "idempotency_key": f"site-126-http-{stamp}",
                "wished_item_ids": ["judge-1-1", "aqua-2-1"],
                "source": "site_checklist",
            },
        ),
        201,
        "import",
    )
    import_id = created["import_id"]
    org = login(client, f"integration-http-org-{stamp}@example.com", "organizer")
    consumed = expect(
        *client.req("POST", f"/api/v1/checklist-imports/{import_id}/consume", token=org),
        200,
        "consume",
    )
    event_id = consumed["event_id"]
    print(f"event_id={event_id}")

    checklist = expect(
        *client.req("GET", f"/api/v1/events/{event_id}/organizer-checklist", token=org),
        200,
        "checklist",
    )
    aqua = next(item for item in checklist["items"] if item["item_id"] == "aqua-2-1")
    expect(
        *client.req(
            "PATCH",
            f"/api/v1/events/{event_id}/organizer-checklist/{aqua['id']}",
            token=org,
            body={"status": "in_progress", "comment": "Галочка организатора после импорта"},
        ),
        200,
        "tick",
    )

    reused_import = expect(
        *client.req(
            "POST",
            "/api/v1/checklist-imports",
            body={
                "template_id": "organizer-checklist",
                "template_version": "2026.12.1",
                "idempotency_key": f"site-126-http-{stamp}",
                "wished_item_ids": ["judge-1-1"],
                "source": "site_checklist",
            },
        ),
        201,
        "reimport",
    )
    if reused_import["import_id"] != import_id:
        raise SystemExit("reimport created another import_id")
    reconsumed = expect(
        *client.req("POST", f"/api/v1/checklist-imports/{import_id}/consume", token=org),
        200,
        "reconsume",
    )
    if reconsumed["event_id"] != event_id or reconsumed.get("reused") is not True:
        raise SystemExit(f"reimport lost Event ID: {reconsumed}")
    after = expect(
        *client.req("GET", f"/api/v1/events/{event_id}/organizer-checklist", token=org),
        200,
        "checklist after reimport",
    )
    aqua_after = next(item for item in after["items"] if item["item_id"] == "aqua-2-1")
    if aqua_after["status"] != "in_progress":
        raise SystemExit(f"tick lost after reimport: {aqua_after}")
    print("reimport_kept_ticks=1")

    expect(
        *client.req(
            "PUT",
            f"/api/v1/events/{event_id}/rules-profile",
            token=org,
            body={
                "governing_body": "FVLS",
                "sanction_body": "IWWF",
                "discipline_codes": ["wakesurf_boat"],
                "scoring_mode": "structured",
            },
        ),
        200,
        "rules",
    )
    expect(
        *client.req(
            "PATCH",
            f"/api/v1/events/{event_id}/status",
            token=org,
            body={"status": "registration_open"},
        ),
        200,
        "registration_open",
    )

    athlete_a = accept_athlete(client, db_path, org, event_id, f"integration-http-a-{stamp}@example.com")
    athlete_b = accept_athlete(client, db_path, org, event_id, f"integration-http-b-{stamp}@example.com")
    athlete_c = accept_athlete(client, db_path, org, event_id, f"integration-http-c-{stamp}@example.com")

    expect(
        *client.req(
            "PATCH",
            f"/api/v1/events/{event_id}/status",
            token=org,
            body={"status": "live"},
        ),
        200,
        "live",
    )
    heat1 = expect(
        *client.req(
            "POST",
            f"/api/v1/events/{event_id}/heats",
            token=org,
            body={"code": "H1", "title": "Heat 1", "heat_number": 1},
        ),
        201,
        "heat1",
    )
    heat2 = expect(
        *client.req(
            "POST",
            f"/api/v1/events/{event_id}/heats",
            token=org,
            body={"code": "H2", "title": "Heat 2", "heat_number": 2},
        ),
        201,
        "heat2",
    )
    heat1_id = heat1["id"]
    heat2_id = heat2["id"]

    def add_start(heat_id: int, pid: int, order: int, bib: str) -> dict:
        return expect(
            *client.req(
                "POST",
                f"/api/v1/events/{event_id}/heats/{heat_id}/start-list",
                token=org,
                body={"participant_id": pid, "start_order": order, "bib_number": bib},
            ),
            201,
            f"start {pid}",
        )

    add_start(heat1_id, athlete_a, 1, "11")
    dns_entry = add_start(heat1_id, athlete_b, 2, "12")
    add_start(heat2_id, athlete_a, 1, "21")
    dnf_entry = add_start(heat2_id, athlete_c, 2, "22")
    expect(
        *client.req(
            "PATCH",
            f"/api/v1/events/{event_id}/heats/{heat1_id}/start-list/{dns_entry['id']}/status",
            token=org,
            body={"status": "dns"},
        ),
        200,
        "dns",
    )
    expect(
        *client.req(
            "PATCH",
            f"/api/v1/events/{event_id}/heats/{heat2_id}/start-list/{dnf_entry['id']}/status",
            token=org,
            body={"status": "dnf"},
        ),
        200,
        "dnf",
    )

    judge1 = login(client, f"integration-http-j1-{stamp}@example.com", "judge")
    judge2 = login(client, f"integration-http-j2-{stamp}@example.com", "judge")
    stranger = login(client, f"integration-http-jout-{stamp}@example.com", "judge")
    for token in (judge1, judge2):
        me = expect(*client.req("GET", "/api/v1/me", token=token), 200, "me")
        for heat_id in (heat1_id, heat2_id):
            expect(
                *client.req(
                    "POST",
                    f"/api/v1/events/{event_id}/judge-assignments",
                    token=org,
                    body={"judge_user_id": me["id"], "heat_id": heat_id},
                ),
                201,
                "assign",
            )

    denied_status, denied = client.req(
        "POST",
        f"/api/v1/events/{event_id}/judge-scores",
        token=stranger,
        body={
            "participant_id": athlete_a,
            "heat_id": heat1_id,
            "attempt_no": 1,
            "criteria": CRITERIA,
        },
    )
    if denied_status != 403:
        raise SystemExit(f"unassigned judge expected 403, got {denied_status}: {denied}")
    print("unassigned_judge=403")

    first = expect(
        *client.req(
            "POST",
            f"/api/v1/events/{event_id}/judge-scores",
            token=judge1,
            extra_headers={"Idempotency-Key": f"site126-offline-{stamp}"},
            body={
                "participant_id": athlete_a,
                "heat_id": heat1_id,
                "attempt_no": 1,
                "criteria": CRITERIA,
            },
        ),
        201,
        "score first",
    )
    replay_status, replay = client.req(
        "POST",
        f"/api/v1/events/{event_id}/judge-scores",
        token=judge1,
        extra_headers={"Idempotency-Key": f"site126-offline-{stamp}"},
        body={
            "participant_id": athlete_a,
            "heat_id": heat1_id,
            "attempt_no": 1,
            "criteria": CRITERIA,
        },
    )
    if replay_status not in {200, 201} or replay.get("id") != first["id"]:
        raise SystemExit(f"replay mismatch: {replay_status} {replay}")
    conflict_status, conflict = client.req(
        "POST",
        f"/api/v1/events/{event_id}/judge-scores",
        token=judge1,
        extra_headers={"Idempotency-Key": f"site126-offline-{stamp}"},
        body={
            "participant_id": athlete_a,
            "heat_id": heat1_id,
            "attempt_no": 1,
            "criteria": {**CRITERIA, "execution": 10},
        },
    )
    if conflict_status != 409:
        raise SystemExit(f"same key different scores expected 409, got {conflict_status}: {conflict}")
    print("offline_sync_one_sheet=1 conflict=409")

    expect(
        *client.req(
            "POST",
            f"/api/v1/events/{event_id}/judge-scores",
            token=judge2,
            body={
                "participant_id": athlete_a,
                "heat_id": heat1_id,
                "attempt_no": 1,
                "criteria": CRITERIA,
            },
        ),
        201,
        "judge2 h1",
    )
    expect(
        *client.req(
            "POST",
            f"/api/v1/events/{event_id}/judge-scores",
            token=judge1,
            body={
                "participant_id": athlete_a,
                "heat_id": heat2_id,
                "attempt_no": 1,
                "criteria": CRITERIA_H2,
            },
        ),
        201,
        "judge1 h2",
    )
    expect(
        *client.req(
            "POST",
            f"/api/v1/events/{event_id}/judge-scores",
            token=judge2,
            body={
                "participant_id": athlete_a,
                "heat_id": heat2_id,
                "attempt_no": 1,
                "criteria": CRITERIA_H2,
            },
        ),
        201,
        "judge2 h2",
    )
    expect(
        *client.req(
            "POST",
            f"/api/v1/events/{event_id}/judge-scores",
            token=judge1,
            body={
                "participant_id": athlete_a,
                "heat_id": heat1_id,
                "attempt_no": 2,
                "criteria": CRITERIA,
            },
        ),
        201,
        "attempt 2",
    )

    listed_j2 = expect(
        *client.req(
            "GET",
            f"/api/v1/events/{event_id}/judge-scores?heat_id={heat1_id}&participant_id={athlete_a}",
            token=judge2,
        ),
        200,
        "judge2 list",
    )
    if listed_j2["total"] != 1:
        raise SystemExit(f"judge switch leaked sheets: {listed_j2}")
    print("user_switch_isolated=1")

    agg_h1 = expect(
        *client.req(
            "POST",
            f"/api/v1/events/{event_id}/judge-scores/aggregate",
            token=org,
            body={
                "participant_id": athlete_a,
                "heat_id": heat1_id,
                "attempt_no": 1,
                "write_result_draft": True,
            },
        ),
        200,
        "agg h1",
    )
    agg_h2 = expect(
        *client.req(
            "POST",
            f"/api/v1/events/{event_id}/judge-scores/aggregate",
            token=org,
            body={
                "participant_id": athlete_a,
                "heat_id": heat2_id,
                "attempt_no": 1,
                "write_result_draft": True,
            },
        ),
        200,
        "agg h2",
    )
    if agg_h1["panel_score"] == agg_h2["panel_score"]:
        raise SystemExit("H1/H2 aggregation mixed scores")
    print(f"agg_h1={agg_h1['panel_score']} agg_h2={agg_h2['panel_score']}")

    protocol = expect(
        *client.req("GET", f"/api/v1/events/{event_id}/official-protocol", token=org),
        200,
        "protocol",
    )
    board = expect(
        *client.req(
            "GET",
            f"/api/v1/events/{event_id}/scoreboard?include_unofficial=true",
            token=org,
        ),
        200,
        "scoreboard",
    )
    board_by_result = {row["result_id"]: row for row in board["entries"] if row["result_id"] > 0}
    for result in protocol["results"]:
        matched = board_by_result.get(result["id"])
        if matched is None:
            raise SystemExit(f"scoreboard missing result {result['id']}")
        if matched["score"] != result["score"] or matched["status"] != result["status"]:
            raise SystemExit(f"protocol/scoreboard mismatch: {result} vs {matched}")
    flags = {row["participant_id"]: row.get("run_flag") for row in board["entries"] if row.get("run_flag")}
    if flags.get(athlete_b) != "DNS" or flags.get(athlete_c) != "DNF":
        raise SystemExit(f"DNS/DNF flags missing: {flags}")
    print(f"EVENT_ID={event_id}")
    print("ROUTE_PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
