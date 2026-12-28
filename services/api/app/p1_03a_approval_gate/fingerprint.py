"""SHA-256 helpers and canonical JSON for P1-03a fingerprints."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any


FINGERPRINT_FIELDS = (
    "approval_id",
    "tenant_id",
    "organization_id",
    "event_id",
    "action_type",
    "target_object_ref",
    "target_object_version",
    "artifact_sha256",
    "payload_sha256",
    "legal_profile_id",
    "legal_profile_version",
    "authority_basis_id",
    "expires_at",
    "initiator_principal_id",
    "assigned_approver_principal_id",
)


def sha256_hex(data: bytes | str) -> str:
    if isinstance(data, str):
        raw = data.encode("utf-8")
    else:
        raw = data
    return hashlib.sha256(raw).hexdigest()


def canonical_json(payload: Any) -> str:
    """Deterministic JSON: sorted keys, compact separators, UTF-8."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sha256_canonical(payload: Any) -> str:
    return sha256_hex(canonical_json(payload))


def canonical_expires_at(value: datetime | str) -> str:
    """Canonical ISO-8601 UTC with microseconds and trailing Z."""
    if isinstance(value, str):
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
        value = parsed
    if value.tzinfo is None:
        aware = value.replace(tzinfo=timezone.utc)
    else:
        aware = value.astimezone(timezone.utc)
    utc_naive = aware.replace(tzinfo=None)
    return utc_naive.strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z"


def decision_fingerprint_payload(record: dict[str, Any]) -> dict[str, Any]:
    missing = [name for name in FINGERPRINT_FIELDS if name not in record]
    if missing:
        raise ValueError(f"fingerprint missing fields: {missing}")
    payload = {name: record[name] for name in FINGERPRINT_FIELDS}
    payload["expires_at"] = canonical_expires_at(payload["expires_at"])
    return payload


def compute_decision_fingerprint(record: dict[str, Any]) -> str:
    return sha256_canonical(decision_fingerprint_payload(record))
