"""P1-04: Knowledge adapter — version_sha, UNKNOWN≠VERIFIED, deprecated reject."""

from __future__ import annotations

import pytest

from app.p1_04_integration_contracts.constants import (
    TEMPLATE_ID_A,
    TEMPLATE_SHA_A,
    TEMPLATE_SHA_DEPRECATED,
    VERIFICATION_UNKNOWN,
    VERIFICATION_VERIFIED,
)
from app.p1_04_integration_contracts.db import create_p1_04_engine, init_p1_04_db, make_session_factory
from app.p1_04_integration_contracts.errors import (
    KnowledgeTemplateRejected,
    UnknownNotVerifiedError,
    VerificationPromotionDenied,
)
from app.p1_04_integration_contracts.fixtures import (
    make_envelope,
    make_payload,
    prepare_session,
    template_ref,
)
from app.p1_04_integration_contracts.knowledge import (
    promote_verification,
    resolve_template,
    resolve_template_ref,
)
from app.p1_04_integration_contracts.schemas import assert_verified_required
from app.p1_04_integration_contracts.store import (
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


def test_resolve_verified_template_ok():
    engine, session = _session()
    row = resolve_template(
        session, template_id=TEMPLATE_ID_A, version_sha=TEMPLATE_SHA_A, require_verified=True
    )
    assert row.verification_status == VERIFICATION_VERIFIED
    engine.dispose()


def test_stale_or_mismatched_sha_rejected():
    engine, session = _session()
    with pytest.raises(KnowledgeTemplateRejected):
        resolve_template(
            session,
            template_id=TEMPLATE_ID_A,
            version_sha="e" * 64,
            require_verified=True,
        )
    # Stale SHA exists but processing that requires the current verified SHA
    # for a different envelope still works for that specific sha; "stale"
    # means caller asked for wrong/outdated sha relative to intended template.
    # Deprecated sha is always rejected.
    with pytest.raises(KnowledgeTemplateRejected):
        resolve_template(
            session,
            template_id=TEMPLATE_ID_A,
            version_sha=TEMPLATE_SHA_DEPRECATED,
            require_verified=True,
        )
    engine.dispose()


def test_unknown_never_treated_as_verified():
    engine, session = _session()
    with pytest.raises(UnknownNotVerifiedError):
        resolve_template(
            session,
            template_id="p1-04-tpl-unknown-a",
            version_sha="d" * 64,
            require_verified=True,
        )

    with pytest.raises(VerificationPromotionDenied):
        assert_verified_required(VERIFICATION_UNKNOWN)

    with pytest.raises(VerificationPromotionDenied):
        promote_verification(VERIFICATION_UNKNOWN, VERIFICATION_VERIFIED)

    ref = template_ref(
        template_id="p1-04-tpl-unknown-a",
        version_sha="d" * 64,
        verification_status=VERIFICATION_UNKNOWN,
    )
    with pytest.raises((UnknownNotVerifiedError, VerificationPromotionDenied)):
        resolve_template_ref(session, ref, require_verified=True)
    engine.dispose()


def test_claiming_verified_on_unknown_store_row_denied():
    engine, session = _session()
    ref = template_ref(
        template_id="p1-04-tpl-unknown-a",
        version_sha="d" * 64,
        verification_status=VERIFICATION_VERIFIED,
    )
    with pytest.raises((UnknownNotVerifiedError, VerificationPromotionDenied)):
        resolve_template_ref(session, ref, require_verified=True)
    engine.dispose()


def test_mismatched_and_deprecated_sha_rejected_at_processing():
    engine, session = _session()
    # Mismatched (unknown) SHA → rejected.
    env_bad = make_envelope(
        envelope_id="p1-04-env-bad-sha",
        revision_seq=1,
        idempotency_key="p1-04-idem-bad-sha",
        payload=make_payload(
            knowledge=template_ref(version_sha="f" * 64),
        ),
    )
    write_preparation_with_outbox(session, env_bad)
    session.commit()
    inbox = deliver_outbox_to_inbox(session, env_bad.envelope_id)
    session.commit()
    with pytest.raises(KnowledgeTemplateRejected):
        process_inbox_to_projection(session, inbox.inbox_id)
    session.rollback()

    # Deprecated (stale) SHA → rejected.
    env_depr = make_envelope(
        envelope_id="p1-04-env-depr-sha",
        revision_seq=2,
        idempotency_key="p1-04-idem-depr-sha",
        payload=make_payload(
            knowledge=template_ref(version_sha=TEMPLATE_SHA_DEPRECATED),
        ),
    )
    write_preparation_with_outbox(session, env_depr)
    session.commit()
    inbox_d = deliver_outbox_to_inbox(session, env_depr.envelope_id)
    session.commit()
    with pytest.raises(KnowledgeTemplateRejected):
        process_inbox_to_projection(session, inbox_d.inbox_id)
    session.rollback()

    # Control: current verified SHA processes fine.
    env_ok = make_envelope(
        envelope_id="p1-04-env-ok-sha",
        revision_seq=3,
        idempotency_key="p1-04-idem-ok-sha",
        payload=make_payload(knowledge=template_ref(version_sha=TEMPLATE_SHA_A)),
    )
    write_preparation_with_outbox(session, env_ok)
    session.commit()
    inbox_ok = deliver_outbox_to_inbox(session, env_ok.envelope_id)
    session.commit()
    proj = process_inbox_to_projection(session, inbox_ok.inbox_id)
    session.commit()
    assert proj is not None
    assert proj.knowledge_version_sha == TEMPLATE_SHA_A
    engine.dispose()


def test_unknown_knowledge_on_envelope_blocked_when_verified_required():
    engine, session = _session()
    env = make_envelope(
        envelope_id="p1-04-env-unk",
        idempotency_key="p1-04-idem-unk",
        payload=make_payload(
            knowledge=template_ref(
                template_id="p1-04-tpl-unknown-a",
                version_sha="d" * 64,
                verification_status=VERIFICATION_UNKNOWN,
            ),
        ),
    )
    write_preparation_with_outbox(session, env)
    session.commit()
    inbox = deliver_outbox_to_inbox(session, env.envelope_id)
    session.commit()
    with pytest.raises((UnknownNotVerifiedError, VerificationPromotionDenied)):
        process_inbox_to_projection(session, inbox.inbox_id)
    engine.dispose()
