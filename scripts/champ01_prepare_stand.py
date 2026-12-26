#!/usr/bin/env python3
"""Prepare isolated CHAMP-01 acceptance event. Synthetic names only. No production."""

from __future__ import annotations

import argparse
import json
import os
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path

API_ROOT = Path(__file__).resolve().parents[1] / "services" / "api"
sys.path.insert(0, str(API_ROOT))
_SSL_CONTEXT: ssl.SSLContext | None = None


def _req(method: str, url: str, *, token: str | None = None, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30, context=_SSL_CONTEXT) as resp:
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


def _attach_phones() -> None:
    from app.config import get_settings
    from app.db import init_db
    from app.models.user import User
    from sqlalchemy import select

    settings = get_settings()
    init_db(settings)
    import app.db as db_module

    assert db_module._SessionLocal is not None
    phones = {
        "champ01-org@example.com": "+79001000001",
        "champ01-judge1@example.com": "+79001000002",
        "champ01-judge2@example.com": "+79001000003",
    }
    session = db_module._SessionLocal()
    try:
        for email, phone in phones.items():
            user = session.scalar(select(User).where(User.email == email))
            if user is None:
                continue
            user.phone = phone
            user.status = "active"
            session.add(user)
        session.commit()
    finally:
        session.close()


def _insert_categories(event_id: int) -> dict[str, int]:
    from app.config import get_settings
    from app.db import init_db
    from app.models.category import Category
    from app.models.participant import Participant
    from sqlalchemy import select

    settings = get_settings()
    init_db(settings)
    import app.db as db_module

    session = db_module._SessionLocal()
    ids: dict[str, int] = {}
    try:
        for code, title in (("OPEN-A", "Открытая A, синтетика"), ("OPEN-B", "Открытая B, синтетика")):
            row = session.scalar(
                select(Category).where(Category.event_id == event_id, Category.code == code)
            )
            if row is None:
                row = Category(
                    event_id=event_id,
                    code=code,
                    title=title,
                    discipline="wakesurf_boat",
                    notes="CHAMP-01 synthetic",
                )
                session.add(row)
                session.flush()
            ids[code] = int(row.id)
        session.commit()
        return ids
    finally:
        session.close()


def _rename_participants(names: dict[int, str]) -> None:
    from app.config import get_settings
    from app.db import init_db
    from app.models.participant import Participant

    settings = get_settings()
    init_db(settings)
    import app.db as db_module

    session = db_module._SessionLocal()
    try:
        for pid, name in names.items():
            row = session.get(Participant, pid)
            if row is None:
                continue
            row.full_name = name
            session.add(row)
        session.commit()
    finally:
        session.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default="http://127.0.0.1:8010")
    parser.add_argument("--web", default="http://127.0.0.1:3000")
    parser.add_argument("--ca", default="", help="Local stand CA PEM for HTTPS seed")
    args = parser.parse_args()
    api = args.api.rstrip("/")
    global _SSL_CONTEXT
    if args.ca:
        _SSL_CONTEXT = ssl.create_default_context(cafile=args.ca)
    elif api.startswith("https://"):
        raise SystemExit("HTTPS seed requires --ca with the local stand CA.")

    health = _req("GET", f"{api}/health")
    print(f"health={health.get('status')} version={health.get('version')}")

    org = _login(api, "champ01-org@example.com", "organizer")
    judge1 = _login(api, "champ01-judge1@example.com", "judge")
    _login(api, "champ01-judge2@example.com", "judge")
    _attach_phones()

    event = _req(
        "POST",
        f"{api}/api/v1/events",
        token=org,
        body={
            "slug": "champ01-accept",
            "title": "CHAMP-01 приёмка, синтетика",
            "status": "registration_open",
            "city": "Тестовый стенд",
            "description": "Закрытый приёмочный контур. Вымышленные участники, без ПДн.",
        },
    )
    eid = int(event["id"])
    _req(
        "PUT",
        f"{api}/api/v1/events/{eid}/rules-profile",
        token=org,
        body={
            "governing_body": "FVLS",
            "sanction_body": "WSWS",
            "discipline_codes": ["wakesurf_boat"],
            "scoring_mode": "structured",
        },
    )
    cats = _insert_categories(eid)

    athletes = [
        ("champ01-a1@example.com", "Синтетик Альфа", "OPEN-A"),
        ("champ01-a2@example.com", "Синтетик Браво", "OPEN-A"),
        ("champ01-a3@example.com", "Синтетик Чарли", "OPEN-A"),
        ("champ01-b1@example.com", "Синтетик Дельта", "OPEN-B"),
        ("champ01-b2@example.com", "Синтетик Эхо", "OPEN-B"),
        ("champ01-b3@example.com", "Синтетик Фокстрот", "OPEN-B"),
    ]
    pids: dict[str, list[int]] = {"OPEN-A": [], "OPEN-B": []}
    for email, name, cat in athletes:
        token = _login(api, email, "participant")
        app = _req(
            "POST",
            f"{api}/api/v1/events/{eid}/applications",
            token=token,
            body={"category_id": cats[cat]},
        )
        pid = int(app["id"])
        _req(
            "PATCH",
            f"{api}/api/v1/events/{eid}/applications/{pid}",
            token=org,
            body={"status": "accepted"},
        )
        pids[cat].append(pid)

    _rename_participants(
        {
            pids["OPEN-A"][0]: "Синтетик Альфа",
            pids["OPEN-A"][1]: "Синтетик Браво",
            pids["OPEN-A"][2]: "Синтетик Чарли",
            pids["OPEN-B"][0]: "Синтетик Дельта",
            pids["OPEN-B"][1]: "Синтетик Эхо",
            pids["OPEN-B"][2]: "Синтетик Фокстрот",
        }
    )

    heats = []
    for number, (code, title, cat) in enumerate(
        (("A1", "Заезд A1", "OPEN-A"), ("B1", "Заезд B1", "OPEN-B")),
        start=1,
    ):
        heat = _req(
            "POST",
            f"{api}/api/v1/events/{eid}/heats",
            token=org,
            body={
                "code": code,
                "title": title,
                "heat_number": number,
                "category_id": cats[cat],
            },
        )
        hid = int(heat["id"])
        heats.append(hid)
        for order, pid in enumerate(pids[cat], start=1):
            _req(
                "POST",
                f"{api}/api/v1/events/{eid}/heats/{hid}/start-list",
                token=org,
                body={"participant_id": pid, "start_order": order, "bib_number": str(10 + order)},
            )
        for email in ("champ01-judge1@example.com", "champ01-judge2@example.com"):
            _req(
                "POST",
                f"{api}/api/v1/events/{eid}/judge-assignments",
                token=org,
                body={"judge_email": email, "heat_id": hid},
            )

    _req("PATCH", f"{api}/api/v1/events/{eid}/status", token=org, body={"status": "live"})
    engine = _req("GET", f"{api}/api/v1/events/{eid}/scoring/engine", token=judge1)
    print(f"event_id={eid}")
    print(f"judge_url={args.web.rstrip('/')}/events/{eid}/judge")
    print(f"event_url={args.web.rstrip('/')}/events/{eid}")
    print(f"heats={heats}")
    print(f"engine={engine.get('engine')} pack={engine.get('rules_pack')}")
    print("phones: organizer +79001000001; judge1 +79001000002; judge2 +79001000003")
    print("OTP: локальный mail_outbox стенда, не боевая почта.")
    return 0


if __name__ == "__main__":
    if not os.environ.get("DATABASE_URL"):
        print("Set DATABASE_URL to the isolated acceptance DB before seeding.", file=sys.stderr)
    sys.exit(main())
