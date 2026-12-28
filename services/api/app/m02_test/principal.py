"""Server-issued synthetic principal / session for M02-TEST.

TypedRef is an identifier, not a credential. HTTP handlers must derive
``actor`` and ``tenant_id`` strictly from a server-verified session token
(``Authorization: Bearer …``). Client-supplied actor/tenant fields are ignored.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.m02_test.constants import COLLIDING_LOCAL_ID
from app.m02_test.models import MembershipRow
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


class SessionStore:
    """Opaque token → principal registry (process-local, synthetic only)."""

    def __init__(self) -> None:
        self._sessions: dict[str, SyntheticPrincipal] = {}

    def issue(self, principal: SyntheticPrincipal) -> str:
        token = secrets.token_urlsafe(32)
        self._sessions[token] = principal
        return token

    def get(self, token: str) -> SyntheticPrincipal | None:
        if not token:
            return None
        return self._sessions.get(token)

    def revoke(self, token: str) -> None:
        self._sessions.pop(token, None)

    def clear(self) -> None:
        self._sessions.clear()


def get_session_store(request: Request) -> SessionStore:
    store = getattr(request.app.state, "session_store", None)
    if store is None:
        store = SessionStore()
        request.app.state.session_store = store
    return store


def issue_principal_session(
    session: Session,
    store: SessionStore,
    *,
    actor_payload: object,
) -> tuple[str, SyntheticPrincipal]:
    """Validate synthetic actor exists with membership, then issue a session.

    Login may select which seeded synthetic account to assume (test harness).
    After issuance, identity is bound to the token and cannot be overridden.
    """
    actor = parse_typed_ref(actor_payload)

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
            "unknown_principal",
            "synthetic principal not found or has no active membership",
        )

    principal = SyntheticPrincipal(
        actor=actor,
        tenant_id=actor.tenant_id,
        organization_issuer=membership.organization_issuer,
        organization_local_id=membership.organization_local_id or str(COLLIDING_LOCAL_ID),
    )
    token = store.issue(principal)
    return token, principal


def require_principal(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)] = None,
) -> SyntheticPrincipal:
    """FastAPI dependency: require a valid Bearer session token."""
    store = get_session_store(request)
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AuthenticationError("unauthenticated", "Authorization Bearer token required")
    principal = store.get(credentials.credentials)
    if principal is None:
        raise AuthenticationError("invalid_session", "unknown or expired session token")
    return principal
