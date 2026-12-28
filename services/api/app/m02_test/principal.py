"""Server-issued synthetic principal / session for M02-TEST.

TypedRef is an identifier, not a credential. Session issuance requires a
separate synthetic possession secret per seeded account. HTTP handlers derive
``actor`` / ``tenant_id`` only from a server-verified Bearer token.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.m02_test.constants import COLLIDING_LOCAL_ID, SESSION_TTL_SECONDS
from app.m02_test.models import MembershipRow, SyntheticAccountRow
from app.m02_test.typed_ref import TypedRef, parse_typed_ref

_bearer = HTTPBearer(auto_error=False)


class AuthenticationError(PermissionError):
    """Maps to HTTP 401 — unauthenticated or invalid/unknown session."""

    def __init__(self, code: str = "unauthenticated", message: str = "authentication required") -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class SyntheticPrincipal:
    """Authenticated synthetic principal bound to a server-side session."""

    actor: TypedRef
    tenant_id: str
    organization_issuer: str
    organization_local_id: str

    @property
    def organization_id(self) -> str:
        return self.organization_local_id


@dataclass
class _SessionRecord:
    principal: SyntheticPrincipal
    expires_at: datetime
    revoked: bool = False


class SessionStore:
    """Opaque token → principal registry with expiry and revoke."""

    def __init__(self, *, default_ttl_seconds: int = SESSION_TTL_SECONDS) -> None:
        self._sessions: dict[str, _SessionRecord] = {}
        self._default_ttl_seconds = default_ttl_seconds

    def issue(
        self,
        principal: SyntheticPrincipal,
        *,
        ttl_seconds: int | None = None,
        now: datetime | None = None,
    ) -> str:
        moment = now or datetime.now(timezone.utc)
        ttl = self._default_ttl_seconds if ttl_seconds is None else ttl_seconds
        token = secrets.token_urlsafe(32)
        self._sessions[token] = _SessionRecord(
            principal=principal,
            expires_at=moment + timedelta(seconds=ttl),
            revoked=False,
        )
        return token

    def get(self, token: str, *, now: datetime | None = None) -> SyntheticPrincipal | None:
        if not token:
            return None
        record = self._sessions.get(token)
        if record is None:
            return None
        if record.revoked:
            return None
        moment = now or datetime.now(timezone.utc)
        expires = record.expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if moment > expires:
            return None
        return record.principal

    def revoke(self, token: str) -> bool:
        record = self._sessions.get(token)
        if record is None:
            return False
        record.revoked = True
        return True

    def force_expire(self, token: str, *, at: datetime | None = None) -> bool:
        """Test helper: mark session as already expired."""
        record = self._sessions.get(token)
        if record is None:
            return False
        moment = at or (datetime.now(timezone.utc) - timedelta(seconds=1))
        record.expires_at = moment
        return True

    def clear(self) -> None:
        self._sessions.clear()


def get_session_store(request: Request) -> SessionStore:
    store = getattr(request.app.state, "session_store", None)
    if store is None:
        store = SessionStore()
        request.app.state.session_store = store
    return store


def _credential_matches(stored: str, provided: str) -> bool:
    if not stored or not provided:
        return False
    return secrets.compare_digest(stored.encode("utf-8"), provided.encode("utf-8"))


def issue_principal_session(
    session: Session,
    store: SessionStore,
    *,
    actor_payload: object,
    credential: str,
    ttl_seconds: int | None = None,
) -> tuple[str, SyntheticPrincipal]:
    """Issue a session only when TypedRef + possession credential match a seeded account."""
    if not credential or not str(credential).strip():
        raise AuthenticationError("credential_required", "synthetic credential is required")

    actor = parse_typed_ref(actor_payload)

    account = (
        session.query(SyntheticAccountRow)
        .filter(
            SyntheticAccountRow.actor_issuer == actor.issuer,
            SyntheticAccountRow.actor_entity_type == actor.entity_type,
            SyntheticAccountRow.actor_local_id == actor.normalized_local_id(),
            SyntheticAccountRow.actor_tenant_id == actor.tenant_id,
        )
        .one_or_none()
    )
    if account is None or not _credential_matches(account.credential, credential):
        # Uniform denial — do not reveal whether TypedRef exists.
        raise AuthenticationError(
            "authentication_failed",
            "invalid synthetic credentials",
        )

    membership = (
        session.query(MembershipRow)
        .filter(
            MembershipRow.actor_issuer == actor.issuer,
            MembershipRow.actor_entity_type == actor.entity_type,
            MembershipRow.actor_local_id == actor.normalized_local_id(),
            MembershipRow.actor_tenant_id == actor.tenant_id,
            MembershipRow.tenant_id == actor.tenant_id,
            MembershipRow.status == "active",
        )
        .first()
    )
    if membership is None:
        raise AuthenticationError(
            "authentication_failed",
            "invalid synthetic credentials",
        )

    principal = SyntheticPrincipal(
        actor=actor,
        tenant_id=actor.tenant_id,
        organization_issuer=membership.organization_issuer,
        organization_local_id=membership.organization_local_id or str(COLLIDING_LOCAL_ID),
    )
    token = store.issue(principal, ttl_seconds=ttl_seconds)
    return token, principal


def require_principal(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)] = None,
) -> SyntheticPrincipal:
    """FastAPI dependency: require a valid, non-expired, non-revoked Bearer token."""
    store = get_session_store(request)
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AuthenticationError("unauthenticated", "Authorization Bearer token required")
    principal = store.get(credentials.credentials)
    if principal is None:
        raise AuthenticationError("invalid_session", "unknown, expired, or revoked session token")
    return principal
