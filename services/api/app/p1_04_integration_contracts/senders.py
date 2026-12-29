"""Who is talking to the inbox: server-side registry of transport senders.

An envelope names its own producer, tenant and issuer, so its content proves
nothing about who sent it. The identity comes only from an opaque credential the
server issued. This is a synthetic stand-in, not message signing.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass

from app.p1_04_integration_contracts.errors import SenderDenied
from app.p1_04_integration_contracts.hashing import sha256_hex
from app.p1_04_integration_contracts.schemas import IntegrationEnvelope


@dataclass(frozen=True)
class SenderIdentity:
    producer: str
    tenant_id: str
    issuer: str


class SenderRegistry:
    """Opaque credential → sender. Only credential digests are kept."""

    def __init__(self) -> None:
        self._senders: dict[str, SenderIdentity] = {}

    def issue(self, identity: SenderIdentity) -> str:
        credential = secrets.token_urlsafe(32)
        self._senders[sha256_hex(credential)] = identity
        return credential

    def revoke(self, credential: str) -> None:
        self._senders.pop(sha256_hex(credential), None)

    def authenticate(self, credential: str) -> SenderIdentity:
        identity = (
            self._senders.get(sha256_hex(credential))
            if isinstance(credential, str) and credential
            else None
        )
        if identity is None:
            raise SenderDenied("unknown or revoked sender credential")
        return identity


def authorize_sender(identity: SenderIdentity, envelope: IntegrationEnvelope) -> None:
    """The authenticated sender may only speak for its own producer and contour."""
    claimed = SenderIdentity(envelope.producer, envelope.tenant_id, envelope.issuer)
    if claimed != identity:
        raise SenderDenied("envelope speaks for another producer, tenant or issuer")
