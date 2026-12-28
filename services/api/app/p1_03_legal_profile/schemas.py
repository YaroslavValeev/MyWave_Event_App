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
    CONSENT_REQUIRED_BASES,
    DATA_CATEGORIES,
    DEFAULT_STATUS,
    PROCESSING_BASES,
    REAL_PII_MARKERS,
    STATUS_VALUES,
    STRICT_ID_MAX_LEN,
    SYNTHETIC_MARKER,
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
AuthorityStatus = Literal["ACTIVE", "EXPIRED", "REVOKED", "DRAFT", "UNKNOWN"]
CommitState = Literal["DRAFT", "COMMITTED", "REVOKED", "EXPIRED"]
ConsentStatus = Literal["ACTIVE", "REVOKED", "EXPIRED", "DRAFT"]
EvidenceKind = Literal[
    "SYNTHETIC_CHARTER",
    "SYNTHETIC_POWER_OF_ATTORNEY",
    "SYNTHETIC_PD_NOTICE",
    "SYNTHETIC_ACCREDITATION",
    "SYNTHETIC_AUDIT_LOG",
]

_STRICT_ID_RE = re.compile(r"^\S(.*\S)?$")
_PURPOSE_RE = re.compile(r"^SYNTHETIC_[A-Z0-9_]+$")
_RECIPIENT_RE = re.compile(r"^SYNTHETIC_RECIPIENT_[A-Z0-9_]+$")
_CONSENT_VER_RE = re.compile(r"^SYNTHETIC-[A-Za-z0-9._-]+$")
_ISO8601_DURATION_RE = re.compile(
    r"^P(?!$)(\d+Y)?(\d+M)?(\d+W)?(\d+D)?(T(?=\d)(\d+H)?(\d+M)?(\d+S)?)?$"
)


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

    @field_validator("signer_id", "organization_id", "legal_entity_id", mode="before")
    @classmethod
    def _strict_ids(cls, v: Any, info) -> str:  # type: ignore[no-untyped-def]
        return _require_strict_id(v, info.field_name)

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
    def _strict_id(cls, v: Any) -> str:
        return _require_strict_id(v, "evidence_id")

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

    @field_validator(
        "consent_id",
        "tenant_id",
        "organization_id",
        "subject_id",
        mode="before",
    )
    @classmethod
    def _strict_ids(cls, v: Any, info) -> str:  # type: ignore[no-untyped-def]
        return _require_strict_id(v, info.field_name)

    @field_validator("consent_version", mode="before")
    @classmethod
    def _consent_ver(cls, v: Any) -> str:
        if not isinstance(v, str) or not _CONSENT_VER_RE.fullmatch(v):
            raise ValueError("consent_version must match SYNTHETIC-… pattern")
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
    """Full synthetic legal profile — schema + business invariants."""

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

    @field_validator(
        "profile_id",
        "legal_entity_id",
        "organization_id",
        "tenant_id",
        "pd_operator_id",
        mode="before",
    )
    @classmethod
    def _strict_ids(cls, v: Any, info) -> str:  # type: ignore[no-untyped-def]
        return _require_strict_id(v, info.field_name)

    @field_validator("subject_id", mode="before")
    @classmethod
    def _subject(cls, v: Any) -> str | None:
        if v is None:
            return None
        return _require_strict_id(v, "subject_id")

    @field_validator("processing_basis", mode="before")
    @classmethod
    def _basis(cls, v: Any) -> str:
        if v is None or v == "":
            raise ValueError("processing_basis is mandatory")
        if not isinstance(v, str) or v not in PROCESSING_BASES:
            raise ValueError(f"invalid processing_basis: {v!r}")
        return v

    @field_validator("purpose", mode="before")
    @classmethod
    def _purpose(cls, v: Any) -> str:
        if not isinstance(v, str) or not _PURPOSE_RE.fullmatch(v):
            raise ValueError("purpose must match SYNTHETIC_* and be non-empty")
        if v in REAL_PII_MARKERS:
            raise ValueError("real PII markers forbidden in purpose")
        return v

    @field_validator("retention_period", mode="before")
    @classmethod
    def _retention(cls, v: Any) -> str | int:
        if isinstance(v, bool):
            raise ValueError("retention_period must be ISO-8601 duration or positive days")
        if isinstance(v, int):
            if v < 1:
                raise ValueError("retention_period days must be >= 1")
            return v
        if isinstance(v, str) and _ISO8601_DURATION_RE.fullmatch(v):
            return v
        raise ValueError("retention_period must be ISO-8601 duration or positive days")

    @field_validator("allowed_recipients", mode="before")
    @classmethod
    def _recipients(cls, v: Any) -> list[str]:
        if not isinstance(v, list) or not v:
            raise ValueError("allowed_recipients must be a non-empty list")
        out: list[str] = []
        for item in v:
            if not isinstance(item, str) or not _RECIPIENT_RE.fullmatch(item):
                raise ValueError(f"disallowed / invalid recipient: {item!r}")
            out.append(item)
        return out

    @field_validator("data_category", mode="before")
    @classmethod
    def _category(cls, v: Any) -> str:
        if v in REAL_PII_MARKERS:
            raise ValueError("real PII data_category forbidden")
        if not isinstance(v, str) or v not in DATA_CATEGORIES:
            raise ValueError(f"invalid synthetic data_category: {v!r}")
        return v

    @field_validator("consent_version", mode="before")
    @classmethod
    def _consent_ver(cls, v: Any) -> str | None:
        if v is None:
            return None
        if not isinstance(v, str) or not _CONSENT_VER_RE.fullmatch(v):
            raise ValueError("consent_version must match SYNTHETIC-… pattern")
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

        # Signer must be bound to the same org / legal entity.
        if self.signer_authority.organization_id != self.organization_id:
            raise ValueError("signer_authority.organization_id must match profile")
        if self.signer_authority.legal_entity_id != self.legal_entity_id:
            raise ValueError("signer_authority.legal_entity_id must match profile")

        if self.processing_basis in CONSENT_REQUIRED_BASES:
            if not self.consent_version:
                raise ValueError("consent_version is mandatory when basis requires consent")

        # Reject real-PII markers smuggled into recipients/purpose already covered;
        # also scan evidence ids / profile_id for REAL_* prefixes.
        for blob in (
            self.profile_id,
            self.purpose,
            self.data_category,
            *(self.allowed_recipients or []),
        ):
            if any(marker in str(blob) for marker in REAL_PII_MARKERS):
                raise ValueError("real PII markers are forbidden")

        return self
