"""Simple mail delivery: SMTP if configured, otherwise local outbox."""

from __future__ import annotations

import smtplib
import socket
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage

from app.config import Settings

_SMTP_TIMEOUT = 12.0


def _dial_socket(host: str, port: int, timeout: float) -> socket.socket:
    """Open TCP preferring IPv4 (VPS often has AAAA but no IPv6 route)."""
    errors: list[str] = []
    for family in (socket.AF_INET, socket.AF_INET6):
        try:
            addrinfos = socket.getaddrinfo(host, port, family, socket.SOCK_STREAM)
        except socket.gaierror as exc:
            errors.append(f"{family.name}: {exc}")
            continue
        for _family, _type, _proto, _canon, sockaddr in addrinfos:
            ip = sockaddr[0]
            try:
                return socket.create_connection((ip, port), timeout=timeout)
            except OSError as exc:
                errors.append(f"{ip}:{port}: {exc}")
    raise OSError(
        f"SMTP unreachable {host}:{port} (tried IPv4 then IPv6): " + "; ".join(errors)
    )


def _connect_smtp(
    host: str,
    port: int,
    timeout: float,
    *,
    implicit_tls: bool = False,
) -> smtplib.SMTP:
    """Open SMTP; keep logical hostname for TLS certificate checks."""
    raw = _dial_socket(host, port, timeout)
    smtp: smtplib.SMTP
    try:
        if implicit_tls:
            context = ssl.create_default_context()
            tls_sock = context.wrap_socket(raw, server_hostname=host)
            smtp = smtplib.SMTP(timeout=timeout)
            smtp.sock = tls_sock
            smtp.file = tls_sock.makefile("rb")
            smtp._host = host  # noqa: SLF001
            code, msg = smtp.getreply()
            if code != 220:
                raise smtplib.SMTPConnectError(code, msg)
            smtp.ehlo()
            return smtp
        smtp = smtplib.SMTP(timeout=timeout)
        smtp.sock = raw
        smtp.file = raw.makefile("rb")
        smtp._host = host  # noqa: SLF001 — required for starttls server_hostname
        code, msg = smtp.getreply()
        if code != 220:
            raise smtplib.SMTPConnectError(code, msg)
        smtp.ehlo()
        return smtp
    except Exception:
        try:
            raw.close()
        except OSError:
            pass
        raise


def _smtp_attempts(settings: Settings) -> list[tuple[int, bool]]:
    """Configured port first; Gmail-style 587 also tries implicit TLS 465."""
    port = int(settings.smtp_port)
    implicit = port == 465
    attempts = [(port, implicit)]
    if port == 587:
        attempts.append((465, True))
    return attempts


def _deliver_smtp(settings: Settings, message: EmailMessage) -> None:
    errors: list[str] = []
    for port, implicit in _smtp_attempts(settings):
        smtp: smtplib.SMTP | None = None
        try:
            smtp = _connect_smtp(
                settings.smtp_host or "",
                port,
                _SMTP_TIMEOUT,
                implicit_tls=implicit,
            )
            if not implicit and settings.smtp_use_tls:
                smtp.starttls()
                smtp.ehlo()
            if settings.smtp_user and settings.smtp_password:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(message)
            try:
                smtp.quit()
            except Exception:  # noqa: BLE001
                smtp.close()
            return
        except Exception as exc:  # noqa: BLE001 — collect and try next port
            errors.append(f"{port}: {exc}")
            if smtp is not None:
                try:
                    smtp.close()
                except Exception:  # noqa: BLE001
                    pass
    raise OSError("SMTP delivery failed: " + "; ".join(errors))


def send_email(
    *,
    settings: Settings,
    to_email: str,
    subject: str,
    body: str,
) -> dict:
    """Send email or write to data/mail_outbox. Never logs secrets."""
    outbox = settings.data_dir / "mail_outbox"
    outbox.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    safe_to = to_email.replace("@", "_at_")
    path = outbox / f"{stamp}_{safe_to}.txt"
    payload = (
        f"To: {to_email}\n"
        f"From: {settings.smtp_from or settings.smtp_user or 'noreply@mywave.local'}\n"
        f"Subject: {subject}\n"
        f"Date: {datetime.now(timezone.utc).isoformat()}\n\n"
        f"{body}\n"
    )
    path.write_text(payload, encoding="utf-8")

    delivered = False
    error: str | None = None
    if settings.smtp_host and settings.smtp_from:
        try:
            message = EmailMessage()
            message["Subject"] = subject
            message["From"] = settings.smtp_from
            message["To"] = to_email
            message.set_content(body)
            _deliver_smtp(settings, message)
            delivered = True
        except Exception as exc:  # noqa: BLE001 — surface mail errors without crashing request
            error = str(exc)
            (outbox / f"{stamp}_ERROR.txt").write_text(error, encoding="utf-8")

    return {
        "delivered_smtp": delivered,
        "outbox_path": str(path),
        "error": error,
    }
