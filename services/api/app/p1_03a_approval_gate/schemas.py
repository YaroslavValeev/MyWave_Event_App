"""Pydantic models for P1-03a ApprovalRequest + Decision (JSON Schema parity)."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.p1_03a_approval_gate.constants import (
    ALLOWED_ACTION_TYPES,
    ALLOWED_APPROVAL_IDS,
    ALLOWED_AUTHORITY_BASIS_IDS,
    ALLOWED_DECISION_MODES,
    ALLOWED_DECISIONS,
    ALLOWED_EVENT_IDS,
    ALLOWED_LEGAL_PROFILE_IDS,
    ALLOWED_ORG_IDS,
    ALLOWED_PRINCIPAL_IDS,
    ALLOWED_REASON_CODES,
    ALLOWED_ROLES,
    ALLOWED_TARGET_REFS,
    ALLOWED_TENANT_IDS,
    APPROVAL_STATES,
    DECISION_MODE_SIMULATED,
    IDEMPOTENCY_KEY_PATTERN,
    REAL_PII_MARKERS,
    SHA256_HEX_LEN,
    STATE_WAIT_OWNER,
    STRICT_ID_MAX_LEN,
    SYNTHETIC_MARKER,
)

StrictId = Annotated[str, Field(min_length=1, max_length=STRICT_ID_MAX_LEN)]
Sha256Hex = Annotated[str, Field(min_length=SHA256_HEX_LEN, max_length=SHA256_HEX_LEN)]

ApprovalState = Literal["WAIT_OWNER", "APPROVED", "REWORK", "REJECTED", "EXPIRED"]
DecisionValue = Literal["APPROVED", "REWORK", "REJECTED", "EXPIRED"]
DecisionMode = Literal["SIMULATED"]
ActionType = Literal["SYNTHETIC_TRAINING_ARTIFACT_GENERATE"]
PrincipalRole = Literal["SYNTHETIC_OWNER", "SYNTHETIC_AGENT", "SYNTHETIC_VIEWER"]

_STRICT_ID_RE = re.compile(r"^\S(.*\S)?$")
_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
_IDEMPOTENCY_RE = re.compile(IDEMPOTENCY_KEY_PATTERN)
_ARTIFACT_ID_RE = re.compile(r"^p1-03a-artifact-p1-03a-approval-[ab]-001$")


def is_valid_strict_id(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, str):
        return False
    if len(value) < 1 or len(value) > STRICT_ID_MAX_LEN:
        return False
    return _STRICT_ID_RE.fullmatch(value) is not None


def is_valid_sha256_hex(value: Any) -> bool:
    return isinstance(value, str) and _SHA256_RE.fullmatch(value) is not None


def _require_strict_id(value: Any, field_name: str) -> str:
    if not is_valid_strict_id(value):
        raise ValueError(
            f"{field_name} must be a non-empty string <= {STRICT_ID_MAX_LEN} "
            "without leading/trailing/only whitespace (string-only)"
        )
    return value


def _assert_allowlisted(value: str, allowed: frozenset[str], field: str) -> str:
    if value not in allowed:
        raise ValueError(f"{field}={value!r} not in synthetic allowlist")
    return value


def _ensure_aware_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def assert_no_real_pii(*values: object) -> None:
    for value in values:
        text = str(value)
        for marker in REAL_PII_MARKERS:
            if marker in text:
                raise ValueError(f"real PII marker {marker} forbidden")


class ServerScope(BaseModel):
    """Server-derived principal scope — never taken from free-form client text."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    principal_id: StrictId
    role: PrincipalRole
    tenant_id: StrictId
    organization_id: StrictId
    event_id: StrictId
    m02_issuer: StrictId
    m02_tenant_id: StrictId
    m02_organization_local_id: StrictId
    m02_actor_local_id: StrictId

    @field_validator(
        "principal_id",
        "tenant_id",
        "organization_id",
        "event_id",
        "m02_issuer",
        "m02_tenant_id",
        "m02_organization_local_id",
        "m02_actor_local_id",
        mode="before",
    )
    @classmethod
    def _strict(cls, v: Any, info) -> str:  # type: ignore[no-untyped-def]
        return _require_strict_id(v, info.field_name)

    @field_validator("principal_id")
    @classmethod
    def _principal(cls, v: str) -> str:
        return _assert_allowlisted(v, ALLOWED_PRINCIPAL_IDS, "principal_id")

    @field_validator("role")
    @classmethod
    def _role(cls, v: str) -> str:
        return _assert_allowlisted(v, ALLOWED_ROLES, "role")

    @field_validator("tenant_id")
    @classmethod
    def _tenant(cls, v: str) -> str:
        return _assert_allowlisted(v, ALLOWED_TENANT_IDS, "tenant_id")

    @field_validator("organization_id")
    @classmethod
    def _org(cls, v: str) -> str:
        return _assert_allowlisted(v, ALLOWED_ORG_IDS, "organization_id")

    @field_validator("event_id")
    @classmethod
    def _event(cls, v: str) -> str:
        return _assert_allowlisted(v, ALLOWED_EVENT_IDS, "event_id")


class ApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_id: StrictId
    tenant_id: StrictId
    organization_id: StrictId
    event_id: StrictId
    action_type: ActionType
    target_object_ref: StrictId
    target_object_version: StrictId
    artifact_sha256: Sha256Hex
    payload_sha256: Sha256Hex
    legal_profile_id: StrictId
    legal_profile_version: int = Field(..., ge=1)
    authority_basis_id: StrictId
    expires_at: datetime
    initiator_principal_id: StrictId
    assigned_approver_principal_id: StrictId
    status: ApprovalState = STATE_WAIT_OWNER
    consumed: bool = False
    executed: bool = False
    revoked: bool = False
    synthetic_marker: Literal["SYNTHETIC"] = SYNTHETIC_MARKER
    is_synthetic: Literal[True] = True

    @field_validator(
        "approval_id",
        "tenant_id",
        "organization_id",
        "event_id",
        "target_object_ref",
        "target_object_version",
        "legal_profile_id",
        "authority_basis_id",
        "initiator_principal_id",
        "assigned_approver_principal_id",
        mode="before",
    )
    @classmethod
    def _strict(cls, v: Any, info) -> str:  # type: ignore[no-untyped-def]
        return _require_strict_id(v, info.field_name)

    @field_validator("approval_id")
    @classmethod
    def _approval(cls, v: str) -> str:
        return _assert_allowlisted(v, ALLOWED_APPROVAL_IDS, "approval_id")

    @field_validator("tenant_id")
    @classmethod
    def _tenant(cls, v: str) -> str:
        return _assert_allowlisted(v, ALLOWED_TENANT_IDS, "tenant_id")

    @field_validator("organization_id")
    @classmethod
    def _org(cls, v: str) -> str:
        return _assert_allowlisted(v, ALLOWED_ORG_IDS, "organization_id")

    @field_validator("event_id")
    @classmethod
    def _event(cls, v: str) -> str:
        return _assert_allowlisted(v, ALLOWED_EVENT_IDS, "event_id")

    @field_validator("action_type")
    @classmethod
    def _action(cls, v: str) -> str:
        return _assert_allowlisted(v, ALLOWED_ACTION_TYPES, "action_type")

    @field_validator("target_object_ref")
    @classmethod
    def _target(cls, v: str) -> str:
        return _assert_allowlisted(v, ALLOWED_TARGET_REFS, "target_object_ref")

    @field_validator("legal_profile_id")
    @classmethod
    def _profile(cls, v: str) -> str:
        return _assert_allowlisted(v, ALLOWED_LEGAL_PROFILE_IDS, "legal_profile_id")

    @field_validator("authority_basis_id")
    @classmethod
    def _authority(cls, v: str) -> str:
        return _assert_allowlisted(v, ALLOWED_AUTHORITY_BASIS_IDS, "authority_basis_id")

    @field_validator("initiator_principal_id", "assigned_approver_principal_id")
    @classmethod
    def _principals(cls, v: str, info) -> str:  # type: ignore[no-untyped-def]
        return _assert_allowlisted(v, ALLOWED_PRINCIPAL_IDS, info.field_name)

    @field_validator("artifact_sha256", "payload_sha256", mode="before")
    @classmethod
    def _sha(cls, v: Any, info) -> str:  # type: ignore[no-untyped-def]
        if not is_valid_sha256_hex(v):
            raise ValueError(f"{info.field_name} must be lowercase sha256 hex")
        return v

    @field_validator("status")
    @classmethod
    def _status(cls, v: str) -> str:
        if v not in APPROVAL_STATES:
            raise ValueError(f"invalid approval status: {v!r}")
        return v

    @field_validator("synthetic_marker")
    @classmethod
    def _marker(cls, v: str) -> str:
        if v != SYNTHETIC_MARKER:
            raise ValueError("synthetic_marker must be SYNTHETIC")
        return v

    @field_validator("is_synthetic")
    @classmethod
    def _synth(cls, v: bool) -> bool:
        if v is not True:
            raise ValueError("is_synthetic must be True")
        return True

    @model_validator(mode="after")
    def _cross(self) -> ApprovalRequest:
        assert_no_real_pii(
            self.approval_id,
            self.target_object_ref,
            self.initiator_principal_id,
            self.assigned_approver_principal_id,
        )
        object.__setattr__(self, "expires_at", _ensure_aware_utc(self.expires_at))
        return self


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_id: StrictId
    decision: DecisionValue
    decision_actor_id: StrictId
    decided_at: datetime
    expires_at: datetime
    decision_fingerprint: Sha256Hex
    decision_mode: DecisionMode
    reason_code: StrictId
    synthetic_marker: Literal["SYNTHETIC"] = SYNTHETIC_MARKER
    is_synthetic: Literal[True] = True

    @field_validator("approval_id", "decision_actor_id", "reason_code", mode="before")
    @classmethod
    def _strict(cls, v: Any, info) -> str:  # type: ignore[no-untyped-def]
        return _require_strict_id(v, info.field_name)

    @field_validator("approval_id")
    @classmethod
    def _approval(cls, v: str) -> str:
        return _assert_allowlisted(v, ALLOWED_APPROVAL_IDS, "approval_id")

    @field_validator("decision_actor_id")
    @classmethod
    def _actor(cls, v: str) -> str:
        return _assert_allowlisted(v, ALLOWED_PRINCIPAL_IDS, "decision_actor_id")

    @field_validator("decision")
    @classmethod
    def _decision(cls, v: str) -> str:
        return _assert_allowlisted(v, ALLOWED_DECISIONS, "decision")

    @field_validator("decision_mode")
    @classmethod
    def _mode(cls, v: str) -> str:
        if v != DECISION_MODE_SIMULATED:
            raise ValueError("decision_mode must be SIMULATED in P1-03a")
        return _assert_allowlisted(v, ALLOWED_DECISION_MODES, "decision_mode")

    @field_validator("reason_code")
    @classmethod
    def _reason(cls, v: str) -> str:
        return _assert_allowlisted(v, ALLOWED_REASON_CODES, "reason_code")

    @field_validator("decision_fingerprint", mode="before")
    @classmethod
    def _fp(cls, v: Any) -> str:
        if not is_valid_sha256_hex(v):
            raise ValueError("decision_fingerprint must be lowercase sha256 hex")
        return v

    @model_validator(mode="after")
    def _aware(self) -> Decision:
        object.__setattr__(self, "decided_at", _ensure_aware_utc(self.decided_at))
        object.__setattr__(self, "expires_at", _ensure_aware_utc(self.expires_at))
        return self


class DecisionCommand(BaseModel):
    """Client command for decide — actor is NEVER accepted from the client."""

    model_config = ConfigDict(extra="forbid")

    approval_id: StrictId
    decision: DecisionValue
    decision_mode: DecisionMode
    reason_code: StrictId
    expected_fingerprint: Sha256Hex

    @field_validator("approval_id", "reason_code", mode="before")
    @classmethod
    def _strict(cls, v: Any, info) -> str:  # type: ignore[no-untyped-def]
        return _require_strict_id(v, info.field_name)

    @field_validator("expected_fingerprint", mode="before")
    @classmethod
    def _expected_fp(cls, v: Any) -> str:
        if not is_valid_sha256_hex(v):
            raise ValueError("expected_fingerprint must be lowercase sha256 hex")
        return v

    @field_validator("decision_mode")
    @classmethod
    def _mode(cls, v: str) -> str:
        if v != DECISION_MODE_SIMULATED:
            raise ValueError("automated Owner approval requires decision_mode=SIMULATED")
        return v

    @field_validator("reason_code")
    @classmethod
    def _reason(cls, v: str) -> str:
        return _assert_allowlisted(v, ALLOWED_REASON_CODES, "reason_code")


class ExecutionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    artifact_id: StrictId
    approval_id: StrictId
    idempotency_key: StrictId
    decision_fingerprint: Sha256Hex
    artifact_sha256: Sha256Hex
    payload_sha256: Sha256Hex
    replayed: bool = False
    synthetic_marker: Literal["SYNTHETIC"] = SYNTHETIC_MARKER
    is_synthetic: Literal[True] = True

    @field_validator("artifact_id", "approval_id", "idempotency_key", mode="before")
    @classmethod
    def _strict_ids(cls, v: Any, info) -> str:  # type: ignore[no-untyped-def]
        return _require_strict_id(v, info.field_name)

    @field_validator("approval_id")
    @classmethod
    def _approval(cls, v: str) -> str:
        return _assert_allowlisted(v, ALLOWED_APPROVAL_IDS, "approval_id")

    @field_validator("artifact_id")
    @classmethod
    def _artifact(cls, v: str) -> str:
        if _ARTIFACT_ID_RE.fullmatch(v) is None:
            raise ValueError("artifact_id is not an allowlisted synthetic contract id")
        return v

    @field_validator("idempotency_key")
    @classmethod
    def _idem(cls, v: str) -> str:
        if _IDEMPOTENCY_RE.fullmatch(v) is None:
            raise ValueError("idempotency_key does not match synthetic allowlisted pattern")
        assert_no_real_pii(v)
        return v

    @field_validator("decision_fingerprint", "artifact_sha256", "payload_sha256", mode="before")
    @classmethod
    def _sha(cls, v: Any, info) -> str:  # type: ignore[no-untyped-def]
        if not is_valid_sha256_hex(v):
            raise ValueError(f"{info.field_name} must be lowercase sha256 hex")
        return v

    @field_validator("synthetic_marker")
    @classmethod
    def _marker(cls, v: str) -> str:
        if v != SYNTHETIC_MARKER:
            raise ValueError("synthetic_marker must be SYNTHETIC")
        return v

    @field_validator("is_synthetic")
    @classmethod
    def _synth(cls, v: bool) -> bool:
        if v is not True:
            raise ValueError("is_synthetic must be True")
        return True
