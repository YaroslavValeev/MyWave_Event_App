"""Pydantic models for P1-03 synthetic legal profile (parity with JSON Schema)."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.p1_03_legal_profile.constants import (
    ALLOWED_CONSENT_IDS,
    ALLOWED_CONSENT_VERSIONS,
    ALLOWED_DATA_CATEGORIES,
    ALLOWED_EVIDENCE_IDS,
    ALLOWED_LEGAL_ENTITY_IDS,
    ALLOWED_ORG_IDS,
    ALLOWED_PD_OPERATOR_IDS,
    ALLOWED_PROCESSING_BASES,
    ALLOWED_PROFILE_IDS,
    ALLOWED_PURPOSES,
    ALLOWED_RECIPIENTS,
    ALLOWED_SIGNER_IDS,
    ALLOWED_SUBJECT_IDS,
    ALLOWED_TENANT_IDS,
    AUTHORIZED_SIGNER_ROLES,
    CONSENT_REQUIRED_BASES,
    DEFAULT_STATUS,
    REAL_PII_MARKERS,
    STATUS_VALUES,
    STRICT_ID_MAX_LEN,
    SYNTHETIC_MARKER,
    ZERO_RETENTION_VALUES,
)

StrictId = Annotated[str, Field(min_length=1, max_length=STRICT_ID_MAX_LEN)]
IndependentStatus = Literal[
    "UNKNOWN",
    "DRAFT",
    "SYNTHETIC_ACTIVE",
    "REVOKED",
    "EXPIRED",
    "SUSPENDED",
]
ProcessingBasis = Literal[
    "SYNTHETIC_CONSENT",
    "SYNTHETIC_CONTRACT",
    "SYNTHETIC_LEGAL_OBLIGATION",
    "SYNTHETIC_LEGITIMATE_INTEREST",
    "SYNTHETIC_PUBLIC_TASK",
]
DataCategory = Literal[
    "SYNTHETIC_EVENT_META",
    "SYNTHETIC_ORG_META",
    "SYNTHETIC_TECHNICAL_LOG",
    "SYNTHETIC_CONSENT_META",
]
SignerRole = Literal[
    "SYNTHETIC_LEGAL_SIGNER",
    "SYNTHETIC_PD_OFFICER",
    "SYNTHETIC_ORG_ADMIN",
]
AuthorityStatus = Literal[
    "SYNTHETIC_ACTIVE",
    "EXPIRED",
    "REVOKED",
    "DRAFT",
    "UNKNOWN",
]
CommitState = Literal["DRAFT", "COMMITTED", "REVOKED", "EXPIRED"]
ConsentStatus = Literal[
    "SYNTHETIC_ACTIVE",
    "REVOKED",
    "EXPIRED",
    "DRAFT",
    "UNKNOWN",
]
EvidenceKind = Literal[
    "SYNTHETIC_CHARTER",
    "SYNTHETIC_POWER_OF_ATTORNEY",
    "SYNTHETIC_PD_NOTICE",
    "SYNTHETIC_ACCREDITATION",
    "SYNTHETIC_AUDIT_LOG",
]

_STRICT_ID_RE = re.compile(r"^\S(.*\S)?$")
_ISO8601_DURATION_RE = re.compile(
    r"^P(?!$)(\d+Y)?(\d+M)?(\d+W)?(\d+D)?(T(?=\d)(\d+H)?(\d+M)?(\d+S)?)?$"
)
_ISO8601_DURATION_PARSE_RE = re.compile(
    r"^P"
    r"(?:(\d+)Y)?"
    r"(?:(\d+)M)?"
    r"(?:(\d+)W)?"
    r"(?:(\d+)D)?"
    r"(?:T"
    r"(?:(\d+)H)?"
    r"(?:(\d+)M)?"
    r"(?:(\d+(?:\.\d+)?)S)?"
    r")?$"
)


def is_zero_iso8601_duration(value: str) -> bool:
    """True when every present numeric ISO-8601 duration component is zero.

    Requires at least one component (bare ``P`` / ``PT`` are not durations).
    ``P1D``, ``PT1H``, ``P0DT1H`` are not zero.
    """
    if not isinstance(value, str):
        return False
    match = _ISO8601_DURATION_PARSE_RE.fullmatch(value)
    if match is None:
        return False
    present = [part for part in match.groups() if part is not None]
    if not present:
        return False
    return all(float(part) == 0.0 for part in present)


def is_valid_strict_id(value: Any) -> bool:
    """String-only non-empty <= 128, no whitespace-only (JSON Schema parity)."""
    if isinstance(value, bool) or not isinstance(value, str):
        return False
    if len(value) < 1 or len(value) > STRICT_ID_MAX_LEN:
        return False
    return _STRICT_ID_RE.fullmatch(value) is not None


def _require_strict_id(value: Any, field_name: str) -> str:
    if not is_valid_strict_id(value):
        raise ValueError(
            f"{field_name} must be a non-empty string <= {STRICT_ID_MAX_LEN} "
            "without leading/trailing/only whitespace (string-only)"
        )
    return value


def _ensure_aware_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _assert_allowlisted(value: str, allowed: frozenset[str], field: str) -> str:
    if value not in allowed:
        raise ValueError(f"{field}={value!r} not in synthetic allowlist")
    return value


def assert_retention_not_zero(value: str | int) -> str | int:
    if value in ZERO_RETENTION_VALUES or value == 0:
        raise ValueError("zero retention is forbidden")
    if isinstance(value, str) and is_zero_iso8601_duration(value):
        raise ValueError("zero retention is forbidden")
    return value


class ServerScope(BaseModel):
    """Server-derived tenant/org scope — never taken from free-form client text."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    tenant_id: StrictId
    organization_id: StrictId

    @field_validator("tenant_id", "organization_id", mode="before")
    @classmethod
    def _strict(cls, v: Any, info) -> str:  # type: ignore[no-untyped-def]
        sid = _require_strict_id(v, info.field_name)
        allowed = ALLOWED_TENANT_IDS if info.field_name == "tenant_id" else ALLOWED_ORG_IDS
        return _assert_allowlisted(sid, allowed, info.field_name)


class SignerAuthority(BaseModel):
    model_config = ConfigDict(extra="forbid")

    signer_id: StrictId
    role: SignerRole
    valid_from: datetime
    valid_to: datetime
    status: AuthorityStatus = "UNKNOWN"
    organization_id: StrictId
    legal_entity_id: StrictId
    synthetic_marker: Literal["SYNTHETIC"] = SYNTHETIC_MARKER
    is_synthetic: Literal[True] = True

    @field_validator("signer_id", mode="before")
    @classmethod
    def _signer(cls, v: Any) -> str:
        return _assert_allowlisted(_require_strict_id(v, "signer_id"), ALLOWED_SIGNER_IDS, "signer_id")

    @field_validator("organization_id", mode="before")
    @classmethod
    def _org(cls, v: Any) -> str:
        return _assert_allowlisted(
            _require_strict_id(v, "organization_id"), ALLOWED_ORG_IDS, "organization_id"
        )

    @field_validator("legal_entity_id", mode="before")
    @classmethod
    def _le(cls, v: Any) -> str:
        return _assert_allowlisted(
            _require_strict_id(v, "legal_entity_id"),
            ALLOWED_LEGAL_ENTITY_IDS,
            "legal_entity_id",
        )

    @field_validator("role", mode="before")
    @classmethod
    def _role(cls, v: Any) -> str:
        if v not in AUTHORIZED_SIGNER_ROLES:
            raise ValueError(f"unauthorized signer role: {v!r}")
        return v

    @field_validator("synthetic_marker", mode="before")
    @classmethod
    def _marker(cls, v: Any) -> str:
        if v != SYNTHETIC_MARKER:
            raise ValueError("synthetic_marker must be SYNTHETIC")
        return v

    @field_validator("is_synthetic", mode="before")
    @classmethod
    def _is_synth(cls, v: Any) -> bool:
        if v is not True:
            raise ValueError("is_synthetic must be True")
        return True

    @model_validator(mode="after")
    def _window(self) -> SignerAuthority:
        vf = _ensure_aware_utc(self.valid_from)
        vt = _ensure_aware_utc(self.valid_to)
        if vt <= vf:
            raise ValueError("signer_authority.valid_to must be > valid_from")
        object.__setattr__(self, "valid_from", vf)
        object.__setattr__(self, "valid_to", vt)
        return self


class EvidenceRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_id: StrictId
    kind: EvidenceKind
    issued_at: datetime
    synthetic_marker: Literal["SYNTHETIC"] = SYNTHETIC_MARKER
    is_synthetic: Literal[True] = True

    @field_validator("evidence_id", mode="before")
    @classmethod
    def _eid(cls, v: Any) -> str:
        return _assert_allowlisted(
            _require_strict_id(v, "evidence_id"), ALLOWED_EVIDENCE_IDS, "evidence_id"
        )

    @field_validator("synthetic_marker", mode="before")
    @classmethod
    def _marker(cls, v: Any) -> str:
        if v != SYNTHETIC_MARKER:
            raise ValueError("synthetic_marker must be SYNTHETIC")
        return v

    @field_validator("is_synthetic", mode="before")
    @classmethod
    def _is_synth(cls, v: Any) -> bool:
        if v is not True:
            raise ValueError("is_synthetic must be True")
        return True

    @field_validator("issued_at", mode="after")
    @classmethod
    def _aware(cls, v: datetime) -> datetime:
        return _ensure_aware_utc(v)


class ConsentVersion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consent_id: StrictId
    consent_version: str = Field(min_length=1, max_length=64)
    tenant_id: StrictId
    organization_id: StrictId
    subject_id: StrictId
    purpose: str = Field(min_length=1, max_length=256)
    status: ConsentStatus = "DRAFT"
    issued_at: datetime
    revoked_at: datetime | None = None
    expires_at: datetime | None = None
    synthetic_marker: Literal["SYNTHETIC"] = SYNTHETIC_MARKER
    is_synthetic: Literal[True] = True

    @field_validator("consent_id", mode="before")
    @classmethod
    def _cid(cls, v: Any) -> str:
        return _assert_allowlisted(
            _require_strict_id(v, "consent_id"), ALLOWED_CONSENT_IDS, "consent_id"
        )

    @field_validator("consent_version", mode="before")
    @classmethod
    def _cver(cls, v: Any) -> str:
        if not isinstance(v, str) or v not in ALLOWED_CONSENT_VERSIONS:
            raise ValueError(f"consent_version not in allowlist: {v!r}")
        return v

    @field_validator("tenant_id", mode="before")
    @classmethod
    def _tenant(cls, v: Any) -> str:
        return _assert_allowlisted(
            _require_strict_id(v, "tenant_id"), ALLOWED_TENANT_IDS, "tenant_id"
        )

    @field_validator("organization_id", mode="before")
    @classmethod
    def _org(cls, v: Any) -> str:
        return _assert_allowlisted(
            _require_strict_id(v, "organization_id"), ALLOWED_ORG_IDS, "organization_id"
        )

    @field_validator("subject_id", mode="before")
    @classmethod
    def _subject(cls, v: Any) -> str:
        return _assert_allowlisted(
            _require_strict_id(v, "subject_id"), ALLOWED_SUBJECT_IDS, "subject_id"
        )

    @field_validator("purpose", mode="before")
    @classmethod
    def _purpose(cls, v: Any) -> str:
        if not isinstance(v, str) or v not in ALLOWED_PURPOSES:
            raise ValueError(f"purpose not in allowlist: {v!r}")
        return v

    @field_validator("synthetic_marker", mode="before")
    @classmethod
    def _marker(cls, v: Any) -> str:
        if v != SYNTHETIC_MARKER:
            raise ValueError("synthetic_marker must be SYNTHETIC")
        return v

    @field_validator("is_synthetic", mode="before")
    @classmethod
    def _is_synth(cls, v: Any) -> bool:
        if v is not True:
            raise ValueError("is_synthetic must be True")
        return True


class LegalProfile(BaseModel):
    """Full synthetic legal profile — schema + allowlist + business invariants."""

    model_config = ConfigDict(extra="forbid")

    profile_id: StrictId
    version: int = Field(ge=1)
    previous_version_id: str | None = None

    legal_entity_id: StrictId
    organization_id: StrictId
    tenant_id: StrictId
    pd_operator_id: StrictId
    subject_id: StrictId | None = None

    processing_basis: ProcessingBasis
    purpose: str = Field(min_length=1, max_length=256)
    retention_period: str | int
    allowed_recipients: list[str] = Field(min_length=1)
    data_category: DataCategory
    consent_id: str | None = None
    consent_version: str | None = None

    signer_authority: SignerAuthority
    valid_from: datetime
    valid_to: datetime
    evidence_refs: list[EvidenceRef] = Field(min_length=1)

    registration_status: IndependentStatus = DEFAULT_STATUS
    accreditation_status: IndependentStatus = DEFAULT_STATUS
    authority_status: IndependentStatus = DEFAULT_STATUS
    pd_operator_status: IndependentStatus = DEFAULT_STATUS
    technical_activation_status: IndependentStatus = DEFAULT_STATUS

    synthetic_marker: Literal["SYNTHETIC"] = SYNTHETIC_MARKER
    is_synthetic: Literal[True] = True
    official_release_forbidden: Literal[True] = True
    commit_state: CommitState = "DRAFT"
    revoked_at: datetime | None = None
    revocation_reason: str | None = None

    @field_validator("profile_id", mode="before")
    @classmethod
    def _pid(cls, v: Any) -> str:
        return _assert_allowlisted(
            _require_strict_id(v, "profile_id"), ALLOWED_PROFILE_IDS, "profile_id"
        )

    @field_validator("legal_entity_id", mode="before")
    @classmethod
    def _le(cls, v: Any) -> str:
        return _assert_allowlisted(
            _require_strict_id(v, "legal_entity_id"),
            ALLOWED_LEGAL_ENTITY_IDS,
            "legal_entity_id",
        )

    @field_validator("organization_id", mode="before")
    @classmethod
    def _org(cls, v: Any) -> str:
        return _assert_allowlisted(
            _require_strict_id(v, "organization_id"), ALLOWED_ORG_IDS, "organization_id"
        )

    @field_validator("tenant_id", mode="before")
    @classmethod
    def _tenant(cls, v: Any) -> str:
        return _assert_allowlisted(
            _require_strict_id(v, "tenant_id"), ALLOWED_TENANT_IDS, "tenant_id"
        )

    @field_validator("pd_operator_id", mode="before")
    @classmethod
    def _pd(cls, v: Any) -> str:
        return _assert_allowlisted(
            _require_strict_id(v, "pd_operator_id"),
            ALLOWED_PD_OPERATOR_IDS,
            "pd_operator_id",
        )

    @field_validator("subject_id", mode="before")
    @classmethod
    def _subject(cls, v: Any) -> str | None:
        if v is None:
            return None
        return _assert_allowlisted(
            _require_strict_id(v, "subject_id"), ALLOWED_SUBJECT_IDS, "subject_id"
        )

    @field_validator("processing_basis", mode="before")
    @classmethod
    def _basis(cls, v: Any) -> str:
        if v is None or v == "":
            raise ValueError("processing_basis is mandatory")
        if not isinstance(v, str) or v not in ALLOWED_PROCESSING_BASES:
            raise ValueError(f"invalid processing_basis: {v!r}")
        return v

    @field_validator("purpose", mode="before")
    @classmethod
    def _purpose(cls, v: Any) -> str:
        if not isinstance(v, str) or v not in ALLOWED_PURPOSES:
            raise ValueError(f"purpose not in allowlist: {v!r}")
        if v in REAL_PII_MARKERS:
            raise ValueError("real PII markers forbidden in purpose")
        return v

    @field_validator("retention_period", mode="before")
    @classmethod
    def _retention(cls, v: Any) -> str | int:
        if isinstance(v, bool):
            raise ValueError("retention_period must be ISO-8601 duration or positive days")
        if v in ZERO_RETENTION_VALUES or v == 0:
            raise ValueError("zero retention is forbidden")
        if isinstance(v, int):
            if v < 1:
                raise ValueError("retention_period days must be >= 1")
            return v
        if isinstance(v, str) and _ISO8601_DURATION_RE.fullmatch(v):
            assert_retention_not_zero(v)
            if is_zero_iso8601_duration(v):
                raise ValueError("zero retention is forbidden")
            return v
        raise ValueError("retention_period must be ISO-8601 duration or positive days")

    @field_validator("allowed_recipients", mode="before")
    @classmethod
    def _recipients(cls, v: Any) -> list[str]:
        if not isinstance(v, list) or not v:
            raise ValueError("allowed_recipients must be a non-empty list")
        out: list[str] = []
        for item in v:
            if not isinstance(item, str) or item not in ALLOWED_RECIPIENTS:
                raise ValueError(f"disallowed / invalid recipient: {item!r}")
            out.append(item)
        return out

    @field_validator("data_category", mode="before")
    @classmethod
    def _category(cls, v: Any) -> str:
        if v in REAL_PII_MARKERS:
            raise ValueError("real PII data_category forbidden")
        if not isinstance(v, str) or v not in ALLOWED_DATA_CATEGORIES:
            raise ValueError(f"invalid synthetic data_category: {v!r}")
        return v

    @field_validator("consent_id", mode="before")
    @classmethod
    def _consent_id(cls, v: Any) -> str | None:
        if v is None:
            return None
        return _assert_allowlisted(
            _require_strict_id(v, "consent_id"), ALLOWED_CONSENT_IDS, "consent_id"
        )

    @field_validator("consent_version", mode="before")
    @classmethod
    def _consent_ver(cls, v: Any) -> str | None:
        if v is None:
            return None
        if not isinstance(v, str) or v not in ALLOWED_CONSENT_VERSIONS:
            raise ValueError(f"consent_version not in allowlist: {v!r}")
        return v

    @field_validator(
        "registration_status",
        "accreditation_status",
        "authority_status",
        "pd_operator_status",
        "technical_activation_status",
        mode="before",
    )
    @classmethod
    def _status(cls, v: Any) -> str:
        if v is None:
            return DEFAULT_STATUS
        if not isinstance(v, str) or v not in STATUS_VALUES:
            raise ValueError(f"invalid status value: {v!r}")
        return v

    @field_validator("synthetic_marker", mode="before")
    @classmethod
    def _marker(cls, v: Any) -> str:
        if v != SYNTHETIC_MARKER:
            raise ValueError("synthetic_marker must be SYNTHETIC")
        return v

    @field_validator("is_synthetic", mode="before")
    @classmethod
    def _is_synth(cls, v: Any) -> bool:
        if v is not True:
            raise ValueError("is_synthetic must be True")
        return True

    @field_validator("official_release_forbidden", mode="before")
    @classmethod
    def _orf(cls, v: Any) -> bool:
        if v is not True:
            raise ValueError("official_release_forbidden must always be True")
        return True

    @field_validator("revocation_reason", mode="before")
    @classmethod
    def _rev_reason(cls, v: Any) -> str | None:
        if v is None:
            return None
        from app.p1_03_legal_profile.constants import ALLOWED_AUDIT_REASON_CODES

        if not isinstance(v, str) or v not in ALLOWED_AUDIT_REASON_CODES:
            raise ValueError(f"revocation_reason not in allowlist: {v!r}")
        return v

    @model_validator(mode="after")
    def _cross_field(self) -> LegalProfile:
        vf = _ensure_aware_utc(self.valid_from)
        vt = _ensure_aware_utc(self.valid_to)
        if vt <= vf:
            raise ValueError("valid_to must be > valid_from")
        object.__setattr__(self, "valid_from", vf)
        object.__setattr__(self, "valid_to", vt)

        now = datetime.now(timezone.utc)
        for ref in self.evidence_refs:
            if ref.issued_at > now:
                raise ValueError("evidence issued_at must be <= now")
            if ref.synthetic_marker != SYNTHETIC_MARKER or ref.is_synthetic is not True:
                raise ValueError("evidence must carry SYNTHETIC marker")

        if self.signer_authority.organization_id != self.organization_id:
            raise ValueError("signer_authority.organization_id must match profile")
        if self.signer_authority.legal_entity_id != self.legal_entity_id:
            raise ValueError("signer_authority.legal_entity_id must match profile")

        if self.processing_basis in CONSENT_REQUIRED_BASES:
            if not self.consent_version or not self.consent_id:
                raise ValueError(
                    "consent_id and consent_version are mandatory when basis requires consent"
                )
            if not self.subject_id:
                raise ValueError("subject_id is mandatory when basis requires consent")

        return self
