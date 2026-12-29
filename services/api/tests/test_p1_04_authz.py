"""P1-04: one server-side contour authorizes EVERY TypedRef of an envelope."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.p1_04_integration_contracts.authz import (
    AUTHORIZED_CONTOURS,
    authorize_envelope,
    authorize_ref,
)
from app.p1_04_integration_contracts.constants import ISSUER_B, TENANT_B
from app.p1_04_integration_contracts.db import create_p1_04_engine
from app.p1_04_integration_contracts.errors import (
    AllowlistDenied,
    EntityTypeDenied,
    ForeignIssuerDenied,
    ForeignTenantDenied,
)
from app.p1_04_integration_contracts.fixtures import (
    issue_sender,
    make_envelope,
    open_prepared_session,
    source_ref,
    template_ref,
)
from app.p1_04_integration_contracts.models import InboxRow, PreparationRow
from app.p1_04_integration_contracts.schemas import (
    SLOT_ENTITY_TYPES,
    IntegrationEnvelope,
    iter_typed_refs,
)
from app.p1_04_integration_contracts.senders import SenderRegistry
from app.p1_04_integration_contracts.store import (
    receive_envelope,
    write_preparation_with_outbox,
)

SLOTS = ("event_ref", "organization_ref", "template_ref")


@pytest.fixture()
def session():
    engine = create_p1_04_engine()
    sess = open_prepared_session(engine)
    yield sess
    sess.close()
    engine.dispose()


def _raw(slot: str, **changes):
    raw = make_envelope().model_dump(mode="json")
    holder = raw["payload"]["knowledge_template_ref"] if slot == "template_ref" else raw
    holder[slot].update(changes)
    if slot == "template_ref" and "local_id" in changes:
        holder["template_id"] = changes["local_id"]
    return raw


def _bypassing_model_validation(slot: str, **changes) -> IntegrationEnvelope:
    """Envelope whose structural checks were skipped: only the contour is left."""
    envelope = make_envelope()
    if slot == "template_ref":
        knowledge = envelope.payload.knowledge_template_ref
        knowledge = knowledge.model_copy(
            update={"template_ref": knowledge.template_ref.model_copy(update=changes)}
        )
        payload = envelope.payload.model_copy(update={"knowledge_template_ref": knowledge})
        return envelope.model_copy(update={"payload": payload})
    return envelope.model_copy(
        update={slot: getattr(envelope, slot).model_copy(update=changes)}
    )


def _assert_nothing_stored(session):
    assert session.scalars(select(PreparationRow)).all() == []
    assert session.scalars(select(InboxRow)).all() == []


def _receive(session, raw):
    senders = SenderRegistry()
    return receive_envelope(session, senders, issue_sender(senders), raw)


def test_every_typed_ref_of_the_envelope_is_walked():
    paths = {path for path, _slot, _ref in iter_typed_refs(make_envelope())}
    assert paths == {
        "event_ref",
        "organization_ref",
        "payload.knowledge_template_ref.template_ref",
    }
    assert {slot for _p, slot, _r in iter_typed_refs(make_envelope())} <= set(SLOT_ENTITY_TYPES)


def test_foreign_organization_inside_tenant_a_is_refused(session):
    """Organization claims tenant A / issuer A, but is not a member of the contour."""
    raw = _raw("organization_ref", local_id="8")
    envelope = IntegrationEnvelope.model_validate(raw)
    with pytest.raises(AllowlistDenied):
        write_preparation_with_outbox(session, envelope)
    with pytest.raises(AllowlistDenied):
        _receive(session, raw)
    _assert_nothing_stored(session)


@pytest.mark.parametrize("slot", SLOTS)
def test_nested_foreign_issuer_inside_tenant_a_envelope_is_refused(session, slot):
    with pytest.raises(ForeignIssuerDenied):
        IntegrationEnvelope.model_validate(_raw(slot, issuer=ISSUER_B))
    with pytest.raises(ForeignIssuerDenied):
        _receive(session, _raw(slot, issuer=ISSUER_B))
    with pytest.raises(ForeignIssuerDenied):
        write_preparation_with_outbox(
            session, _bypassing_model_validation(slot, issuer=ISSUER_B)
        )
    _assert_nothing_stored(session)


@pytest.mark.parametrize("slot", SLOTS)
def test_nested_foreign_tenant_is_refused(session, slot):
    with pytest.raises(ForeignTenantDenied):
        IntegrationEnvelope.model_validate(_raw(slot, tenant_id=TENANT_B))
    with pytest.raises(ForeignTenantDenied):
        write_preparation_with_outbox(
            session, _bypassing_model_validation(slot, tenant_id=TENANT_B)
        )
    _assert_nothing_stored(session)


@pytest.mark.parametrize("slot", SLOTS)
def test_wrong_entity_type_is_refused_by_the_server_contour(slot):
    with pytest.raises(EntityTypeDenied):
        authorize_envelope(_bypassing_model_validation(slot, entity_type="document_id"))


def test_template_outside_the_contour_is_refused(session):
    envelope = IntegrationEnvelope.model_validate(
        _raw("template_ref", local_id="p1-04-tpl-foreign")
    )
    with pytest.raises(AllowlistDenied):
        write_preparation_with_outbox(session, envelope)
    _assert_nothing_stored(session)


def test_self_consistent_foreign_envelope_is_refused(session):
    envelope = make_envelope(tenant_id=TENANT_B, issuer=ISSUER_B)
    assert envelope.payload.knowledge_template_ref == template_ref(
        tenant_id=TENANT_B, issuer=ISSUER_B
    )
    with pytest.raises(ForeignTenantDenied):
        write_preparation_with_outbox(session, envelope)
    _assert_nothing_stored(session)


def test_source_ref_uses_the_same_contour():
    contour = AUTHORIZED_CONTOURS[0]
    authorize_ref(contour, source_ref(), slot="source_ref", path="source_ref")
    with pytest.raises(AllowlistDenied):
        authorize_ref(
            contour, source_ref(local_id="p1-04-src-foreign"), slot="source_ref", path="s"
        )
    with pytest.raises(EntityTypeDenied):
        authorize_ref(contour, source_ref(), slot="undeclared_ref", path="undeclared_ref")
