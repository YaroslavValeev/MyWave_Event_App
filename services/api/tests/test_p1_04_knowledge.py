"""P1-04: Knowledge adapter — real SHA-256, currency/revocation, UNKNOWN≠VERIFIED."""

from __future__ import annotations

import hashlib

import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.p1_04_integration_contracts.constants import (
    CURRENCY_CURRENT,
    CURRENCY_REVOKED,
    CURRENCY_SUPERSEDED,
    ISSUER_A,
    ISSUER_B,
    TEMPLATE_CONTENT_A,
    TEMPLATE_CONTENT_STALE,
    TEMPLATE_ID_A,
    TEMPLATE_ID_UNKNOWN,
    TEMPLATE_SHA_A,
    TEMPLATE_SHA_DEPRECATED,
    TEMPLATE_SHA_REVOKED,
    TEMPLATE_SHA_STALE,
    TEMPLATE_SHA_UNKNOWN,
    TENANT_A,
    TENANT_B,
    VERIFICATION_UNKNOWN,
    VERIFICATION_VERIFIED,
)
from app.p1_04_integration_contracts.db import create_p1_04_engine, init_p1_04_db, make_session_factory
from app.p1_04_integration_contracts.eligibility import assert_revision_eligible
from app.p1_04_integration_contracts.errors import (
    EntityTypeDenied,
    KnowledgeDigestMismatch,
    KnowledgeNotCurrent,
    KnowledgeRevoked,
    KnowledgeTemplateRejected,
    UnknownNotVerifiedError,
    VerificationPromotionDenied,
)
from app.p1_04_integration_contracts.fixtures import (
    make_envelope,
    make_payload,
    prepare_session,
    source_ref,
    template_ref,
    template_typed_ref,
)
from app.p1_04_integration_contracts.knowledge import (
    add_template_version,
    promote_verification,
    read_template_for_audit,
    resolve_template,
    resolve_template_ref,
    revoke_source,
    revoke_template_version,
    supersede_current_version,
)
from app.p1_04_integration_contracts.models import (
    CalendarProjectionRow,
    KnowledgeSourceRow,
    KnowledgeTemplateRow,
)
from app.p1_04_integration_contracts.schemas import (
    KnowledgeTemplateRef,
    TypedRef,
    assert_verified_required,
)
from app.p1_04_integration_contracts.store import (
    count_preparations,
    deliver_outbox_to_inbox,
    process_inbox_to_projection,
    write_preparation_with_outbox,
)


def _session():
    engine = create_p1_04_engine()
    init_p1_04_db(engine)
    factory = make_session_factory(engine)
    session = factory()
    prepare_session(session)
    session.commit()
    return engine, session


def _resolve(session, version_sha, template=None):
    return resolve_template(
        session, template_ref=template or template_typed_ref(), version_sha=version_sha
    )


def _status(session, sha) -> KnowledgeTemplateRow:
    return session.scalars(
        select(KnowledgeTemplateRow).where(KnowledgeTemplateRow.version_sha == sha)
    ).one()


def test_resolve_verified_template_ok():
    engine, session = _session()
    row = _resolve(session, TEMPLATE_SHA_A)
    assert row.verification_status == VERIFICATION_VERIFIED
    assert row.currency_status == CURRENCY_CURRENT
    engine.dispose()


def test_digests_are_real_sha256_of_the_content():
    """Pinned outside the application code, so a placeholder cannot come back."""
    raw = b'{"items":["schedule","venue"],"title":"synthetic-requirements"}'
    assert TEMPLATE_SHA_A == hashlib.sha256(raw).hexdigest()
    engine, session = _session()
    rows = session.scalars(select(KnowledgeTemplateRow)).all()
    assert len(rows) == 5
    for row in rows:
        assert row.version_sha == hashlib.sha256(row.content_json.encode()).hexdigest()
        assert len(set(row.version_sha)) > 1
    engine.dispose()


def test_tampered_content_is_refused_on_lookup_and_use():
    engine, session = _session()
    _status(session, TEMPLATE_SHA_A).content_json = '{"items":[],"title":"swapped"}'
    session.commit()
    with pytest.raises(KnowledgeDigestMismatch):
        _resolve(session, TEMPLATE_SHA_A)
    with pytest.raises(KnowledgeDigestMismatch):
        read_template_for_audit(session, template_typed_ref(), TEMPLATE_SHA_A)
    with pytest.raises(KnowledgeDigestMismatch):
        write_preparation_with_outbox(session, make_envelope())
    engine.dispose()


def test_mismatched_and_deprecated_sha_rejected():
    engine, session = _session()
    with pytest.raises(KnowledgeTemplateRejected):
        _resolve(session, "e" * 64)
    with pytest.raises(KnowledgeTemplateRejected):
        _resolve(session, TEMPLATE_SHA_DEPRECATED)
    engine.dispose()


def test_superseded_verified_version_is_audit_only():
    engine, session = _session()
    assert _status(session, TEMPLATE_SHA_STALE).verification_status == VERIFICATION_VERIFIED
    with pytest.raises(KnowledgeNotCurrent):
        _resolve(session, TEMPLATE_SHA_STALE)
    with pytest.raises(KnowledgeNotCurrent):
        write_preparation_with_outbox(
            session,
            make_envelope(
                payload=make_payload(knowledge=template_ref(version_sha=TEMPLATE_SHA_STALE))
            ),
        )
    assert count_preparations(session) == 0

    view = read_template_for_audit(session, template_typed_ref(), TEMPLATE_SHA_STALE)
    assert view.currency_status == CURRENCY_SUPERSEDED
    assert view.content == TEMPLATE_CONTENT_STALE
    assert view.usable_for_submission is False
    engine.dispose()


def test_revoked_version_and_source_refused_but_auditable():
    engine, session = _session()
    with pytest.raises(KnowledgeRevoked):
        _resolve(session, TEMPLATE_SHA_REVOKED)
    revoke_source(session, source_ref())
    session.commit()
    with pytest.raises(KnowledgeRevoked):
        _resolve(session, TEMPLATE_SHA_A)
    view = read_template_for_audit(session, template_typed_ref(), TEMPLATE_SHA_A)
    assert view.source_revoked_at is not None
    assert view.currency_status == CURRENCY_CURRENT
    engine.dispose()


def test_one_current_version_per_typed_ref_and_revoked_at_are_db_constraints():
    engine, session = _session()
    _status(session, TEMPLATE_SHA_STALE).currency_status = CURRENCY_CURRENT
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()
    _status(session, TEMPLATE_SHA_A).currency_status = CURRENCY_REVOKED
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()
    engine.dispose()


def test_ambiguous_template_id_resolves_only_by_full_typed_ref():
    """Same template_id AND same content under another issuer/tenant/entity_type."""
    engine, session = _session()
    foreign = template_typed_ref(issuer=ISSUER_B)
    session.add(
        KnowledgeSourceRow(
            row_id="p1-04-know-src-b",
            issuer=ISSUER_B,
            entity_type="knowledge_source_id",
            local_id="p1-04-src-requirements-a",
            tenant_id=TENANT_A,
            verification_status=VERIFICATION_VERIFIED,
            synthetic_marker="SYNTHETIC",
            is_synthetic=True,
        )
    )
    session.flush()
    add_template_version(
        session,
        foreign,
        TEMPLATE_CONTENT_A,
        row_id="p1-04-know-row-b",
        source_row_id="p1-04-know-src-b",
        verification_status=VERIFICATION_VERIFIED,
    )
    session.commit()
    assert (
        len(
            session.scalars(
                select(KnowledgeTemplateRow).where(
                    KnowledgeTemplateRow.template_id == TEMPLATE_ID_A,
                    KnowledgeTemplateRow.version_sha == TEMPLATE_SHA_A,
                )
            ).all()
        )
        == 2
    )

    assert _resolve(session, TEMPLATE_SHA_A).issuer == ISSUER_A
    assert _resolve(session, TEMPLATE_SHA_A, foreign).issuer == ISSUER_B
    with pytest.raises(KnowledgeTemplateRejected):
        _resolve(session, TEMPLATE_SHA_A, template_typed_ref(tenant_id=TENANT_B))
    with pytest.raises(EntityTypeDenied):
        _resolve(
            session,
            TEMPLATE_SHA_A,
            TypedRef(
                issuer=ISSUER_A,
                entity_type="document_id",
                local_id=TEMPLATE_ID_A,
                tenant_id=TENANT_A,
            ),
        )
    engine.dispose()


def test_template_id_must_equal_typed_ref_local_id():
    data = template_ref().model_dump(mode="json")
    data["template_id"] = TEMPLATE_ID_UNKNOWN
    with pytest.raises(ValidationError):
        KnowledgeTemplateRef.model_validate(data)


def test_unknown_never_treated_as_verified():
    engine, session = _session()
    with pytest.raises(UnknownNotVerifiedError):
        _resolve(
            session, TEMPLATE_SHA_UNKNOWN, template_typed_ref(local_id=TEMPLATE_ID_UNKNOWN)
        )
    with pytest.raises(VerificationPromotionDenied):
        assert_verified_required(VERIFICATION_UNKNOWN)
    with pytest.raises(VerificationPromotionDenied):
        promote_verification(VERIFICATION_UNKNOWN, VERIFICATION_VERIFIED)
    engine.dispose()


@pytest.mark.parametrize("claimed", [VERIFICATION_UNKNOWN, VERIFICATION_VERIFIED])
def test_unknown_template_blocks_submission_whatever_is_claimed(claimed):
    engine, session = _session()
    ref = template_ref(
        template_id=TEMPLATE_ID_UNKNOWN,
        version_sha=TEMPLATE_SHA_UNKNOWN,
        verification_status=claimed,
    )
    with pytest.raises(UnknownNotVerifiedError):
        resolve_template_ref(session, ref)
    with pytest.raises(UnknownNotVerifiedError):
        write_preparation_with_outbox(session, make_envelope(payload=make_payload(knowledge=ref)))
    assert count_preparations(session) == 0
    engine.dispose()


def test_verified_template_of_unknown_source_is_not_verified():
    engine, session = _session()
    _status(session, TEMPLATE_SHA_UNKNOWN).verification_status = VERIFICATION_VERIFIED
    session.commit()
    with pytest.raises(UnknownNotVerifiedError):
        _resolve(
            session, TEMPLATE_SHA_UNKNOWN, template_typed_ref(local_id=TEMPLATE_ID_UNKNOWN)
        )
    engine.dispose()


def _revoke_version(session):
    revoke_template_version(session, template_typed_ref(), TEMPLATE_SHA_A)


def _revoke_src(session):
    revoke_source(session, source_ref())


def _supersede(session):
    supersede_current_version(
        session,
        template_typed_ref(),
        {"title": "synthetic-requirements", "items": ["schedule", "venue", "safety"]},
        row_id="p1-04-know-row-next",
    )


CHANGES = pytest.mark.parametrize(
    ("change", "denied"),
    [
        (_revoke_version, KnowledgeRevoked),
        (_revoke_src, KnowledgeRevoked),
        (_supersede, KnowledgeNotCurrent),
    ],
    ids=["template-revoked", "source-revoked", "superseded"],
)


@CHANGES
def test_knowledge_change_in_flight_blocks_processing(change, denied):
    engine, session = _session()
    env = make_envelope()
    write_preparation_with_outbox(session, env)
    session.commit()
    inbox = deliver_outbox_to_inbox(session, env.envelope_id)
    change(session)
    session.commit()
    with pytest.raises(denied):
        process_inbox_to_projection(session, inbox.inbox_id)
    session.commit()
    assert (inbox.status, inbox.rejection_code) == ("REJECTED", denied.code)
    assert session.scalars(select(CalendarProjectionRow)).all() == []
    engine.dispose()


@CHANGES
def test_knowledge_change_makes_applied_projection_ineligible(change, denied):
    engine, session = _session()
    env = make_envelope()
    write_preparation_with_outbox(session, env)
    session.commit()
    inbox = deliver_outbox_to_inbox(session, env.envelope_id)
    process_inbox_to_projection(session, inbox.inbox_id)
    session.commit()
    assert assert_revision_eligible(session, env.event_ref, env.revision_id)
    change(session)
    session.commit()
    with pytest.raises(denied):
        assert_revision_eligible(session, env.event_ref, env.revision_id)
    engine.dispose()
