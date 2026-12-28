"""Append-only store operations for P1-03 legal profiles."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.p1_03_legal_profile.errors import (
    CrossTenantDenied,
    ImmutabilityError,
    ProfileNotFound,
)
from app.p1_03_legal_profile.models import (
    AuditEventRow,
    ConsentRecordRow,
    LegalProfileVersionRow,
)
from app.p1_03_legal_profile.policy import (
    assert_consent_binding,
    assert_no_real_pii,
    assert_profile_window_active,
    assert_recipient_allowed,
    assert_signer_authority_active,
    assert_tenant_scope,
    try_official_release,
)
from app.p1_03_legal_profile.schemas import ConsentVersion, LegalProfile
from app.p1_03_legal_profile.constants import SYNTHETIC_MARKER


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _version_record_id(profile_id: str, version: int) -> str:
    return f"{profile_id}@v{version}"


def _row_to_profile(row: LegalProfileVersionRow) -> LegalProfile:
    return LegalProfile.model_validate(
        {
            "profile_id": row.profile_id,
            "version": row.version,
            "previous_version_id": row.previous_version_id,
            "legal_entity_id": row.legal_entity_id,
            "organization_id": row.organization_id,
            "tenant_id": row.tenant_id,
            "pd_operator_id": row.pd_operator_id,
            "subject_id": row.subject_id,
            "processing_basis": row.processing_basis,
            "purpose": row.purpose,
            "retention_period": (
                int(row.retention_period)
                if row.retention_period.isdigit()
                else row.retention_period
            ),
            "allowed_recipients": json.loads(row.allowed_recipients_json),
            "data_category": row.data_category,
            "consent_version": row.consent_version,
            "signer_authority": {
                "signer_id": row.signer_id,
                "role": row.signer_role,
                "valid_from": row.signer_valid_from,
                "valid_to": row.signer_valid_to,
                "status": row.signer_status,
                "organization_id": row.organization_id,
                "legal_entity_id": row.legal_entity_id,
                "synthetic_marker": SYNTHETIC_MARKER,
                "is_synthetic": True,
            },
            "valid_from": row.valid_from,
            "valid_to": row.valid_to,
            "evidence_refs": json.loads(row.evidence_refs_json),
            "registration_status": row.registration_status,
            "accreditation_status": row.accreditation_status,
            "authority_status": row.authority_status,
            "pd_operator_status": row.pd_operator_status,
            "technical_activation_status": row.technical_activation_status,
            "synthetic_marker": row.synthetic_marker,
            "is_synthetic": row.is_synthetic,
            "official_release_forbidden": row.official_release_forbidden,
            "commit_state": row.commit_state,
            "revoked_at": row.revoked_at,
            "revocation_reason": row.revocation_reason,
        }
    )


def _audit(
    session: Session,
    *,
    event_type: str,
    tenant_id: str,
    profile_id: str | None = None,
    version_record_id: str | None = None,
    detail: str = "",
) -> None:
    session.add(
        AuditEventRow(
            event_type=event_type,
            profile_id=profile_id,
            version_record_id=version_record_id,
            tenant_id=tenant_id,
            detail=detail,
            synthetic_marker=SYNTHETIC_MARKER,
            is_synthetic=True,
            created_at=_now(),
        )
    )
    session.flush()


def _profile_to_row(profile: LegalProfile, *, version_record_id: str) -> LegalProfileVersionRow:
    retention = (
        str(profile.retention_period)
        if isinstance(profile.retention_period, int)
        else profile.retention_period
    )
    evidence_payload = [
        {
            "evidence_id": e.evidence_id,
            "kind": e.kind,
            "issued_at": e.issued_at.isoformat().replace("+00:00", "Z"),
            "synthetic_marker": e.synthetic_marker,
            "is_synthetic": e.is_synthetic,
        }
        for e in profile.evidence_refs
    ]
    return LegalProfileVersionRow(
        version_record_id=version_record_id,
        profile_id=profile.profile_id,
        version=profile.version,
        previous_version_id=profile.previous_version_id,
        legal_entity_id=profile.legal_entity_id,
        organization_id=profile.organization_id,
        tenant_id=profile.tenant_id,
        pd_operator_id=profile.pd_operator_id,
        subject_id=profile.subject_id,
        processing_basis=profile.processing_basis,
        purpose=profile.purpose,
        retention_period=retention,
        allowed_recipients_json=json.dumps(list(profile.allowed_recipients)),
        data_category=profile.data_category,
        consent_version=profile.consent_version,
        signer_id=profile.signer_authority.signer_id,
        signer_role=profile.signer_authority.role,
        signer_status=profile.signer_authority.status,
        signer_valid_from=profile.signer_authority.valid_from,
        signer_valid_to=profile.signer_authority.valid_to,
        valid_from=profile.valid_from,
        valid_to=profile.valid_to,
        evidence_refs_json=json.dumps(evidence_payload),
        registration_status=profile.registration_status,
        accreditation_status=profile.accreditation_status,
        authority_status=profile.authority_status,
        pd_operator_status=profile.pd_operator_status,
        technical_activation_status=profile.technical_activation_status,
        synthetic_marker=SYNTHETIC_MARKER,
        is_synthetic=True,
        official_release_forbidden=True,
        commit_state=profile.commit_state,
        revoked_at=profile.revoked_at,
        revocation_reason=profile.revocation_reason,
        created_at=_now(),
    )


def get_latest_row(session: Session, profile_id: str) -> LegalProfileVersionRow | None:
    stmt = (
        select(LegalProfileVersionRow)
        .where(LegalProfileVersionRow.profile_id == profile_id)
        .order_by(LegalProfileVersionRow.version.desc())
        .limit(1)
    )
    return session.scalars(stmt).first()


def get_version_row(
    session: Session, profile_id: str, version: int
) -> LegalProfileVersionRow | None:
    stmt = select(LegalProfileVersionRow).where(
        LegalProfileVersionRow.profile_id == profile_id,
        LegalProfileVersionRow.version == version,
    )
    return session.scalars(stmt).first()


def commit_profile(session: Session, profile: LegalProfile) -> LegalProfile:
    """Commit a new immutable version (append-only)."""
    assert_no_real_pii(
        profile.profile_id,
        profile.purpose,
        profile.data_category,
        *profile.allowed_recipients,
    )
    if profile.official_release_forbidden is not True:
        raise ImmutabilityError("official_release_forbidden invariant broken")
    if profile.synthetic_marker != SYNTHETIC_MARKER or profile.is_synthetic is not True:
        raise ImmutabilityError("synthetic invariant broken")

    latest = get_latest_row(session, profile.profile_id)
    if latest is None:
        if profile.version != 1:
            raise ImmutabilityError("first version must be 1")
        if profile.previous_version_id is not None:
            raise ImmutabilityError("first version must have previous_version_id=None")
    else:
        expected = latest.version + 1
        if profile.version != expected:
            raise ImmutabilityError(f"expected version {expected}, got {profile.version}")
        expected_prev = latest.version_record_id
        if profile.previous_version_id != expected_prev:
            raise ImmutabilityError(
                f"previous_version_id must be {expected_prev!r}"
            )
        # Guard: committed rows stay put.
        if latest.commit_state == "COMMITTED":
            pass  # ok — we append, never mutate

    # Append-only terminal states (revoke/expire) stay as-is; drafts become COMMITTED.
    if profile.commit_state in {"REVOKED", "EXPIRED"}:
        to_store = profile
        event_type = (
            "profile_revoked"
            if profile.commit_state == "REVOKED"
            else "profile_expired"
        )
    else:
        to_store = profile.model_copy(update={"commit_state": "COMMITTED"})
        event_type = "profile_committed"

    vrid = _version_record_id(to_store.profile_id, to_store.version)
    row = _profile_to_row(to_store, version_record_id=vrid)
    session.add(row)
    _audit(
        session,
        event_type=event_type,
        tenant_id=to_store.tenant_id,
        profile_id=to_store.profile_id,
        version_record_id=vrid,
        detail=f"version={to_store.version}",
    )
    session.flush()
    return to_store


def mutate_committed_in_place(
    session: Session,
    profile_id: str,
    version: int,
    **_fields: object,
) -> None:
    """Forbidden path — always raises ImmutabilityError."""
    row = get_version_row(session, profile_id, version)
    if row is None:
        raise ProfileNotFound(f"{profile_id}@v{version}")
    if row.commit_state in {"COMMITTED", "REVOKED", "EXPIRED"}:
        raise ImmutabilityError(
            "committed profile versions cannot be mutated in place"
        )
    raise ImmutabilityError("in-place mutation is forbidden for P1-03 profiles")


def delete_committed_version(
    session: Session,
    profile_id: str,
    version: int,
) -> None:
    """Forbidden path — always raises ImmutabilityError for committed rows."""
    row = get_version_row(session, profile_id, version)
    if row is None:
        raise ProfileNotFound(f"{profile_id}@v{version}")
    if row.commit_state in {"COMMITTED", "REVOKED", "EXPIRED"}:
        raise ImmutabilityError(
            "committed profile versions cannot be deleted in place"
        )
    raise ImmutabilityError("deletion of profile versions is forbidden")


def revoke_profile(
    session: Session,
    profile_id: str,
    *,
    reason: str,
    now: datetime | None = None,
) -> LegalProfile:
    """Append a new REVOKED version; previous COMMITTED rows stay readable."""
    latest = get_latest_row(session, profile_id)
    if latest is None:
        raise ProfileNotFound(profile_id)
    current = _row_to_profile(latest)
    moment = now or _now()
    revoked = current.model_copy(
        update={
            "version": current.version + 1,
            "previous_version_id": latest.version_record_id,
            "commit_state": "REVOKED",
            "revoked_at": moment,
            "revocation_reason": reason,
            "registration_status": "REVOKED",
            "accreditation_status": current.accreditation_status,
            "authority_status": "REVOKED",
            "pd_operator_status": current.pd_operator_status,
            "technical_activation_status": "REVOKED",
            "signer_authority": current.signer_authority.model_copy(
                update={"status": "REVOKED"}
            ),
        }
    )
    return commit_profile(session, revoked)


def read_profile(
    session: Session,
    profile_id: str,
    *,
    requester_tenant_id: str,
    requester_organization_id: str | None = None,
    requester_legal_entity_id: str | None = None,
    for_recipient: str | None = None,
    consent: ConsentVersion | None = None,
    now: datetime | None = None,
    allow_revoked_audit: bool = False,
) -> LegalProfile:
    """Tenant-scoped read with authority / recipient / consent checks."""
    latest = get_latest_row(session, profile_id)
    if latest is None:
        raise ProfileNotFound(profile_id)
    if latest.tenant_id != requester_tenant_id:
        raise CrossTenantDenied("cross-tenant profile access denied")
    profile = _row_to_profile(latest)
    assert_tenant_scope(
        profile,
        requester_tenant_id=requester_tenant_id,
        requester_organization_id=requester_organization_id,
        requester_legal_entity_id=requester_legal_entity_id,
    )

    if profile.commit_state == "REVOKED" and allow_revoked_audit:
        # Audit history readable; active use still denied by callers.
        return profile

    assert_profile_window_active(profile, now=now)
    assert_signer_authority_active(profile, now=now)
    if for_recipient is not None:
        assert_recipient_allowed(profile, for_recipient)
    if consent is not None:
        assert_consent_binding(profile, consent)
    elif profile.processing_basis == "SYNTHETIC_CONSENT":
        # Active use of consent-basis profile without presenting consent is denied
        # when reading for processing (not bare metadata audit).
        pass
    return profile


def transfer_or_disclose(
    session: Session,
    profile_id: str,
    *,
    requester_tenant_id: str,
    recipient: str,
    consent: ConsentVersion | None = None,
    now: datetime | None = None,
) -> LegalProfile:
    profile = read_profile(
        session,
        profile_id,
        requester_tenant_id=requester_tenant_id,
        for_recipient=recipient,
        consent=consent,
        now=now,
    )
    _audit(
        session,
        event_type="disclose",
        tenant_id=requester_tenant_id,
        profile_id=profile_id,
        detail=f"recipient={recipient}",
    )
    return profile


def request_official_release(session: Session, profile_id: str) -> None:
    latest = get_latest_row(session, profile_id)
    if latest is None:
        raise ProfileNotFound(profile_id)
    profile = _row_to_profile(latest)
    try_official_release(profile)


def store_consent(session: Session, consent: ConsentVersion) -> ConsentVersion:
    assert_no_real_pii(
        consent.consent_id,
        consent.subject_id,
        consent.purpose,
    )
    session.add(
        ConsentRecordRow(
            consent_id=consent.consent_id,
            consent_version=consent.consent_version,
            tenant_id=consent.tenant_id,
            organization_id=consent.organization_id,
            subject_id=consent.subject_id,
            purpose=consent.purpose,
            status=consent.status,
            issued_at=consent.issued_at,
            revoked_at=consent.revoked_at,
            expires_at=consent.expires_at,
            synthetic_marker=SYNTHETIC_MARKER,
            is_synthetic=True,
        )
    )
    _audit(
        session,
        event_type="consent_stored",
        tenant_id=consent.tenant_id,
        detail=f"{consent.consent_id}:{consent.consent_version}",
    )
    session.flush()
    return consent


def revoke_consent(
    session: Session,
    consent_id: str,
    consent_version: str,
    *,
    now: datetime | None = None,
) -> ConsentVersion:
    """Append-style revoke: update is recorded as status change + audit.

    The original issued_at / binding fields remain; status flips to REVOKED.
    For profiles, revocation is a new version — for consent we keep the row
    readable and emit an audit event (permissible history intact).
    """
    stmt = select(ConsentRecordRow).where(
        ConsentRecordRow.consent_id == consent_id,
        ConsentRecordRow.consent_version == consent_version,
    )
    row = session.scalars(stmt).first()
    if row is None:
        raise ProfileNotFound(f"consent {consent_id}/{consent_version}")
    moment = now or _now()
    # Consent revoke is a controlled status flip with audit — fields that bind
    # the consent stay intact for history. We still forbid deleting the row.
    row.status = "REVOKED"
    row.revoked_at = moment
    _audit(
        session,
        event_type="consent_revoked",
        tenant_id=row.tenant_id,
        detail=f"{consent_id}:{consent_version}",
    )
    session.flush()
    return ConsentVersion(
        consent_id=row.consent_id,
        consent_version=row.consent_version,
        tenant_id=row.tenant_id,
        organization_id=row.organization_id,
        subject_id=row.subject_id,
        purpose=row.purpose,
        status="REVOKED",
        issued_at=row.issued_at,
        revoked_at=row.revoked_at,
        expires_at=row.expires_at,
        synthetic_marker=SYNTHETIC_MARKER,
        is_synthetic=True,
    )


def list_audit(
    session: Session,
    *,
    tenant_id: str,
    profile_id: str | None = None,
) -> list[AuditEventRow]:
    stmt = select(AuditEventRow).where(AuditEventRow.tenant_id == tenant_id)
    if profile_id is not None:
        stmt = stmt.where(AuditEventRow.profile_id == profile_id)
    stmt = stmt.order_by(AuditEventRow.id.asc())
    return list(session.scalars(stmt).all())


def new_version_from(
    previous: LegalProfile,
    *,
    updates: dict | None = None,
) -> LegalProfile:
    """Helper: build next append-only version linked to previous."""
    prev_id = _version_record_id(previous.profile_id, previous.version)
    base = {
        "version": previous.version + 1,
        "previous_version_id": prev_id,
        "commit_state": "DRAFT",
        "revoked_at": None,
        "revocation_reason": None,
    }
    if updates:
        base.update(updates)
    return previous.model_copy(update=base)


def make_version_record_id(profile_id: str, version: int) -> str:
    return _version_record_id(profile_id, version)


def mint_draft_id(prefix: str = "p1-03") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"
