"""Minimal synthetic registry: LegalEntity ↔ Org ↔ PDOperator ↔ Authority + Evidence."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.p1_03_legal_profile.constants import (
    ACTIVE_STATUS,
    EVIDENCE_CHARTER_A,
    EVIDENCE_CHARTER_B,
    EVIDENCE_POA_A,
    LEGAL_ENTITY_A,
    LEGAL_ENTITY_B,
    ORG_A,
    ORG_B,
    PD_OPERATOR_A,
    PD_OPERATOR_B,
    SIGNER_A,
    SIGNER_B,
    SYNTHETIC_MARKER,
    TENANT_A,
    TENANT_B,
)
from app.p1_03_legal_profile.errors import EntityLinkRejected, EvidenceRejected
from app.p1_03_legal_profile.models import (
    AuthorityRegistryRow,
    EntityLinkRegistryRow,
    EvidenceRegistryRow,
    LegalEntityRegistryRow,
    OrganizationRegistryRow,
    PDOperatorRegistryRow,
)
from app.p1_03_legal_profile.schemas import LegalProfile


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def seed_synthetic_registry(session: Session) -> None:
    """Idempotent seed of allowlisted registry entities for fixtures/tests."""
    now = _utcnow()
    entities = (
        (LEGAL_ENTITY_A, ACTIVE_STATUS),
        (LEGAL_ENTITY_B, ACTIVE_STATUS),
    )
    for eid, status in entities:
        if session.get(LegalEntityRegistryRow, eid) is None:
            session.add(
                LegalEntityRegistryRow(
                    legal_entity_id=eid,
                    status=status,
                    synthetic_marker=SYNTHETIC_MARKER,
                    is_synthetic=True,
                )
            )

    orgs = (
        (ORG_A, TENANT_A),
        (ORG_B, TENANT_B),
    )
    for oid, tid in orgs:
        if session.get(OrganizationRegistryRow, oid) is None:
            session.add(
                OrganizationRegistryRow(
                    organization_id=oid,
                    tenant_id=tid,
                    status=ACTIVE_STATUS,
                    synthetic_marker=SYNTHETIC_MARKER,
                    is_synthetic=True,
                )
            )

    for pdid in (PD_OPERATOR_A, PD_OPERATOR_B):
        if session.get(PDOperatorRegistryRow, pdid) is None:
            session.add(
                PDOperatorRegistryRow(
                    pd_operator_id=pdid,
                    status=ACTIVE_STATUS,
                    synthetic_marker=SYNTHETIC_MARKER,
                    is_synthetic=True,
                )
            )

    links = (
        (LEGAL_ENTITY_A, ORG_A, PD_OPERATOR_A, TENANT_A),
        (LEGAL_ENTITY_B, ORG_B, PD_OPERATOR_B, TENANT_B),
    )
    for le, org, pd, tid in links:
        existing = session.scalars(
            select(EntityLinkRegistryRow).where(
                EntityLinkRegistryRow.legal_entity_id == le,
                EntityLinkRegistryRow.organization_id == org,
                EntityLinkRegistryRow.pd_operator_id == pd,
                EntityLinkRegistryRow.tenant_id == tid,
            )
        ).first()
        if existing is None:
            session.add(
                EntityLinkRegistryRow(
                    legal_entity_id=le,
                    organization_id=org,
                    pd_operator_id=pd,
                    tenant_id=tid,
                    status=ACTIVE_STATUS,
                    synthetic_marker=SYNTHETIC_MARKER,
                    is_synthetic=True,
                )
            )

    authorities = (
        (SIGNER_A, ORG_A, LEGAL_ENTITY_A, TENANT_A),
        (SIGNER_B, ORG_B, LEGAL_ENTITY_B, TENANT_B),
    )
    for signer, org, le, tid in authorities:
        existing = session.scalars(
            select(AuthorityRegistryRow).where(
                AuthorityRegistryRow.signer_id == signer,
                AuthorityRegistryRow.organization_id == org,
            )
        ).first()
        if existing is None:
            session.add(
                AuthorityRegistryRow(
                    signer_id=signer,
                    role="SYNTHETIC_LEGAL_SIGNER",
                    organization_id=org,
                    legal_entity_id=le,
                    tenant_id=tid,
                    status=ACTIVE_STATUS,
                    valid_from=now - timedelta(days=30),
                    valid_to=now + timedelta(days=365),
                    synthetic_marker=SYNTHETIC_MARKER,
                    is_synthetic=True,
                )
            )

    evidence = (
        (EVIDENCE_CHARTER_A, "SYNTHETIC_CHARTER", LEGAL_ENTITY_A, ORG_A, TENANT_A, ACTIVE_STATUS),
        (EVIDENCE_POA_A, "SYNTHETIC_POWER_OF_ATTORNEY", LEGAL_ENTITY_A, ORG_A, TENANT_A, ACTIVE_STATUS),
        (EVIDENCE_CHARTER_B, "SYNTHETIC_CHARTER", LEGAL_ENTITY_B, ORG_B, TENANT_B, ACTIVE_STATUS),
    )
    for eid, kind, le, org, tid, status in evidence:
        if session.get(EvidenceRegistryRow, eid) is None:
            session.add(
                EvidenceRegistryRow(
                    evidence_id=eid,
                    kind=kind,
                    status=status,
                    issued_at=now - timedelta(days=7),
                    legal_entity_id=le,
                    organization_id=org,
                    tenant_id=tid,
                    synthetic_marker=SYNTHETIC_MARKER,
                    is_synthetic=True,
                )
            )
    session.flush()


def assert_registry_allows_profile(session: Session, profile: LegalProfile) -> None:
    """Unknown / revoked / mismatched registry entries cannot activate a profile."""
    le = session.get(LegalEntityRegistryRow, profile.legal_entity_id)
    if le is None or le.status != ACTIVE_STATUS:
        raise EntityLinkRejected(f"unknown or inactive legal_entity_id={profile.legal_entity_id!r}")

    org = session.get(OrganizationRegistryRow, profile.organization_id)
    if org is None or org.status != ACTIVE_STATUS:
        raise EntityLinkRejected(f"unknown or inactive organization_id={profile.organization_id!r}")
    if org.tenant_id != profile.tenant_id:
        raise EntityLinkRejected("organization tenant mismatch in registry")

    pd = session.get(PDOperatorRegistryRow, profile.pd_operator_id)
    if pd is None or pd.status != ACTIVE_STATUS:
        raise EntityLinkRejected(f"unknown or inactive pd_operator_id={profile.pd_operator_id!r}")

    link = session.scalars(
        select(EntityLinkRegistryRow).where(
            EntityLinkRegistryRow.legal_entity_id == profile.legal_entity_id,
            EntityLinkRegistryRow.organization_id == profile.organization_id,
            EntityLinkRegistryRow.pd_operator_id == profile.pd_operator_id,
            EntityLinkRegistryRow.tenant_id == profile.tenant_id,
            EntityLinkRegistryRow.status == ACTIVE_STATUS,
        )
    ).first()
    if link is None:
        raise EntityLinkRejected(
            "broken LegalEntity↔Organization↔PDOperator link"
        )

    auth = session.scalars(
        select(AuthorityRegistryRow).where(
            AuthorityRegistryRow.signer_id == profile.signer_authority.signer_id,
            AuthorityRegistryRow.organization_id == profile.organization_id,
            AuthorityRegistryRow.legal_entity_id == profile.legal_entity_id,
            AuthorityRegistryRow.status == ACTIVE_STATUS,
        )
    ).first()
    if auth is None:
        raise EntityLinkRejected("signer not registered as active authority")

    for ref in profile.evidence_refs:
        row = session.get(EvidenceRegistryRow, ref.evidence_id)
        if row is None:
            raise EvidenceRejected(f"unknown evidence_id={ref.evidence_id!r}")
        if row.status == "REVOKED":
            raise EvidenceRejected(f"revoked evidence_id={ref.evidence_id!r}")
        if row.status != ACTIVE_STATUS:
            raise EvidenceRejected(f"inactive evidence_id={ref.evidence_id!r}")
        if row.kind != ref.kind:
            raise EvidenceRejected("evidence kind mismatch vs registry")
        if row.legal_entity_id != profile.legal_entity_id:
            raise EvidenceRejected("evidence legal_entity mismatch")
        if row.organization_id != profile.organization_id:
            raise EvidenceRejected("evidence organization mismatch")
        if row.tenant_id != profile.tenant_id:
            raise EvidenceRejected("evidence tenant mismatch")


def get_legal_entity_status(session: Session, legal_entity_id: str) -> str | None:
    row = session.get(LegalEntityRegistryRow, legal_entity_id)
    return None if row is None else row.status


def revoke_evidence(session: Session, evidence_id: str) -> None:
    row = session.get(EvidenceRegistryRow, evidence_id)
    if row is None:
        raise EvidenceRejected(f"unknown evidence_id={evidence_id!r}")
    row.status = "REVOKED"
    session.flush()


def break_entity_link(
    session: Session,
    *,
    legal_entity_id: str,
    organization_id: str,
    pd_operator_id: str,
    tenant_id: str,
) -> None:
    link = session.scalars(
        select(EntityLinkRegistryRow).where(
            EntityLinkRegistryRow.legal_entity_id == legal_entity_id,
            EntityLinkRegistryRow.organization_id == organization_id,
            EntityLinkRegistryRow.pd_operator_id == pd_operator_id,
            EntityLinkRegistryRow.tenant_id == tenant_id,
        )
    ).first()
    if link is None:
        raise EntityLinkRejected("link not found")
    link.status = "REVOKED"
    session.flush()
