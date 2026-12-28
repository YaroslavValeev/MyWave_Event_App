"""P1-02 M02-TEST: Org A / Org B local_id='7' collision and mapping isolation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.orm import Session

from app.m02_test.constants import (
    COLLIDING_LOCAL_ID,
    EVIDENCE_CONFIRMED_ID,
    ISSUER_A,
    ISSUER_B,
    TENANT_A,
    TENANT_B,
)
from app.m02_test.db import create_m02_test_engine, init_m02_test_db, make_session_factory
from app.m02_test.models import (
    ConfirmationEvidenceRow,
    IdMappingRow,
    OrganizationRow,
    OrganizationTenantLinkRow,
)
from app.m02_test.resolution import (
    MappingNotFoundError,
    MappingStatusError,
    PersonIdProtectionError,
    TenantScopeError,
    expose_person_id,
    resolve_mapping,
)
from app.m02_test.seed import org_ref, seed_m02_test_contour
from app.m02_test.typed_ref import BareIdError, parse_typed_ref


@pytest.fixture()
def m02_session():
    engine = create_m02_test_engine("sqlite:///:memory:")
    init_m02_test_db(engine)
    factory = make_session_factory(engine)
    session = factory()
    seed_m02_test_contour(session)
    session.commit()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_org_a_and_org_b_share_local_id_but_distinct_typed_refs(m02_session: Session):
    rows = (
        m02_session.query(OrganizationRow)
        .filter(OrganizationRow.local_id == str(COLLIDING_LOCAL_ID))
        .all()
    )
    assert len(rows) == 2
    ref_a = org_ref(ISSUER_A, TENANT_A)
    ref_b = org_ref(ISSUER_B, TENANT_B)
    assert ref_a.local_id == ref_b.local_id == COLLIDING_LOCAL_ID
    assert ref_a.key() != ref_b.key()


def test_org_tenant_link_table_keeps_concepts_distinct(m02_session: Session):
    links = m02_session.query(OrganizationTenantLinkRow).all()
    assert len(links) >= 2


def test_resolve_org_mapping_tenant_scoped(m02_session: Session):
    result_a = resolve_mapping(
        m02_session,
        source=org_ref(ISSUER_A, TENANT_A).as_dict(),
        requester_tenant_id=TENANT_A,
    )
    result_b = resolve_mapping(
        m02_session,
        source=org_ref(ISSUER_B, TENANT_B).as_dict(),
        requester_tenant_id=TENANT_B,
    )
    assert result_a.target.tenant_id == TENANT_A
    assert result_b.target.tenant_id == TENANT_B


def test_resolve_does_not_leak_other_tenant_mapping(m02_session: Session):
    with pytest.raises(TenantScopeError) as exc:
        resolve_mapping(
            m02_session,
            source=org_ref(ISSUER_A, TENANT_A).as_dict(),
            requester_tenant_id=TENANT_B,
        )
    assert exc.value.code == "access_denied"


def test_bare_id_rejected_for_resolution(m02_session: Session):
    with pytest.raises(BareIdError):
        resolve_mapping(
            m02_session,
            source={"user_id": "7"},
            requester_tenant_id=TENANT_A,
        )


def test_pending_link_rejected_by_default(m02_session: Session):
    with pytest.raises(MappingStatusError) as exc:
        resolve_mapping(
            m02_session,
            source={
                "issuer": ISSUER_A,
                "entity_type": "user_id",
                "local_id": "link-pending-user",
                "tenant_id": TENANT_A,
            },
            requester_tenant_id=TENANT_A,
        )
    assert exc.value.code == "link_not_confirmed"


def test_person_id_not_exposed_when_pending(m02_session: Session):
    result = resolve_mapping(
        m02_session,
        source={
            "issuer": ISSUER_A,
            "entity_type": "user_id",
            "local_id": "link-pending-user",
            "tenant_id": TENANT_A,
        },
        requester_tenant_id=TENANT_A,
        require_confirmed=False,
    )
    with pytest.raises(PersonIdProtectionError):
        expose_person_id(result)


def test_confirmed_without_evidence_rejected(m02_session: Session):
    with pytest.raises(MappingStatusError) as exc:
        resolve_mapping(
            m02_session,
            source={
                "issuer": ISSUER_A,
                "entity_type": "user_id",
                "local_id": "link-confirmed-no-evidence",
                "tenant_id": TENANT_A,
            },
            requester_tenant_id=TENANT_A,
        )
    assert exc.value.code == "confirmation_evidence_missing"


def test_future_confirmed_at_rejected(m02_session: Session):
    with pytest.raises(MappingStatusError) as exc:
        resolve_mapping(
            m02_session,
            source={
                "issuer": ISSUER_A,
                "entity_type": "user_id",
                "local_id": "link-future-confirmed",
                "tenant_id": TENANT_A,
            },
            requester_tenant_id=TENANT_A,
            at=datetime(2026, 6, 15, 12, 0, tzinfo=timezone.utc),
        )
    assert exc.value.code == "confirmation_in_future"


def test_missing_target_rejected(m02_session: Session):
    with pytest.raises(MappingStatusError) as exc:
        resolve_mapping(
            m02_session,
            source={
                "issuer": ISSUER_A,
                "entity_type": "user_id",
                "local_id": "link-missing-target",
                "tenant_id": TENANT_A,
            },
            requester_tenant_id=TENANT_A,
        )
    assert exc.value.code == "target_missing"


def test_revoked_target_rejected(m02_session: Session):
    with pytest.raises(MappingStatusError) as exc:
        resolve_mapping(
            m02_session,
            source={
                "issuer": ISSUER_A,
                "entity_type": "user_id",
                "local_id": "link-revoked-target",
                "tenant_id": TENANT_A,
            },
            requester_tenant_id=TENANT_A,
        )
    assert exc.value.code == "target_revoked"


def test_cross_tenant_target_forbidden(m02_session: Session):
    m02_session.add(
        IdMappingRow(
            issuer=ISSUER_A,
            entity_type="user_id",
            local_id="cross-tenant-target",
            tenant_id=TENANT_A,
            target_issuer=ISSUER_B,
            target_entity_type="person_id",
            target_local_id="leaked-person",
            target_tenant_id=TENANT_B,
            link_status="confirmed",
            confirmed_by="m02-test-operator",
            confirmed_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
            confirmation_evidence_id="evidence-confirmed-001",
            mapping_id="mapping-cross-tenant-target",
        )
    )
    m02_session.commit()
    with pytest.raises(TenantScopeError) as exc:
        resolve_mapping(
            m02_session,
            source={
                "issuer": ISSUER_A,
                "entity_type": "user_id",
                "local_id": "cross-tenant-target",
                "tenant_id": TENANT_A,
            },
            requester_tenant_id=TENANT_A,
        )
    assert exc.value.code == "access_denied"


def test_reused_evidence_from_other_mapping_rejected(m02_session: Session):
    """Evidence bound to mapping A must not confirm mapping B."""
    row = (
        m02_session.query(IdMappingRow)
        .filter(
            IdMappingRow.issuer == ISSUER_A,
            IdMappingRow.entity_type == "user_id",
            IdMappingRow.local_id == "link-confirmed-user",
            IdMappingRow.tenant_id == TENANT_A,
        )
        .one()
    )
    row.confirmation_evidence_id = EVIDENCE_CONFIRMED_ID
    m02_session.commit()
    with pytest.raises(MappingStatusError) as exc:
        resolve_mapping(
            m02_session,
            source={
                "issuer": ISSUER_A,
                "entity_type": "user_id",
                "local_id": "link-confirmed-user",
                "tenant_id": TENANT_A,
            },
            requester_tenant_id=TENANT_A,
        )
    assert exc.value.code == "confirmation_evidence_invalid"


def test_future_evidence_issued_at_rejected(m02_session: Session):
    evidence = (
        m02_session.query(ConfirmationEvidenceRow)
        .filter(ConfirmationEvidenceRow.evidence_id == "evidence-link-confirmed-user")
        .one()
    )
    evidence.issued_at = datetime.now(timezone.utc) + timedelta(days=2)
    m02_session.commit()
    with pytest.raises(MappingStatusError) as exc:
        resolve_mapping(
            m02_session,
            source={
                "issuer": ISSUER_A,
                "entity_type": "user_id",
                "local_id": "link-confirmed-user",
                "tenant_id": TENANT_A,
            },
            requester_tenant_id=TENANT_A,
        )
    assert exc.value.code == "confirmation_evidence_invalid"


def test_evidence_issued_at_column_is_non_nullable():
    column = ConfirmationEvidenceRow.__table__.c.issued_at
    assert column.nullable is False


def test_person_id_exposed_when_confirmed(m02_session: Session):
    result = resolve_mapping(
        m02_session,
        source={
            "issuer": ISSUER_A,
            "entity_type": "user_id",
            "local_id": "link-confirmed-user",
            "tenant_id": TENANT_A,
        },
        requester_tenant_id=TENANT_A,
    )
    person = expose_person_id(result)
    assert person.entity_type == "person_id"


def test_parse_typed_ref_collision_keys_differ():
    a = parse_typed_ref(org_ref(ISSUER_A, TENANT_A).as_dict())
    b = parse_typed_ref(org_ref(ISSUER_B, TENANT_B).as_dict())
    assert a.normalized_local_id() == b.normalized_local_id() == "7"
    assert a != b
