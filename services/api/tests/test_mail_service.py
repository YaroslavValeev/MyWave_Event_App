"""Mail outbox + SMTP IPv4 preference."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from app.config import Settings
from app.services.mail_service import _connect_smtp, send_email


def test_send_email_writes_outbox_without_smtp(tmp_path: Path):
    settings = Settings(
        APP_ENV="test",
        SECRET_KEY="test-secret-key-not-for-production-32",
        DATA_DIR=str(tmp_path),
    )
    result = send_email(
        settings=settings,
        to_email="athlete@example.com",
        subject="OTP",
        body="code=123456",
    )
    assert result["delivered_smtp"] is False
    assert result["error"] is None
    outbox = tmp_path / "mail_outbox"
    files = list(outbox.glob("*_athlete_at_example.com.txt"))
    assert len(files) == 1
    assert "code=123456" in files[0].read_text(encoding="utf-8")


def test_connect_smtp_tries_ipv4_before_ipv6():
    ipv6 = (10, 1, 6, "", ("2a00::1", 587, 0, 0))
    ipv4 = (2, 1, 6, "", ("142.250.0.1", 587))
    order: list[int] = []

    def fake_getaddrinfo(host, port, family, type):
        order.append(family)
        if family == 2:  # AF_INET
            return [ipv4]
        return [ipv6]

    mock_smtp = MagicMock()
    with (
        patch("app.services.mail_service.socket.getaddrinfo", side_effect=fake_getaddrinfo),
        patch("app.services.mail_service.smtplib.SMTP", return_value=mock_smtp),
    ):
        session = _connect_smtp("smtp.gmail.com", 587, timeout=5)

    assert order[0] == 2  # AF_INET first
    mock_smtp.connect.assert_called_once_with("142.250.0.1", 587)
    assert session._host == "smtp.gmail.com"


def test_smtp_failure_still_keeps_outbox_and_error_file(tmp_path: Path):
    settings = Settings(
        APP_ENV="test",
        SECRET_KEY="test-secret-key-not-for-production-32",
        DATA_DIR=str(tmp_path),
        SMTP_HOST="smtp.gmail.com",
        SMTP_FROM="noreply@example.com",
        SMTP_PORT=587,
    )
    with patch(
        "app.services.mail_service._connect_smtp",
        side_effect=OSError(101, "Network is unreachable"),
    ):
        result = send_email(
            settings=settings,
            to_email="owner@example.com",
            subject="OTP",
            body="code=999111",
        )
    assert result["delivered_smtp"] is False
    assert "Network is unreachable" in (result["error"] or "")
    outbox = tmp_path / "mail_outbox"
    assert list(outbox.glob("*_owner_at_example.com.txt"))
    assert list(outbox.glob("*_ERROR.txt"))
