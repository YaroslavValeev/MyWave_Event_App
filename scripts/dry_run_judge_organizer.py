#!/usr/bin/env python3
"""Virtual dry-run: organizer + judge day-of-start flow (local API only).

Requires API with APP_ENV=development (dev-login). Does not replace field pilot.

  python3 scripts/dry_run_judge_organizer.py --api http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request


def _req(method: str, url: str, *, token: str | None = None, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise SystemExit(f"{method} {url} -> {exc.code}: {detail}") from exc


def _login(api: str, email: str, role: str) -> str:
    payload = _req("POST", f"{api}/api/v1/auth/dev-login", body={"email": email, "role": role})
    token = payload.get("access_token")
    if not token:
        raise SystemExit(f"dev-login failed for {role}")
    return str(token)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    api = args.api.rstrip("/")

    health = _req("GET", f"{api}/health")
    print(f"health={health.get('status')} version={health.get('version')} db_ok={health.get('db_ok')}")

    stamp = str(int(time.time()))
    org = _login(api, f"dry-org-{stamp}@example.com", "organizer")
    judge = _login(api, f"dry-judge-{stamp}@example.com", "judge")
    athlete = _login(api, f"dry-ath-{stamp}@example.com", "participant")

    event = _req(
        "POST",
        f"{api}/api/v1/events",
        token=org,
        body={
            "slug": f"dry-field-{stamp}",
            "title": "Virtual field dry-run",
            "status": "registration_open",
            "city": "Казань",
        },
    )
    eid = int(event["id"])
    print(f"event_id={eid}")

    _req(
        "PUT",
        f"{api}/api/v1/events/{eid}/rules-profile",
        token=org,
        body={
            "governing_body": "FVLS",
            "sanction_body": "IWWF",
            "discipline_codes": ["wakeboard_boat"],
            "scoring_mode": "structured",
        },
    )

    app = _req(
        "POST",
        f"{api}/api/v1/events/{eid}/applications",
        token=athlete,
        body={},
    )
    pid = int(app["id"])
    _req(
        "PATCH",
        f"{api}/api/v1/events/{eid}/applications/{pid}",
        token=org,
        body={"status": "accepted"},
    )

    heat = _req(
        "POST",
        f"{api}/api/v1/events/{eid}/heats",
        token=org,
        body={"code": f"DRY-{stamp[-6:]}", "title": "Dry heat", "heat_number": 1},
    )
    hid = int(heat["id"])
    fill = _req("POST", f"{api}/api/v1/events/{eid}/heats/{hid}/start-list/fill", token=org, body={})
    entries = list(fill.get("items") or [])
    if not entries:
        _req(
            "POST",
            f"{api}/api/v1/events/{eid}/heats/{hid}/start-list",
            token=org,
            body={"participant_id": pid, "start_order": 1},
        )
        start = _req("GET", f"{api}/api/v1/events/{eid}/heats/{hid}/start-list", token=org)
        entries = list(start.get("items") or [])
    print(f"heat_id={hid} start_list={len(entries)}")
    _req(
        "POST",
        f"{api}/api/v1/events/{eid}/judge-assignments",
        token=org,
        body={"judge_email": f"dry-judge-{stamp}@example.com", "heat_id": hid},
    )

    _req("PATCH", f"{api}/api/v1/events/{eid}/status", token=org, body={"status": "live"})

    engine = _req("GET", f"{api}/api/v1/events/{eid}/scoring/engine", token=judge)
    keys = engine.get("criteria") or engine.get("criteria_keys") or ["overall"]
    if isinstance(keys, dict):
        keys = list(keys.keys())
    criteria = {str(key): 80.0 for key in keys}
    _req(
        "POST",
        f"{api}/api/v1/events/{eid}/judge-scores",
        token=judge,
        body={"participant_id": pid, "heat_id": hid, "criteria": criteria},
    )
    print(f"judge_score=ok engine={engine.get('engine')}")
    _req(
        "POST",
        f"{api}/api/v1/events/{eid}/judge-scores/aggregate",
        token=org,
        body={"participant_id": pid, "heat_id": hid, "write_result_draft": True, "place": 1},
    )
    print("aggregate=ok")

    listed = _req("GET", f"{api}/api/v1/events/{eid}/results", token=org)
    items = list(listed.get("items") or [])
    draft = next((row for row in items if int(row.get("participant_id") or 0) == pid), None)
    if draft is None:
        draft = _req(
            "POST",
            f"{api}/api/v1/events/{eid}/results",
            token=org,
            body={"participant_id": pid, "score": 80.0, "place": 1, "heat_id": hid},
        )
    rid = int(draft["id"])
    _req("PATCH", f"{api}/api/v1/events/{eid}/results/{rid}/status", token=org, body={"status": "verified"})
    _req("PATCH", f"{api}/api/v1/events/{eid}/results/{rid}/status", token=org, body={"status": "published"})
    print(f"published_result={rid}")

    board = _req("GET", f"{api}/api/v1/events/{eid}/scoreboard")
    print(f"scoreboard_entries={len(board.get('entries') or [])}")
    print("OK virtual dry-run (organizer+judge). Field pilot still required for DoD v1.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
