"""Synthetic fixture constants for Org A / Org B (public-repo safe)."""

from __future__ import annotations

from app.m02_test import SYNTHETIC_EVENT_ID

# Shared colliding local_id across two fictional organizations (canonical string).
COLLIDING_LOCAL_ID = "7"

ISSUER_A = "m02-test-issuer-a"
ISSUER_B = "m02-test-issuer-b"
# Alternate issuer in TENANT_A used to prove TypedRef disambiguation when
# local_id collides with RESOURCE_A_LOCAL_ID.
ISSUER_ALT = "m02-test-issuer-alt"
# Second org inside TENANT_A shares issuer A but a distinct organization_id.
# (Proves membership is bound to owning organization_id, not merely tenant.)
ISSUER_A2 = ISSUER_A
ORG_A2_LOCAL_ID = "org-a2-0001"

TENANT_A = "m02-test-tenant-a"
TENANT_B = "m02-test-tenant-b"

ORG_A_NAME = "M02 Synthetic Org Alpha"
ORG_A2_NAME = "M02 Synthetic Org Alpha-Two"
ORG_B_NAME = "M02 Synthetic Org Beta"

# Synthetic users (no PII / no real emails).
USER_A_LOCAL_ID = "u-a-0001"
USER_A2_LOCAL_ID = "u-a2-0001"
USER_B_LOCAL_ID = "u-b-0001"

# Synthetic credentials — proof of possession for /auth/session (not TypedRef).
# Public-repo-safe fixture strings; not production secrets.
CREDENTIAL_A = "m02-synth-cred-alpha-fixture-only"
CREDENTIAL_A2 = "m02-synth-cred-alpha2-fixture-only"
CREDENTIAL_B = "m02-synth-cred-beta-fixture-only"
# P1-03a gate actors (synthetic fixture credentials, not production secrets).
CREDENTIAL_A_AGENT = "m02-synth-cred-alpha-agent-fixture-only"
CREDENTIAL_A_VIEWER = "m02-synth-cred-alpha-viewer-fixture-only"
CREDENTIAL_B_AGENT = "m02-synth-cred-beta-agent-fixture-only"
CREDENTIAL_B_VIEWER = "m02-synth-cred-beta-viewer-fixture-only"
USER_A_AGENT_LOCAL_ID = "u-a-agent-0001"
USER_A_VIEWER_LOCAL_ID = "u-a-viewer-0001"
USER_B_AGENT_LOCAL_ID = "u-b-agent-0001"
USER_B_VIEWER_LOCAL_ID = "u-b-viewer-0001"

# Synthetic resources owned per organization.
RESOURCE_A_LOCAL_ID = "res-a-0001"
RESOURCE_A2_LOCAL_ID = "res-a2-0001"
RESOURCE_B_LOCAL_ID = "res-b-0001"
# Same local_id as RESOURCE_A, different issuer, same tenant — TypedRef collision fixture.
RESOURCE_ALT_LOCAL_ID = RESOURCE_A_LOCAL_ID

# Explicit authority scope for resolve_mapping (not a document resource).
RESOLVE_MAPPING_SCOPE_LOCAL_ID = "scope:resolve_mapping"

# Synthetic person mapping keys (person_id exposed only when confirmed).
PERSON_PENDING_LOCAL_ID = "person-pending-001"
PERSON_CONFIRMED_LOCAL_ID = "person-confirmed-001"

# Confirmation evidence IDs.
EVIDENCE_CONFIRMED_ID = "evidence-confirmed-001"
EVIDENCE_REVOKED_ID = "evidence-revoked-001"

EVENT_ID = SYNTHETIC_EVENT_ID
OTHER_EVENT_ID = "m02-test-evt-other"

# Default session lifetime for synthetic tokens.
SESSION_TTL_SECONDS = 3600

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
