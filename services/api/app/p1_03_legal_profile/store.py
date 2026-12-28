"""Append-only store operations for P1-03 legal profiles."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.p1_03_legal_profile.constants import (
    ALLOWED_AUDIT_EVENT_TYPES,
    ALLOWED_AUDIT_REASON_CODES,
    CONSENT_REQUIRED_BASES,
    SYNTHETIC_MARKER,
)
from app.p1_03_legal_profile.errors import (
    AllowlistDenied,
    ConsentNotFound,
    ConsentRequired,
    CrossTenantDenied,
    ImmutabilityError,
    ProfileNotFound,
    RevokedProfile,
    ScopeIdentityFrozen,
)
from app.p1_03_legal_profile.models import (
    AuditEventRow,
    ConsentRecordRow,
    LegalEntityRegistryRow,
    LegalProfileVersionRow,
)
from app.p1_03_legal_profile.policy import (
    assert_action_status_matrix,
    assert_authoritative_consent,
    assert_no_real_pii,
    assert_profile_window_active,
    assert_recipient_allowed,
    assert_server_scope,
    assert_signer_authority_active,
    try_official_release,
)
from app.p1_03_legal_profile.registry import assert_registry_allows_profile
from app.p1_03_legal_profile.schemas import ConsentVersion, LegalProfile, ServerScope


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
            "consent_id": row.consent_id,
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
    organization_id: str | None = None,
    profile_id: str | None = None,
    version_record_id: str | None = None,
    detail_code: str = "REGISTRY_OK",
) -> None:
    if event_type not in ALLOWED_AUDIT_EVENT_TYPES:
        raise AllowlistDenied(f"audit event_type not allowlisted: {event_type!r}")
    if detail_code not in ALLOWED_AUDIT_REASON_CODES:
        raise AllowlistDenied(f"audit detail_code not allowlisted: {detail_code!r}")
    session.add(
        AuditEventRow(
            event_type=event_type,
            profile_id=profile_id,
            version_record_id=version_record_id,
            tenant_id=tenant_id,
            organization_id=organization_id,
            detail_code=detail_code,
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
        consent_id=profile.consent_id,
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


def load_consent(
    session: Session,
    *,
    consent_id: str,
    consent_version: str,
) -> ConsentVersion:
    """Load authoritative consent from store — never trust client-supplied objects."""
    stmt = select(ConsentRecordRow).where(
        ConsentRecordRow.consent_id == consent_id,
        ConsentRecordRow.consent_version == consent_version,
    )
    row = session.scalars(stmt).first()
    if row is None:
        raise ConsentNotFound(f"{consent_id}/{consent_version}")
    return ConsentVersion(
        consent_id=row.consent_id,
        consent_version=row.consent_version,
        tenant_id=row.tenant_id,
        organization_id=row.organization_id,
        subject_id=row.subject_id,
        purpose=row.purpose,
        status=row.status,  # type: ignore[arg-type]
        issued_at=row.issued_at,
        revoked_at=row.revoked_at,
        expires_at=row.expires_at,
        synthetic_marker=SYNTHETIC_MARKER,
        is_synthetic=True,
    )


def commit_profile(
    session: Session,
    profile: LegalProfile,
    *,
    scope: ServerScope,
    now: datetime | None = None,
) -> LegalProfile:
    """Commit a new immutable version (append-only).

    Re-validates payload, server scope, and live registry at the store boundary.
    """
    if scope is None:
        raise AllowlistDenied("ServerScope required at commit boundary")
    # Always re-run Pydantic validation — never trust a mutated in-memory object.
    profile = LegalProfile.model_validate(profile.model_dump(mode="python"))
    assert_server_scope(profile, scope)
    assert_no_real_pii(profile.profile_id, profile.purpose, profile.data_category)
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
            raise ImmutabilityError(f"previous_version_id must be {expected_prev!r}")
        # Forbid changing tenant_id / organization_id on subsequent versions.
        if profile.tenant_id != latest.tenant_id or profile.organization_id != latest.organization_id:
            raise ScopeIdentityFrozen(
                "tenant_id and organization_id are frozen after version 1"
            )

    assert_registry_allows_profile(session, profile, now=now)

    if profile.commit_state in {"REVOKED", "EXPIRED"}:
        to_store = profile
        event_type = (
            "profile_revoked" if profile.commit_state == "REVOKED" else "profile_expired"
        )
        detail = (
            profile.revocation_reason
            if profile.revocation_reason in ALLOWED_AUDIT_REASON_CODES
            else "SYNTHETIC_OWNER_REVOKE"
        )
    else:
        to_store = LegalProfile.model_validate(
            {**profile.model_dump(mode="python"), "commit_state": "COMMITTED"}
        )
        event_type = "profile_committed"
        detail = "VERSION_COMMIT"

    vrid = _version_record_id(to_store.profile_id, to_store.version)
    row = _profile_to_row(to_store, version_record_id=vrid)
    try:
        with session.begin_nested():
            session.add(row)
            session.flush()
    except (IntegrityError, DBAPIError) as exc:
        raise ImmutabilityError(
            f"duplicate (profile_id, version) rejected: {to_store.profile_id}@v{to_store.version}"
        ) from exc

    _audit(
        session,
        event_type=event_type,
        tenant_id=to_store.tenant_id,
        organization_id=to_store.organization_id,
        profile_id=to_store.profile_id,
        version_record_id=vrid,
        detail_code=detail if detail in ALLOWED_AUDIT_REASON_CODES else "VERSION_COMMIT",
    )
    return to_store


def mutate_committed_in_place(
    session: Session,
    profile_id: str,
    version: int,
    **_fields: object,
) -> None:
    row = get_version_row(session, profile_id, version)
    if row is None:
        raise ProfileNotFound(f"{profile_id}@v{version}")
    if row.commit_state in {"COMMITTED", "REVOKED", "EXPIRED"}:
        raise ImmutabilityError("committed profile versions cannot be mutated in place")
    raise ImmutabilityError("in-place mutation is forbidden for P1-03 profiles")


def delete_committed_version(
    session: Session,
    profile_id: str,
    version: int,
) -> None:
    row = get_version_row(session, profile_id, version)
    if row is None:
        raise ProfileNotFound(f"{profile_id}@v{version}")
    if row.commit_state in {"COMMITTED", "REVOKED", "EXPIRED"}:
        raise ImmutabilityError("committed profile versions cannot be deleted in place")
    raise ImmutabilityError("deletion of profile versions is forbidden")


def revoke_profile(
    session: Session,
    profile_id: str,
    *,
    scope: ServerScope,
    reason: str,
    now: datetime | None = None,
) -> LegalProfile:
    """Append a REVOKED version; does NOT alter LegalEntity registry registration."""
    if reason not in ALLOWED_AUDIT_REASON_CODES:
        raise AllowlistDenied(f"revocation reason not allowlisted: {reason!r}")

    latest = get_latest_row(session, profile_id)
    if latest is None:
        raise ProfileNotFound(profile_id)
    if latest.tenant_id != scope.tenant_id:
        raise CrossTenantDenied("cross-tenant revoke denied")
    if latest.organization_id != scope.organization_id:
        raise ScopeIdentityFrozen("organization mismatch on revoke")

    moment = now or _now()
    # Atomic: LE snapshot + append REVOKED version + LE assert + audit.
    # Failure rolls back; no partial revoke version is left behind.
    with session.begin_nested():
        le_before = session.get(LegalEntityRegistryRow, latest.legal_entity_id)
        le_status_before = None if le_before is None else le_before.status
        le_id_before = None if le_before is None else le_before.legal_entity_id

        current = _row_to_profile(latest)
        payload = {
            **current.model_dump(mode="python"),
            "version": current.version + 1,
            "previous_version_id": latest.version_record_id,
            "commit_state": "REVOKED",
            "revoked_at": moment,
            "revocation_reason": reason,
            "registration_status": "REVOKED",
            "authority_status": "REVOKED",
            "technical_activation_status": "REVOKED",
            "signer_authority": {
                **current.signer_authority.model_dump(mode="python"),
                "status": "REVOKED",
            },
        }
        revoked = LegalProfile.model_validate(payload)
        result = commit_profile(session, revoked, scope=scope, now=moment)

        le_after = session.get(LegalEntityRegistryRow, latest.legal_entity_id)
        le_status_after = None if le_after is None else le_after.status
        le_id_after = None if le_after is None else le_after.legal_entity_id
        if le_status_before != le_status_after or le_id_before != le_id_after:
            raise ImmutabilityError("profile revoke must not alter LegalEntity registry")
        return result


def read_profile_metadata(
    session: Session,
    profile_id: str,
    *,
    scope: ServerScope,
    allow_revoked_audit: bool = False,
) -> LegalProfile:
    """Read draft/committed metadata — does NOT authorize processing/transfer."""
    latest = get_latest_row(session, profile_id)
    if latest is None:
        raise ProfileNotFound(profile_id)
    if latest.tenant_id != scope.tenant_id:
        raise CrossTenantDenied("cross-tenant profile access denied")
    profile = _row_to_profile(latest)
    assert_server_scope(profile, scope)
    if profile.commit_state == "REVOKED":
        if allow_revoked_audit:
            return profile
        raise RevokedProfile("profile revoked")
    return profile


def authorize_processing(
    session: Session,
    profile_id: str,
    *,
    scope: ServerScope,
    consent_id: str | None = None,
    consent_version: str | None = None,
    for_recipient: str | None = None,
    now: datetime | None = None,
) -> LegalProfile:
    """Authorize processing — requires SYNTHETIC_ACTIVE authority + store consent."""
    latest = get_latest_row(session, profile_id)
    if latest is None:
        raise ProfileNotFound(profile_id)
    if latest.tenant_id != scope.tenant_id:
        raise CrossTenantDenied("cross-tenant profile access denied")
    profile = _row_to_profile(latest)
    assert_server_scope(profile, scope)
    assert_profile_window_active(profile, now=now)
    assert_signer_authority_active(profile, now=now)
    assert_action_status_matrix(profile, "authorize_processing")
    assert_registry_allows_profile(session, profile, now=now)

    if for_recipient is not None:
        assert_recipient_allowed(profile, for_recipient)

    if profile.processing_basis in CONSENT_REQUIRED_BASES:
        if not consent_id or not consent_version:
            raise ConsentRequired("consent_id/consent_version required for processing")
        consent = load_consent(
            session, consent_id=consent_id, consent_version=consent_version
        )
        assert_authoritative_consent(profile, consent, now=now)
    elif consent_id or consent_version:
        # If provided, still must resolve from store (never trust client body).
        if not consent_id or not consent_version:
            raise ConsentRequired("partial consent reference rejected")
        consent = load_consent(
            session, consent_id=consent_id, consent_version=consent_version
        )
        assert_authoritative_consent(profile, consent, now=now)

    _audit(
        session,
        event_type="processing_authorized",
        tenant_id=scope.tenant_id,
        organization_id=scope.organization_id,
        profile_id=profile_id,
        detail_code="REGISTRY_OK",
    )
    return profile


def transfer_or_disclose(
    session: Session,
    profile_id: str,
    *,
    scope: ServerScope,
    recipient: str,
    consent_id: str | None = None,
    consent_version: str | None = None,
    now: datetime | None = None,
) -> LegalProfile:
    """Disclose/transfer — requires authorize_processing gates + recipient allowlist."""
    profile = authorize_processing(
        session,
        profile_id,
        scope=scope,
        consent_id=consent_id,
        consent_version=consent_version,
        for_recipient=recipient,
        now=now,
    )
    assert_action_status_matrix(profile, "transfer_or_disclose")
    # Consent-basis transfers must always present a valid store consent.
    if profile.processing_basis in CONSENT_REQUIRED_BASES and (
        not consent_id or not consent_version
    ):
        raise ConsentRequired("consent required for transfer_or_disclose")
    _audit(
        session,
        event_type="disclose",
        tenant_id=scope.tenant_id,
        organization_id=scope.organization_id,
        profile_id=profile_id,
        detail_code="DISCLOSE_ALLOWED",
    )
    return profile


def request_official_release(session: Session, profile_id: str) -> None:
    latest = get_latest_row(session, profile_id)
    if latest is None:
        raise ProfileNotFound(profile_id)
    profile = _row_to_profile(latest)
    try_official_release(profile)


def store_consent(session: Session, consent: ConsentVersion) -> ConsentVersion:
    assert_no_real_pii(consent.consent_id, consent.subject_id, consent.purpose)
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
        organization_id=consent.organization_id,
        detail_code="REGISTRY_OK",
    )
    session.flush()
    return consent


def revoke_consent(
    session: Session,
    consent_id: str,
    consent_version: str,
    *,
    scope: ServerScope,
    now: datetime | None = None,
) -> ConsentVersion:
    stmt = select(ConsentRecordRow).where(
        ConsentRecordRow.consent_id == consent_id,
        ConsentRecordRow.consent_version == consent_version,
    )
    row = session.scalars(stmt).first()
    if row is None:
        raise ConsentNotFound(f"{consent_id}/{consent_version}")
    if row.tenant_id != scope.tenant_id or row.organization_id != scope.organization_id:
        raise CrossTenantDenied("cross-tenant consent revoke denied")
    moment = now or _now()
    row.status = "REVOKED"
    row.revoked_at = moment
    _audit(
        session,
        event_type="consent_revoked",
        tenant_id=row.tenant_id,
        organization_id=row.organization_id,
        detail_code="SYNTHETIC_CONSENT_REVOKE",
    )
    session.flush()
    return load_consent(session, consent_id=consent_id, consent_version=consent_version)


def list_audit(
    session: Session,
    *,
    scope: ServerScope,
    profile_id: str | None = None,
) -> list[AuditEventRow]:
    stmt = select(AuditEventRow).where(
        AuditEventRow.tenant_id == scope.tenant_id,
    )
    if profile_id is not None:
        stmt = stmt.where(AuditEventRow.profile_id == profile_id)
    # Enforce org boundary when organization_id is recorded.
    rows = list(session.scalars(stmt.order_by(AuditEventRow.id.asc())).all())
    return [
        r
        for r in rows
        if r.organization_id is None or r.organization_id == scope.organization_id
    ]


def new_version_from(
    previous: LegalProfile,
    *,
    updates: dict | None = None,
) -> LegalProfile:
    """Build next append-only version with full Pydantic re-validation."""
    prev_id = _version_record_id(previous.profile_id, previous.version)
    payload = previous.model_dump(mode="python")
    payload.update(
        {
            "version": previous.version + 1,
            "previous_version_id": prev_id,
            "commit_state": "DRAFT",
            "revoked_at": None,
            "revocation_reason": None,
        }
    )
    if updates:
        if "signer_authority" in updates and isinstance(updates["signer_authority"], dict):
            sa = {**payload["signer_authority"], **updates["signer_authority"]}
            updates = {**updates, "signer_authority": sa}
        payload.update(updates)
    return LegalProfile.model_validate(payload)


def make_version_record_id(profile_id: str, version: int) -> str:
    return _version_record_id(profile_id, version)


def mint_draft_id(prefix: str = "p1-03") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


# Back-compat alias used by older tests — metadata-only, not processing.
def read_profile(
    session: Session,
    profile_id: str,
    *,
    scope: ServerScope | None = None,
    requester_tenant_id: str | None = None,
    requester_organization_id: str | None = None,
    requester_legal_entity_id: str | None = None,  # noqa: ARG001 — ignored
    for_recipient: str | None = None,
    consent_id: str | None = None,
    consent_version: str | None = None,
    now: datetime | None = None,
    allow_revoked_audit: bool = False,
) -> LegalProfile:
    """Compatibility wrapper.

    - Without recipient/consent refs → ``read_profile_metadata``
    - With recipient or consent refs → ``authorize_processing``
    """
    if scope is None:
        if not requester_tenant_id or not requester_organization_id:
            raise AllowlistDenied("ServerScope required")
        scope = ServerScope(
            tenant_id=requester_tenant_id,
            organization_id=requester_organization_id,
        )
    if for_recipient is not None or consent_id is not None or consent_version is not None:
        return authorize_processing(
            session,
            profile_id,
            scope=scope,
            consent_id=consent_id,
            consent_version=consent_version,
            for_recipient=for_recipient,
            now=now,
        )
    return read_profile_metadata(
        session,
        profile_id,
        scope=scope,
        allow_revoked_audit=allow_revoked_audit,
    )
