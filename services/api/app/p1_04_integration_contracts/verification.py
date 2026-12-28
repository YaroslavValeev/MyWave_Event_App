"""Envelope checks shared by submission, delivery, processing and eligibility.

A stored message is trusted only when its JSON, every metadata column, the
outbox row and the preparation it came from all describe the same envelope.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from jsonschema.exceptions import ValidationError as JsonSchemaValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.p1_04_integration_contracts.authz import authorize_envelope
from app.p1_04_integration_contracts.constants import (
    CONTRACT_ACTIVE,
    REVOCATION_NONE,
    SCHEDULE_RESCHEDULED,
    SCHEDULE_SCHEDULED,
)
from app.p1_04_integration_contracts.errors import (
    ContractVersionInactive,
    EnvelopeExpired,
    EnvelopeRejected,
    EnvelopeTampered,
    RevisionRevoked,
    RoutingDenied,
)
from app.p1_04_integration_contracts.hashing import (
    canonical_json,
    sha256_canonical,
    sha256_hex,
)
from app.p1_04_integration_contracts.models import (
    ContractVersionRow,
    InboxRow,
    OutboxRow,
    PreparationRow,
    RevisionRevocationRow,
)
from app.p1_04_integration_contracts.passport import envelope_validator
from app.p1_04_integration_contracts.schemas import AllowedPayload, IntegrationEnvelope

# Transport metadata (envelope_id, correlation_id, deadline) may legitimately
# differ on a retry; everything else identifies WHAT is being sent, and to whom.
_IDENTITY_FIELDS = (
    "contract_id",
    "contract_version",
    "producer",
    "consumer",
    "tenant_id",
    "issuer",
    "event_ref",
    "organization_ref",
    "revision_id",
    "revision_seq",
    "version",
    "payload_sha256",
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(moment: datetime) -> datetime:
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def is_withdrawal(payload: AllowedPayload) -> bool:
    """Does this revision take the event's dates away instead of proposing them?"""
    return (
        payload.schedule_status not in (SCHEDULE_SCHEDULED, SCHEDULE_RESCHEDULED)
        or payload.revocation_status != REVOCATION_NONE
    )


def latest_preparation_seq(
    session: Session, *, tenant_id: str, issuer: str, event_local_id: str
) -> int | None:
    return session.scalar(
        select(func.max(PreparationRow.revision_seq)).where(
            PreparationRow.tenant_id == tenant_id,
            PreparationRow.issuer == issuer,
            PreparationRow.event_local_id == event_local_id,
        )
    )


def parse_envelope(raw: Any) -> IntegrationEnvelope:
    """JSON Schema + Pydantic. Typed P1-04 denials propagate unchanged."""
    try:
        envelope_validator().validate(raw)
        return IntegrationEnvelope.model_validate(raw)
    except (ValueError, JsonSchemaValidationError) as exc:
        raise EnvelopeRejected(f"envelope violates the contract schema: {exc}") from exc


def envelope_metadata(envelope: IntegrationEnvelope) -> dict[str, Any]:
    """Exact values of every ``EnvelopeMetadataMixin`` column for an envelope."""
    data = envelope.model_dump(mode="json")
    text = canonical_json(data)
    return {
        "envelope_id": envelope.envelope_id,
        "contract_id": envelope.contract_id,
        "contract_version": envelope.contract_version,
        "producer": envelope.producer,
        "consumer": envelope.consumer,
        "tenant_id": envelope.tenant_id,
        "issuer": envelope.issuer,
        "event_local_id": envelope.event_ref.local_id,
        "organization_local_id": envelope.organization_ref.local_id,
        "revision_id": envelope.revision_id,
        "revision_seq": envelope.revision_seq,
        "version": envelope.version,
        "idempotency_key": envelope.idempotency_key,
        "correlation_id": envelope.correlation_id,
        "deadline": data["deadline"],
        "payload_sha256": envelope.payload_sha256,
        "identity_sha256": sha256_canonical({name: data[name] for name in _IDENTITY_FIELDS}),
        "envelope_json": text,
        "envelope_sha256": sha256_hex(text),
    }


def assert_payload_integrity(envelope: IntegrationEnvelope) -> None:
    if sha256_canonical(envelope.payload.model_dump(mode="json")) != envelope.payload_sha256:
        raise EnvelopeTampered("payload_sha256 does not match the payload")


def assert_row_matches_envelope(
    row: InboxRow | OutboxRow, envelope: IntegrationEnvelope, *, label: str
) -> None:
    for column, expected in envelope_metadata(envelope).items():
        if getattr(row, column) != expected:
            raise EnvelopeTampered(f"{label}.{column} does not match the envelope")


def assert_contract_active(session: Session, envelope: IntegrationEnvelope) -> None:
    contract = session.get(
        ContractVersionRow, (envelope.contract_id, envelope.contract_version)
    )
    if contract is None or contract.status != CONTRACT_ACTIVE:
        status = "UNREGISTERED" if contract is None else contract.status
        raise ContractVersionInactive(
            f"contract version {envelope.contract_version} is {status}"
        )
    if (envelope.producer, envelope.consumer) != (contract.producer, contract.consumer):
        raise RoutingDenied(
            f"route {envelope.producer}→{envelope.consumer} is not declared by the contract"
        )


def assert_not_expired(envelope: IntegrationEnvelope, *, now: datetime) -> None:
    if as_utc(now) >= envelope.deadline:
        raise EnvelopeExpired("delivery deadline has passed")


def assert_revision_not_revoked(session: Session, envelope: IntegrationEnvelope) -> None:
    revocation = session.get(
        RevisionRevocationRow,
        (
            envelope.tenant_id,
            envelope.issuer,
            envelope.event_ref.local_id,
            envelope.revision_id,
        ),
    )
    if revocation is not None:
        raise RevisionRevoked(f"revision {envelope.revision_id!r} is revoked")


def assert_transportable(
    session: Session, envelope: IntegrationEnvelope, *, now: datetime
) -> None:
    """Lifecycle rules for a message that has not been applied yet."""
    assert_contract_active(session, envelope)
    assert_revision_not_revoked(session, envelope)
    assert_not_expired(envelope, now=now)


def load_stored_envelope(row: InboxRow | OutboxRow, *, label: str) -> IntegrationEnvelope:
    """Parse a stored envelope and prove the row was not altered around it."""
    try:
        envelope = parse_envelope(json.loads(row.envelope_json))
    except (ValueError, EnvelopeRejected) as exc:
        raise EnvelopeTampered(f"{label}.envelope_json is no longer valid") from exc
    assert_payload_integrity(envelope)
    assert_row_matches_envelope(row, envelope, label=label)
    return envelope


def verify_inbox_message(session: Session, inbox: InboxRow) -> IntegrationEnvelope:
    """Integrity, origin, authorization, contract and revocation (no deadline)."""
    envelope = load_stored_envelope(inbox, label="inbox")
    outbox = session.get(OutboxRow, envelope.envelope_id)
    if outbox is None:
        raise EnvelopeTampered("message was never issued by the Event App outbox")
    assert_row_matches_envelope(outbox, envelope, label="outbox")
    preparation = session.get(PreparationRow, outbox.preparation_id)
    if (
        preparation is None
        or preparation.revision_id != envelope.revision_id
        or preparation.revision_seq != envelope.revision_seq
        or preparation.payload_sha256 != envelope.payload_sha256
        or sha256_hex(preparation.payload_json) != envelope.payload_sha256
    ):
        raise EnvelopeTampered("message does not match its Event App preparation")
    authorize_envelope(envelope)
    assert_contract_active(session, envelope)
    assert_revision_not_revoked(session, envelope)
    return envelope
