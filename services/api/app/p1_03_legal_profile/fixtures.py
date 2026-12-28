"""Builders for valid synthetic P1-03 profiles (tests & local dry-runs only)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from app.p1_03_legal_profile.constants import (
    CONSENT_VERSION_A,
    LEGAL_ENTITY_A,
    ORG_A,
    PD_OPERATOR_A,
    PROFILE_A_ID,
    PURPOSE_EVENT_OPS,
    RECIPIENT_AUDITOR,
    RECIPIENT_ORG_A,
    SIGNER_A,
    SUBJECT_A,
    SYNTHETIC_MARKER,
    TENANT_A,
)
from app.p1_03_legal_profile.schemas import (
    ConsentVersion,
    EvidenceRef,
    LegalProfile,
    SignerAuthority,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def make_signer(
    *,
    organization_id: str = ORG_A,
    legal_entity_id: str = LEGAL_ENTITY_A,
    status: str = "ACTIVE",
    valid_from: datetime | None = None,
    valid_to: datetime | None = None,
    signer_id: str = SIGNER_A,
) -> SignerAuthority:
    now = _utcnow()
    return SignerAuthority(
        signer_id=signer_id,
        role="SYNTHETIC_LEGAL_SIGNER",
        valid_from=valid_from or (now - timedelta(days=1)),
        valid_to=valid_to or (now + timedelta(days=365)),
        status=status,  # type: ignore[arg-type]
        organization_id=organization_id,
        legal_entity_id=legal_entity_id,
        synthetic_marker=SYNTHETIC_MARKER,
        is_synthetic=True,
    )


def make_evidence(*, issued_at: datetime | None = None) -> list[EvidenceRef]:
    return [
        EvidenceRef(
            evidence_id="p1-03-evidence-charter-001",
            kind="SYNTHETIC_CHARTER",
            issued_at=issued_at or (_utcnow() - timedelta(hours=1)),
            synthetic_marker=SYNTHETIC_MARKER,
            is_synthetic=True,
        )
    ]


def make_consent(
    *,
    tenant_id: str = TENANT_A,
    organization_id: str = ORG_A,
    subject_id: str = SUBJECT_A,
    purpose: str = PURPOSE_EVENT_OPS,
    consent_version: str = CONSENT_VERSION_A,
    status: str = "ACTIVE",
) -> ConsentVersion:
    return ConsentVersion(
        consent_id="p1-03-consent-a",
        consent_version=consent_version,
        tenant_id=tenant_id,
        organization_id=organization_id,
        subject_id=subject_id,
        purpose=purpose,
        status=status,  # type: ignore[arg-type]
        issued_at=_utcnow() - timedelta(hours=2),
        synthetic_marker=SYNTHETIC_MARKER,
        is_synthetic=True,
    )


def make_profile(**overrides: Any) -> LegalProfile:
    """Build a minimal valid synthetic profile (defaults: DRAFT / UNKNOWN statuses)."""
    now = _utcnow()
    base: dict[str, Any] = {
        "profile_id": PROFILE_A_ID,
        "version": 1,
        "previous_version_id": None,
        "legal_entity_id": LEGAL_ENTITY_A,
        "organization_id": ORG_A,
        "tenant_id": TENANT_A,
        "pd_operator_id": PD_OPERATOR_A,
        "subject_id": SUBJECT_A,
        "processing_basis": "SYNTHETIC_CONTRACT",
        "purpose": PURPOSE_EVENT_OPS,
        "retention_period": "P365D",
        "allowed_recipients": [RECIPIENT_ORG_A, RECIPIENT_AUDITOR],
        "data_category": "SYNTHETIC_EVENT_META",
        "consent_version": None,
        "signer_authority": make_signer(),
        "valid_from": now - timedelta(days=1),
        "valid_to": now + timedelta(days=180),
        "evidence_refs": make_evidence(),
        "registration_status": "UNKNOWN",
        "accreditation_status": "UNKNOWN",
        "authority_status": "UNKNOWN",
        "pd_operator_status": "UNKNOWN",
        "technical_activation_status": "UNKNOWN",
        "synthetic_marker": SYNTHETIC_MARKER,
        "is_synthetic": True,
        "official_release_forbidden": True,
        "commit_state": "DRAFT",
    }
    if "signer_authority" in overrides and isinstance(overrides["signer_authority"], dict):
        overrides["signer_authority"] = make_signer(**overrides["signer_authority"])
    base.update(overrides)
    return LegalProfile.model_validate(base)


def make_fully_active_synthetic_profile(**overrides: Any) -> LegalProfile:
    """100% complete synthetic profile with all five statuses SYNTHETIC_ACTIVE."""
    defaults = {
        "processing_basis": "SYNTHETIC_CONSENT",
        "consent_version": CONSENT_VERSION_A,
        "registration_status": "SYNTHETIC_ACTIVE",
        "accreditation_status": "SYNTHETIC_ACTIVE",
        "authority_status": "SYNTHETIC_ACTIVE",
        "pd_operator_status": "SYNTHETIC_ACTIVE",
        "technical_activation_status": "SYNTHETIC_ACTIVE",
        "signer_authority": make_signer(status="ACTIVE"),
    }
    defaults.update(overrides)
    return make_profile(**defaults)
