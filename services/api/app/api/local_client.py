"""Loopback detection for local-only test auth helpers."""

from __future__ import annotations

from fastapi import Request

_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost", "testclient"}


def normalize_client_host(host: str | None) -> str:
    text = (host or "").strip().lower()
    if text.startswith("::ffff:"):
        text = text[7:]
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1]
    return text


def request_client_host(request: Request) -> str:
    if request.client is None:
        return ""
    return normalize_client_host(request.client.host)


def is_loopback_request(request: Request) -> bool:
    """True only for the local machine or pytest TestClient.

    Do not trust X-Forwarded-For: the stand API binds on LAN and must not
    treat a forwarded header as loopback.
    """
    return request_client_host(request) in _LOOPBACK_HOSTS
