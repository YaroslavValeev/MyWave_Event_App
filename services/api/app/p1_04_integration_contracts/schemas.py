"""Pydantic models for P1-04 contract passport + envelopes (JSON Schema parity)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import datetime, timezone
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.p1_04_integration_contracts.constants import (
    CONTRACT_ID,
    FORBIDDEN_FIELD_KEYS,
    HISTORICAL_M02_CALENDAR_IDS,
    IDEMPOTENCY_KEY_PATTERN,
    SHA256_HEX_LEN,
    STRICT_ID_MAX_LEN,
    SYNTHETIC_EVENT_ID,
    SYNTHETIC_MARKER,
    VERIFICATION_DEPRECATED,
    VERIFICATION_UNKNOWN,
    VERIFICATION_VERIFIED,
)
from app.p1_04_integration_contracts.errors import (
    EntityTypeDenied,
    ForeignIssuerDenied,
    ForeignTenantDenied,
    HistoricalM02Rejected,
    VerificationPromotionDenied,
)
from app.p1_04_integration_contracts.forbidden import assert_no_forbidden_fields

StrictId = Annotated[str, Field(min_length=1, max_length=STRICT_ID_MAX_LEN)]
Sha256Hex = Annotated[str, Field(min_length=SHA256_HEX_LEN, max_length=SHA256_HEX_LEN)]

VerificationStatus = Literal["VERIFIED", "UNKNOWN", "DEPRECATED"]
ScheduleStatus = Literal["SCHEDULED", "RESCHEDULED", "REVOKED", "CANCELLED"]
RevocationStatus = Literal["NONE", "REVOKED", "SOURCE_REVOKED"]
EventLevel = Literal["local", "regional", "national"]
Discipline = Literal["wakeboard_boat", "wakesurf_boat", "wakeskim"]
Region = Literal["moscow", "kazan"]
EventType = Literal["championship", "cup", "training"]
DateValidity = Literal["ACTIVE", "CANCELLED", "REVOKED", "SUPERSEDED"]
Producer = Literal["event_app"]
Consumer = Literal["calendar", "knowledge", "event_app"]

_STRICT_ID_RE = re.compile(r"^\S(.*\S)?$")
_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
_IDEMPOTENCY_RE = re.compile(IDEMPOTENCY_KEY_PATTERN)

ENTITY_TYPES = (
    "person_id",
    "user_id",
    "athlete_id",
    "club_id",
    "organization_id",
    "tenant_id",
    "legal_entity_id",
    "event_id",
    "calendar_event_id",
    "spot_id",
    "installation_id",
    "operator_id",
    "document_id",
    "template_id",
    "knowledge_source_id",
)


# Every TypedRef field name has exactly one admissible entity type.
SLOT_ENTITY_TYPES = {
    "event_ref": "event_id",
    "organization_ref": "organization_id",
    "template_ref": "template_id",
    "source_ref": "knowledge_source_id",
}


def is_valid_strict_id(value: Any) -> bool:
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


def reject_historical_m02_id(local_id: str, *, label: str = "local_id") -> str:
    if local_id in HISTORICAL_M02_CALENDAR_IDS or local_id.upper() == "M02":
        raise HistoricalM02Rejected(
            f"{label}={local_id!r} is a historical/ambiguous M02 calendar id; "
            "M02-TEST isolation forbids mixing with P0 calendar records"
        )
    return local_id


class TypedRef(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    issuer: StrictId
    entity_type: str
    local_id: StrictId
    tenant_id: StrictId

    @field_validator("issuer", "local_id", "tenant_id", mode="before")
    @classmethod
    def _strict(cls, v: Any, info) -> str:  # type: ignore[no-untyped-def]
        return _require_strict_id(v, info.field_name)

    @field_validator("entity_type")
    @classmethod
    def _entity_type(cls, v: str) -> str:
        if v not in ENTITY_TYPES:
            raise ValueError(f"entity_type={v!r} not allowed")
        return v

    @field_validator("local_id")
    @classmethod
    def _no_historical(cls, v: str) -> str:
        return reject_historical_m02_id(v, label="TypedRef.local_id")


def assert_slot_entity_type(slot: str, ref: TypedRef) -> None:
    expected = SLOT_ENTITY_TYPES.get(slot)
    if expected is None:
        raise EntityTypeDenied(f"TypedRef slot {slot!r} has no declared entity_type")
    if ref.entity_type != expected:
        raise EntityTypeDenied(
            f"{slot}.entity_type must be {expected}, got {ref.entity_type!r}"
        )


def iter_typed_refs(model: BaseModel, prefix: str = "") -> Iterator[tuple[str, str, TypedRef]]:
    """Yield ``(path, slot, ref)`` for EVERY TypedRef nested anywhere in a model."""
    for name, value in model:
        items = value if isinstance(value, list) else [value]
        for item in items:
            if isinstance(item, TypedRef):
                yield f"{prefix}{name}", name, item
            elif isinstance(item, BaseModel):
                yield from iter_typed_refs(item, f"{prefix}{name}.")


class KnowledgeTemplateRef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    template_ref: TypedRef
    version_sha: Sha256Hex
    verification_status: VerificationStatus
    template_id: StrictId | None = None

    @field_validator("version_sha")
    @classmethod
    def _sha(cls, v: str) -> str:
        if not _SHA256_RE.fullmatch(v):
            raise ValueError("version_sha must be lowercase hex SHA-256")
        return v

    @field_validator("template_id", mode="before")
    @classmethod
    def _tpl_id(cls, v: Any) -> Any:
        if v is None:
            return v
        return _require_strict_id(v, "template_id")

    @model_validator(mode="after")
    def _no_forbidden(self) -> KnowledgeTemplateRef:
        assert_no_forbidden_fields(self.model_dump(mode="python"), label="knowledge_template")
        assert_slot_entity_type("template_ref", self.template_ref)
        if self.template_id is not None and self.template_id != self.template_ref.local_id:
            raise ValueError("template_id must equal template_ref.local_id")
        return self


def assert_verified_required(status: str) -> None:
    """UNKNOWN / DEPRECATED must never satisfy a VERIFIED requirement."""
    if status == VERIFICATION_VERIFIED:
        return
    if status == VERIFICATION_UNKNOWN:
        raise VerificationPromotionDenied(
            "UNKNOWN must never be promoted or treated as VERIFIED"
        )
    if status == VERIFICATION_DEPRECATED:
        raise VerificationPromotionDenied(
            "DEPRECATED template cannot satisfy VERIFIED requirement"
        )
    raise VerificationPromotionDenied(f"verification_status={status!r} not VERIFIED")


def refuse_unknown_to_verified(from_status: str, to_status: str) -> None:
    if from_status == VERIFICATION_UNKNOWN and to_status == VERIFICATION_VERIFIED:
        raise VerificationPromotionDenied(
            "UNKNOWN must NEVER be promoted/transformed into VERIFIED"
        )


class AllowedPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_level: EventLevel
    discipline: Discipline
    region: Region
    event_type: EventType
    starts_at: datetime
    ends_at: datetime
    schedule_status: ScheduleStatus
    registration_deadline: datetime | None = None
    knowledge_template_ref: KnowledgeTemplateRef | None = None
    revocation_status: RevocationStatus = "NONE"

    @field_validator("starts_at", "ends_at", "registration_deadline", mode="before")
    @classmethod
    def _dt(cls, v: Any) -> Any:
        if v is None:
            return v
        if isinstance(v, str):
            return datetime.fromisoformat(v.replace("Z", "+00:00"))
        return v

    @model_validator(mode="after")
    def _validate(self) -> AllowedPayload:
        assert_no_forbidden_fields(self.model_dump(mode="python"), label="payload")
        starts = _ensure_aware_utc(self.starts_at)
        ends = _ensure_aware_utc(self.ends_at)
        if ends < starts:
            raise ValueError("ends_at must be >= starts_at")
        object.__setattr__(self, "starts_at", starts)
        object.__setattr__(self, "ends_at", ends)
        if self.registration_deadline is not None:
            object.__setattr__(
                self, "registration_deadline", _ensure_aware_utc(self.registration_deadline)
            )
        return self


class OwnershipEventApp(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owns: list[Literal["preparation", "versions", "revisions", "authoritative_event_id"]]
    authoritative_event_id: Literal["m02-test-evt-0001"]


class OwnershipWebsite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owns: list[Literal["published_dates_current_source"]]
    note: Literal["current source of published dates until later migration"]


class OwnershipCalendar(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["read_only_projection"]
    may_mutate_event_app: Literal[False]
    may_mutate_knowledge: Literal[False]
    may_self_publish: Literal[False]


class OwnershipKnowledge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    owns: list[Literal["verified_sources", "requirements", "templates", "version_sha"]]
    version_sha_immutable: Literal[True]
    unknown_never_promoted_to_verified: Literal[True]


class OwnershipMatrix(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_app: OwnershipEventApp
    website_site: OwnershipWebsite
    calendar: OwnershipCalendar
    knowledge: OwnershipKnowledge


class OrderingPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stream_key_field: Literal["event_ref"]
    monotonic_field: Literal["revision_seq"]
    out_of_order: Literal["ignore_stale", "buffer_then_apply"]


class RetryPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_attempts: int = Field(ge=1, le=32)
    backoff_base_ms: int = Field(ge=1)
    dead_letter_state: Literal["DEAD_LETTER"]


class ConflictPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    on_idempotency_payload_mismatch: Literal["reject_no_overwrite"]


class RevocationPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    propagate_to_projection: Literal[True]
    preserve_audit: Literal[True]


class AuthzPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_allowlist: list[StrictId]
    issuer_allowlist: list[StrictId]


class ContractPassport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    producer: Producer
    consumer: Consumer
    contract_id: Literal["p1-04-event-app-calendar-knowledge"]
    version: str
    allowed_fields: list[str]
    forbidden_fields: list[str]
    ownership: OwnershipMatrix
    ordering: OrderingPolicy
    retry: RetryPolicy
    conflict: ConflictPolicy
    revocation: RevocationPolicy
    authz: AuthzPolicy
    synthetic_event_id: Literal["m02-test-evt-0001"]
    unknown_never_promoted_to_verified: Literal[True]
    synthetic_marker: Literal["SYNTHETIC"]
    is_synthetic: Literal[True]
    revision_id: StrictId | None = None
    idempotency_key: str | None = None
    correlation_id: StrictId | None = None
    deadline: datetime | None = None

    @field_validator("version")
    @classmethod
    def _semver(cls, v: str) -> str:
        if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", v):
            raise ValueError("version must be semver MAJOR.MINOR.PATCH")
        return v

    @field_validator("forbidden_fields")
    @classmethod
    def _forbidden_cover(cls, v: list[str]) -> list[str]:
        missing = FORBIDDEN_FIELD_KEYS - set(v)
        if missing:
            raise ValueError(f"forbidden_fields missing required keys: {sorted(missing)}")
        return v

    @field_validator("idempotency_key")
    @classmethod
    def _idem(cls, v: str | None) -> str | None:
        if v is None:
            return v
        if not _IDEMPOTENCY_RE.fullmatch(v):
            raise ValueError("idempotency_key must match p1-04-idem-* pattern")
        return v

    @field_validator("revision_id", "correlation_id", mode="before")
    @classmethod
    def _opt_strict(cls, v: Any, info) -> Any:  # type: ignore[no-untyped-def]
        if v is None:
            return v
        return _require_strict_id(v, info.field_name)

    @field_validator("deadline", mode="before")
    @classmethod
    def _deadline(cls, v: Any) -> Any:
        if v is None:
            return v
        if isinstance(v, str):
            return datetime.fromisoformat(v.replace("Z", "+00:00"))
        return v

    @model_validator(mode="after")
    def _invariants(self) -> ContractPassport:
        assert_no_forbidden_fields(self.model_dump(mode="python"), label="passport")
        if self.synthetic_event_id != SYNTHETIC_EVENT_ID:
            raise ValueError("synthetic_event_id mismatch")
        if self.ownership.event_app.authoritative_event_id != SYNTHETIC_EVENT_ID:
            raise ValueError("authoritative_event_id must be m02-test-evt-0001")
        if not self.unknown_never_promoted_to_verified:
            raise VerificationPromotionDenied("passport must lock UNKNOWN≠VERIFIED")
        if self.contract_id != CONTRACT_ID:
            raise ValueError("contract_id mismatch")
        if self.synthetic_marker != SYNTHETIC_MARKER:
            raise ValueError("synthetic_marker required")
        return self


class IntegrationEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    envelope_id: StrictId
    contract_id: Literal["p1-04-event-app-calendar-knowledge"]
    contract_version: str = Field(pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$")
    producer: Producer
    consumer: Consumer
    tenant_id: StrictId
    issuer: StrictId
    event_ref: TypedRef
    organization_ref: TypedRef
    revision_id: StrictId
    revision_seq: int = Field(ge=1)
    version: StrictId
    idempotency_key: str
    correlation_id: StrictId
    payload_sha256: Sha256Hex
    payload: AllowedPayload
    synthetic_marker: Literal["SYNTHETIC"]
    is_synthetic: Literal[True]
    deadline: datetime

    @field_validator(
        "envelope_id",
        "tenant_id",
        "issuer",
        "revision_id",
        "version",
        "correlation_id",
        mode="before",
    )
    @classmethod
    def _strict(cls, v: Any, info) -> str:  # type: ignore[no-untyped-def]
        return _require_strict_id(v, info.field_name)

    @field_validator("idempotency_key")
    @classmethod
    def _idem(cls, v: str) -> str:
        if not _IDEMPOTENCY_RE.fullmatch(v):
            raise ValueError("idempotency_key must match p1-04-idem-* pattern")
        return v

    @field_validator("payload_sha256")
    @classmethod
    def _sha(cls, v: str) -> str:
        if not _SHA256_RE.fullmatch(v):
            raise ValueError("payload_sha256 must be lowercase hex SHA-256")
        return v

    @field_validator("deadline", mode="before")
    @classmethod
    def _deadline(cls, v: Any) -> Any:
        if isinstance(v, str):
            return datetime.fromisoformat(v.replace("Z", "+00:00"))
        return v

    @model_validator(mode="after")
    def _validate(self) -> IntegrationEnvelope:
        data = self.model_dump(mode="python")
        assert_no_forbidden_fields(data, label="envelope")
        reject_historical_m02_id(self.event_ref.local_id, label="event_ref.local_id")
        if self.event_ref.local_id != SYNTHETIC_EVENT_ID:
            raise ValueError(
                f"event_ref.local_id must be {SYNTHETIC_EVENT_ID} (M02-TEST only)"
            )
        for path, slot, ref in iter_typed_refs(self):
            assert_slot_entity_type(slot, ref)
            if ref.tenant_id != self.tenant_id:
                raise ForeignTenantDenied(f"{path}.tenant_id must match envelope tenant_id")
            if ref.issuer != self.issuer:
                raise ForeignIssuerDenied(f"{path}.issuer must match envelope issuer")
        object.__setattr__(self, "deadline", _ensure_aware_utc(self.deadline))
        if self.synthetic_marker != SYNTHETIC_MARKER or not self.is_synthetic:
            raise ValueError("synthetic envelope required")
        return self


class InvalidatedDates(BaseModel):
    """Dates that were projected once and must no longer be relied on."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    starts_at: str
    ends_at: str
    registration_deadline: str | None


class CalendarProjectionView(BaseModel):
    """What a Calendar consumer reads: provisional test dates, never published ones.

    Dates that are not ACTIVE appear only under ``invalidated_dates``, so a
    consumer that ignores ``date_validity`` still cannot show them as valid.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    projection_id: StrictId
    event_local_id: Literal["m02-test-evt-0001"]
    tenant_id: StrictId
    issuer: StrictId
    organization_local_id: StrictId
    revision_id: StrictId
    revision_seq: int = Field(ge=1)
    version: StrictId
    schedule_status: ScheduleStatus
    revocation_status: RevocationStatus
    starts_at: str | None
    ends_at: str | None
    registration_deadline: str | None
    invalidated_dates: InvalidatedDates | None
    date_status: Literal["PROVISIONAL_TEST"]
    date_validity: DateValidity
    is_official_published: Literal[False]
    published_date_owner: Literal["official_website"]
    event_level: EventLevel
    discipline: Discipline
    region: Region
    event_type: EventType
    knowledge_template_id: StrictId | None
    knowledge_version_sha: Sha256Hex | None
    knowledge_verification_status: VerificationStatus | None
    payload_sha256: Sha256Hex
    last_envelope_id: StrictId

    @model_validator(mode="after")
    def _only_active_dates_are_shown(self) -> CalendarProjectionView:
        if self.date_validity == "ACTIVE":
            if self.starts_at is None or self.ends_at is None or self.invalidated_dates:
                raise ValueError("ACTIVE projection must carry its dates")
            if (
                self.schedule_status not in ("SCHEDULED", "RESCHEDULED")
                or self.revocation_status != "NONE"
            ):
                raise ValueError("cancelled or revoked dates cannot be ACTIVE")
        elif (
            self.starts_at or self.ends_at or self.registration_deadline
        ) or self.invalidated_dates is None:
            raise ValueError("invalidated dates may appear only in invalidated_dates")
        return self


class HumanConfirmation(BaseModel):
    """Reference to an owner decision. Carries NO client-asserted confirmation flag."""

    model_config = ConfigDict(extra="forbid")

    confirmation_id: StrictId
    envelope_id: StrictId
    event_ref: TypedRef
    revision_id: StrictId
    payload_sha256: Sha256Hex
    approval_id: StrictId
    decision_fingerprint: Sha256Hex
    confirmation_mode: Literal["SIMULATED"]
    synthetic_marker: Literal["SYNTHETIC"]
    is_synthetic: Literal[True]

    @field_validator(
        "confirmation_id", "envelope_id", "revision_id", "approval_id", mode="before"
    )
    @classmethod
    def _strict(cls, v: Any, info) -> str:  # type: ignore[no-untyped-def]
        return _require_strict_id(v, info.field_name)

    @model_validator(mode="after")
    def _event_slot(self) -> HumanConfirmation:
        assert_slot_entity_type("event_ref", self.event_ref)
        return self
