"""Event-scoped medical flag projection for participant lists.

Provisional rule: only EVENT_WRITE_ROLES (organizer+) may see the boolean.
Everyone else receives null (= unknown), never a silent false.
This is not a full medical ACL matrix — revoke/calendar grants remain separate.
"""

from __future__ import annotations

from app.domain.roles import EVENT_WRITE_ROLES, parse_role
from app.models.user import User


def may_view_event_medical(actor: User) -> bool:
    """Provisional event-staff check until a finer matrix is approved."""
    try:
        return parse_role(actor.role) in EVENT_WRITE_ROLES
    except ValueError:
        return False


def project_medical_flag(value: object, *, allowed: bool) -> bool | None:
    """Return a boolean only when allowed and the source value is a real bool."""
    if not allowed:
        return None
    return value if type(value) is bool else None
