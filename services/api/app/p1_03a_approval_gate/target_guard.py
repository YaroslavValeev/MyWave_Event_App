"""Fail-closed eligibility guards for approval targets owned by another contour.

The gate must refuse create / approve / execute / replay as soon as the owner of
the target says the approved revision is no longer usable. The gate does not
import that owner: the owner registers a guard for its entity type. A guarded
entity type without a registered guard is always denied.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.p1_03a_approval_gate.constants import GUARDED_TARGET_ENTITY_TYPES
from app.p1_03a_approval_gate.errors import TargetGuardDenied


@dataclass(frozen=True)
class GuardedTarget:
    """What the gate is about to approve or execute, as stored server-side."""

    tenant_id: str
    organization_id: str
    event_id: str
    target_object_ref: str
    target_object_version: str
    payload_sha256: str
    ref_issuer: str
    ref_entity_type: str
    ref_local_id: str


TargetGuard = Callable[[Session, GuardedTarget, datetime], None]

_GUARDS: dict[str, TargetGuard] = {}


def register_target_guard(entity_type: str, guard: TargetGuard) -> None:
    if entity_type not in GUARDED_TARGET_ENTITY_TYPES:
        raise TargetGuardDenied(f"entity_type={entity_type!r} is not a guarded target type")
    _GUARDS[entity_type] = guard


def assert_target_guard(session: Session, target: GuardedTarget, *, now: datetime) -> None:
    if target.ref_entity_type not in GUARDED_TARGET_ENTITY_TYPES:
        return
    guard = _GUARDS.get(target.ref_entity_type)
    if guard is None:
        raise TargetGuardDenied(
            f"no guard registered for target type {target.ref_entity_type!r}"
        )
    guard(session, target, now)
