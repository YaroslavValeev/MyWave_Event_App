"""Synthetic fixture constants for Org A / Org B (public-repo safe)."""

from __future__ import annotations

from app.m02_test import SYNTHETIC_EVENT_ID

# Shared colliding local_id across two fictional organizations.
COLLIDING_LOCAL_ID = 7

ISSUER_A = "m02-test-issuer-a"
ISSUER_B = "m02-test-issuer-b"

TENANT_A = "m02-test-tenant-a"
TENANT_B = "m02-test-tenant-b"

ORG_A_NAME = "M02 Synthetic Org Alpha"
ORG_B_NAME = "M02 Synthetic Org Beta"

# Synthetic users (no PII / no real emails).
USER_A_LOCAL_ID = "u-a-0001"
USER_B_LOCAL_ID = "u-b-0001"

# Synthetic resources owned per tenant.
RESOURCE_A_LOCAL_ID = "res-a-0001"
RESOURCE_B_LOCAL_ID = "res-b-0001"

# Synthetic person mapping keys (person_id exposed only when confirmed).
PERSON_PENDING_LOCAL_ID = "person-pending-001"
PERSON_CONFIRMED_LOCAL_ID = "person-confirmed-001"

EVENT_ID = SYNTHETIC_EVENT_ID
OTHER_EVENT_ID = "m02-test-evt-other"

ENTITY_TYPES = (
    "person_id",
    "user_id",
    "athlete_id",
    "club_id",
    "organization_id",
    "tenant_id",
    "legal_entity_id",
    "event_id",
    "calendar_event_id",
    "spot_id",
    "installation_id",
    "operator_id",
    "document_id",
)
