"""Synthetic fixtures for P1-04 contract tests (no real PII)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.p1_04_integration_contracts.constants import (
    CONSUMER_CALENDAR,
    CONTRACT_ID,
    CONTRACT_VERSION,
    DEFAULT_DISCIPLINE,
    DEFAULT_EVENT_LEVEL,
    DEFAULT_EVENT_TYPE,
    DEFAULT_REGION,
    ISSUER_A,
    KNOWLEDGE_SOURCE_ID_A,
    ORG_A_LOCAL_ID,
    PRODUCER_EVENT_APP,
    SCHEDULE_SCHEDULED,
    SYNTHETIC_EVENT_ID,
    SYNTHETIC_MARKER,
    TEMPLATE_ID_A,
    TEMPLATE_SHA_A,
    TENANT_A,
    VERIFICATION_VERIFIED,
)
from app.p1_04_integration_contracts.db import init_p1_04_db, make_session_factory
from app.p1_04_integration_contracts.hashing import sha256_canonical
from app.p1_04_integration_contracts.knowledge import seed_knowledge_store
from app.p1_04_integration_contracts.schemas import (
    AllowedPayload,
    IntegrationEnvelope,
    KnowledgeTemplateRef,
    TypedRef,
)
from app.p1_04_integration_contracts.senders import SenderIdentity, SenderRegistry
from app.p1_04_integration_contracts.store import seed_contract_registry


def event_ref(*, tenant_id: str = TENANT_A, issuer: str = ISSUER_A) -> TypedRef:
    return TypedRef(
        issuer=issuer,
        entity_type="event_id",
        local_id=SYNTHETIC_EVENT_ID,
        tenant_id=tenant_id,
    )


def org_ref(*, tenant_id: str = TENANT_A, issuer: str = ISSUER_A) -> TypedRef:
    return TypedRef(
        issuer=issuer,
        entity_type="organization_id",
        local_id=ORG_A_LOCAL_ID,
        tenant_id=tenant_id,
    )


def source_ref(*, local_id: str = KNOWLEDGE_SOURCE_ID_A) -> TypedRef:
    return TypedRef(
        issuer=ISSUER_A,
        entity_type="knowledge_source_id",
        local_id=local_id,
        tenant_id=TENANT_A,
    )


def template_typed_ref(
    *, local_id: str = TEMPLATE_ID_A, tenant_id: str = TENANT_A, issuer: str = ISSUER_A
) -> TypedRef:
    return TypedRef(
        issuer=issuer, entity_type="template_id", local_id=local_id, tenant_id=tenant_id
    )


def template_ref(
    *,
    tenant_id: str = TENANT_A,
    issuer: str = ISSUER_A,
    version_sha: str = TEMPLATE_SHA_A,
    verification_status: str = VERIFICATION_VERIFIED,
    template_id: str = TEMPLATE_ID_A,
) -> KnowledgeTemplateRef:
    return KnowledgeTemplateRef(
        template_ref=template_typed_ref(
            local_id=template_id, tenant_id=tenant_id, issuer=issuer
        ),
        version_sha=version_sha,
        verification_status=verification_status,  # type: ignore[arg-type]
        template_id=template_id,
    )


def make_payload(
    *,
    starts_at: str = "2027-06-26T09:00:00+03:00",
    ends_at: str = "2027-06-27T20:00:00+03:00",
    registration_deadline: str | None = "2027-06-01T00:00:00+03:00",
    schedule_status: str = SCHEDULE_SCHEDULED,
    revocation_status: str = "NONE",
    with_knowledge: bool = True,
    knowledge: KnowledgeTemplateRef | None = None,
    **overrides: Any,
) -> AllowedPayload:
    data: dict[str, Any] = {
        "event_level": DEFAULT_EVENT_LEVEL,
        "discipline": DEFAULT_DISCIPLINE,
        "region": DEFAULT_REGION,
        "event_type": DEFAULT_EVENT_TYPE,
        "starts_at": starts_at,
        "ends_at": ends_at,
        "schedule_status": schedule_status,
        "revocation_status": revocation_status,
    }
    if registration_deadline is not None:
        data["registration_deadline"] = registration_deadline
    if with_knowledge:
        data["knowledge_template_ref"] = knowledge or template_ref()
    data.update(overrides)
    return AllowedPayload.model_validate(data)


def make_envelope(
    *,
    envelope_id: str = "p1-04-env-001",
    revision_seq: int = 1,
    revision_id: str | None = None,
    version: str | None = None,
    idempotency_key: str | None = None,
    correlation_id: str | None = None,
    tenant_id: str = TENANT_A,
    issuer: str = ISSUER_A,
    payload: AllowedPayload | None = None,
    contract_version: str = CONTRACT_VERSION,
    consumer: str = CONSUMER_CALENDAR,
    deadline: datetime | None = None,
) -> IntegrationEnvelope:
    payload = payload or make_payload(
        knowledge=template_ref(tenant_id=tenant_id, issuer=issuer)
    )
    if deadline is None:
        deadline = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=7)
    payload_dict = payload.model_dump(mode="json")
    sha = sha256_canonical(payload_dict)
    return IntegrationEnvelope(
        envelope_id=envelope_id,
        contract_id=CONTRACT_ID,
        contract_version=contract_version,
        producer=PRODUCER_EVENT_APP,
        consumer=consumer,  # type: ignore[arg-type]
        tenant_id=tenant_id,
        issuer=issuer,
        event_ref=event_ref(tenant_id=tenant_id, issuer=issuer),
        organization_ref=org_ref(tenant_id=tenant_id, issuer=issuer),
        revision_id=revision_id or f"p1-04-rev-{revision_seq:04d}",
        revision_seq=revision_seq,
        version=version or f"v{revision_seq}",
        idempotency_key=idempotency_key or f"p1-04-idem-env-{envelope_id}",
        correlation_id=correlation_id or f"p1-04-corr-{envelope_id}",
        payload_sha256=sha,
        payload=payload,
        synthetic_marker=SYNTHETIC_MARKER,  # type: ignore[arg-type]
        is_synthetic=True,
        deadline=deadline,
    )


def issue_sender(
    senders: SenderRegistry, *, tenant_id: str = TENANT_A, issuer: str = ISSUER_A
) -> str:
    return senders.issue(SenderIdentity(PRODUCER_EVENT_APP, tenant_id, issuer))


def prepare_session(session: Session) -> None:
    seed_knowledge_store(session)
    seed_contract_registry(session)


def open_prepared_session(engine):
    init_p1_04_db(engine)
    factory = make_session_factory(engine)
    session = factory()
    prepare_session(session)
    session.commit()
    return session
