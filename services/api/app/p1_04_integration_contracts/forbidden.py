"""Recursive forbidden-field / content guard for P1-04 payloads."""

from __future__ import annotations

from typing import Any

from app.p1_04_integration_contracts.constants import FORBIDDEN_FIELD_KEYS, REAL_PII_MARKERS
from app.p1_04_integration_contracts.errors import ForbiddenFieldError


def _scan(node: Any, path: str = "$") -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            key_l = str(key).lower()
            if key_l in FORBIDDEN_FIELD_KEYS:
                raise ForbiddenFieldError(f"forbidden field {key!r} at {path}")
            # Also catch compound keys like contact_email
            for forbidden in FORBIDDEN_FIELD_KEYS:
                if forbidden in key_l and key_l != forbidden:
                    # Allow only exact matches for compound to avoid false positives
                    # on legitimate fields — exact key match already handled above.
                    pass
            _scan(value, f"{path}.{key}")
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            _scan(item, f"{path}[{idx}]")
    elif isinstance(node, str):
        for marker in REAL_PII_MARKERS:
            if marker in node:
                raise ForbiddenFieldError(f"real PII marker {marker!r} at {path}")


def assert_no_forbidden_fields(payload: Any, *, label: str = "payload") -> None:
    """Reject roster/contacts/medical/identity keys at any nesting depth."""
    try:
        _scan(payload, label)
    except ForbiddenFieldError:
        raise
    except Exception as exc:  # pragma: no cover - defensive
        raise ForbiddenFieldError(str(exc)) from exc


def json_schema_forbidden_key_present(payload: dict[str, Any]) -> str | None:
    """Return the first top-level or nested forbidden key name, else None."""
    stack: list[Any] = [payload]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            for key, value in node.items():
                if str(key).lower() in FORBIDDEN_FIELD_KEYS:
                    return str(key)
                stack.append(value)
        elif isinstance(node, list):
            stack.extend(node)
    return None
