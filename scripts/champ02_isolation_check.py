#!/usr/bin/env python3
"""Prove CHAMP-02 stand isolation. Does not print OTP, tokens or SECRET_KEY."""

from __future__ import annotations

import argparse
import ipaddress
import json
import sqlite3
import ssl
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


SYNTHETIC_NAMES = {
    "Синтетик Альфа",
    "Синтетик Браво",
    "Синтетик Чарли",
    "Синтетик Дельта",
    "Синтетик Эхо",
    "Синтетик Фокстрот",
}
SYNTHETIC_PHONES = {"+79001000001", "+79001000002", "+79001000003"}


def _req(method: str, url: str, *, ctx: ssl.SSLContext, body: dict | None = None) -> tuple[int, dict]:
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=20, context=ctx) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            payload = {"raw": raw}
        return exc.code, payload


def _cert_info(cert_path: Path) -> dict:
    decoded = ssl._ssl._test_decode_cert(str(cert_path))
    not_after = decoded.get("notAfter")
    expires = datetime.strptime(not_after, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=timezone.utc)
    return {
        "notAfter": not_after,
        "expires_iso": expires.isoformat(),
        "expired": expires <= datetime.now(timezone.utc),
        "subject": decoded.get("subject"),
        "issuer": decoded.get("issuer"),
        "san": decoded.get("subjectAltName"),
    }


def _listen_addrs(port: int) -> list[str]:
    completed = subprocess.run(
        ["powershell", "-NoProfile", "-Command", f"(Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue).LocalAddress"],
        capture_output=True,
        text=True,
        check=False,
    )
    return [line.strip() for line in completed.stdout.splitlines() if line.strip()]


def _external_connections(pid: int) -> list[str]:
    completed = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            (
                f"Get-NetTCPConnection -OwningProcess {pid} -ErrorAction SilentlyContinue | "
                "Where-Object { $_.RemoteAddress -and $_.RemoteAddress -notin @('0.0.0.0','127.0.0.1','::','::1') } | "
                "ForEach-Object { $_.RemoteAddress + ':' + $_.RemotePort + ':' + $_.State }"
            ),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    rows = []
    for line in completed.stdout.splitlines():
        text = line.strip()
        if not text:
            continue
        host = text.split(":", 1)[0]
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            rows.append(text)
            continue
        if ip.is_loopback or ip.is_private or ip.is_link_local:
            continue
        rows.append(text)
    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stand-dir", required=True)
    parser.add_argument("--api", required=True)
    parser.add_argument("--lan-api", required=True)
    parser.add_argument("--api-pid", type=int, required=True)
    parser.add_argument("--api-port", type=int, required=True)
    args = parser.parse_args()

    stand = Path(args.stand_dir)
    db_path = stand / "champ02.db"
    ca_path = stand / "certs" / "ca-cert.pem"
    server_cert = stand / "certs" / "server-cert.pem"
    outbox = stand / "data" / "mail_outbox"
    failures: list[str] = []

    if not db_path.is_file():
        failures.append(f"missing db {db_path}")
    if "champ01_stand" in str(stand).replace("/", "\\"):
        failures.append("stand dir must not be the previous champ01_stand")

    ctx = ssl.create_default_context(cafile=str(ca_path))
    health_status, health = _req("GET", f"{args.api.rstrip('/')}/health", ctx=ctx)
    if health_status != 200:
        failures.append(f"health {health_status}")

    # HTTPS verification must stay on: request without the stand CA should fail.
    bare = ssl.create_default_context()
    try:
        urllib.request.urlopen(f"{args.api.rstrip('/')}/health", timeout=10, context=bare).read()
        failures.append("HTTPS verification was skipped or system already trusts stand CA as public")
    except Exception:
        pass

    cert = _cert_info(server_cert)
    if cert["expired"]:
        failures.append("server certificate expired")

    lan_login_status, lan_login = _req(
        "POST",
        f"{args.lan_api.rstrip('/')}/api/v1/auth/dev-login",
        ctx=ctx,
        body={"email": "champ01-org@example.com", "role": "organizer"},
    )
    if lan_login_status != 403 or (lan_login.get("error") or {}).get("code") != "dev_login_loopback_only":
        failures.append(f"LAN dev-login not blocked: {lan_login_status} {lan_login}")

    loop_login_status, loop_login = _req(
        "POST",
        f"{args.api.rstrip('/')}/api/v1/auth/dev-login",
        ctx=ctx,
        body={"email": "champ01-org@example.com", "role": "organizer"},
    )
    if loop_login_status != 200:
        failures.append(f"loopback seed login failed: {loop_login_status}")

    otp_status, otp_body = _req(
        "POST",
        f"{args.lan_api.rstrip('/')}/api/v1/auth/phone/request-otp",
        ctx=ctx,
        body={"phone": "+79001000001"},
    )
    if otp_status != 200:
        failures.append(f"LAN OTP request failed: {otp_status}")
    if otp_body.get("dev_otp"):
        failures.append("LAN OTP response leaked dev_otp")

    outbox_files = sorted(outbox.glob("*.txt")) if outbox.is_dir() else []
    error_files = [p.name for p in outbox_files if p.name.endswith("_ERROR.txt")]
    if not outbox_files:
        failures.append("local mail_outbox is empty after OTP request")
    if error_files:
        failures.append(f"mail_outbox SMTP errors: {error_files}")

    names: list[str] = []
    phones: list[str] = []
    emails: list[str] = []
    if db_path.is_file():
        con = sqlite3.connect(str(db_path))
        try:
            names = [row[0] for row in con.execute("SELECT full_name FROM participants").fetchall()]
            phones = [row[0] for row in con.execute("SELECT phone FROM users WHERE phone IS NOT NULL").fetchall()]
            emails = [row[0] for row in con.execute("SELECT email FROM users").fetchall()]
        finally:
            con.close()
    unexpected_names = [name for name in names if name not in SYNTHETIC_NAMES]
    unexpected_phones = [phone for phone in phones if phone not in SYNTHETIC_PHONES]
    unexpected_emails = [email for email in emails if not str(email).endswith("@example.com")]
    if unexpected_names:
        failures.append(f"non-synthetic participant names: {unexpected_names}")
    if unexpected_phones:
        failures.append(f"non-synthetic phones: {unexpected_phones}")
    if unexpected_emails:
        failures.append(f"non-synthetic emails: {unexpected_emails}")
    if set(names) != SYNTHETIC_NAMES:
        failures.append(f"synthetic participant set mismatch: {names}")

    listen = _listen_addrs(args.api_port)
    external = _external_connections(args.api_pid)

    report = {
        "health": health,
        "cert": cert,
        "https_verify": "required",
        "lan_dev_login": lan_login_status,
        "lan_otp_dev_otp_present": bool(otp_body.get("dev_otp")),
        "outbox_files": len(outbox_files),
        "participants": names,
        "phones": phones,
        "emails_example_only": not unexpected_emails,
        "listen": listen,
        "external_tcp": external,
        "failures": failures,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if failures or external else 0


if __name__ == "__main__":
    sys.exit(main())
