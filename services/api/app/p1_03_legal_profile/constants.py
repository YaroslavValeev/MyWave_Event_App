"""Synthetic fixture constants + strict allowlists for P1-03 (public-repo safe)."""

from __future__ import annotations

SYNTHETIC_MARKER = "SYNTHETIC"

TENANT_A = "p1-03-tenant-a"
TENANT_B = "p1-03-tenant-b"

ORG_A = "p1-03-org-a"
ORG_B = "p1-03-org-b"

LEGAL_ENTITY_A = "p1-03-legal-entity-a"
LEGAL_ENTITY_B = "p1-03-legal-entity-b"

PD_OPERATOR_A = "p1-03-pd-operator-a"
PD_OPERATOR_B = "p1-03-pd-operator-b"

SUBJECT_A = "p1-03-subject-a"
SUBJECT_B = "p1-03-subject-b"

SIGNER_A = "p1-03-signer-a"
SIGNER_B = "p1-03-signer-b"

PROFILE_A_ID = "p1-03-profile-a"
PROFILE_B_ID = "p1-03-profile-b"

CONSENT_ID_A = "p1-03-consent-a"
CONSENT_ID_B = "p1-03-consent-b"

EVIDENCE_CHARTER_A = "p1-03-evidence-charter-001"
EVIDENCE_POA_A = "p1-03-evidence-poa-001"
EVIDENCE_CHARTER_B = "p1-03-evidence-charter-b-001"

PURPOSE_EVENT_OPS = "SYNTHETIC_EVENT_OPS"
PURPOSE_AUDIT = "SYNTHETIC_AUDIT_TRAIL"

RECIPIENT_ORG_A = "SYNTHETIC_RECIPIENT_ORG_A"
RECIPIENT_AUDITOR = "SYNTHETIC_RECIPIENT_AUDITOR"
RECIPIENT_ORG_B = "SYNTHETIC_RECIPIENT_ORG_B"

CONSENT_VERSION_A = "SYNTHETIC-consent-v1-a"
CONSENT_VERSION_B = "SYNTHETIC-consent-v1-b"

# Bases that require consent_version.
CONSENT_REQUIRED_BASES = frozenset({"SYNTHETIC_CONSENT"})

PROCESSING_BASES = (
    "SYNTHETIC_CONSENT",
    "SYNTHETIC_CONTRACT",
    "SYNTHETIC_LEGAL_OBLIGATION",
    "SYNTHETIC_LEGITIMATE_INTEREST",
    "SYNTHETIC_PUBLIC_TASK",
)

DATA_CATEGORIES = (
    "SYNTHETIC_EVENT_META",
    "SYNTHETIC_ORG_META",
    "SYNTHETIC_TECHNICAL_LOG",
    "SYNTHETIC_CONSENT_META",
)

AUTHORIZED_SIGNER_ROLES = frozenset(
    {
        "SYNTHETIC_LEGAL_SIGNER",
        "SYNTHETIC_PD_OFFICER",
        "SYNTHETIC_ORG_ADMIN",
    }
)

# Markers that must always be rejected (real PII out of scope).
REAL_PII_MARKERS = frozenset(
    {
        "REAL_FULL_NAME",
        "REAL_EMAIL",
        "REAL_PHONE",
        "REAL_PASSPORT",
        "REAL_ADDRESS",
        "REAL_SNILS",
        "REAL_INN_PERSON",
    }
)

# Zero retention — forbidden in Pydantic and JSON Schema.
# Compound ISO-8601 zeros (all present components == 0) are also rejected by
# ``is_zero_iso8601_duration``; this enum is the JSON Schema ``not.enum`` list.
ZERO_RETENTION_VALUES = frozenset(
    {
        "P0Y0M0DT0H0M0S",
        "P0Y",
        "P0M",
        "P0W",
        "P0D",
        "PT0H0M0S",
        "P0DT0S",
        "PT0S",
        "PT0H",
        "PT0M",
        "P0DT0H0M0S",
        "P0Y0M0D",
        "P0Y0M0W0D",
        "P0Y0M",
        "P0Y0D",
        "P0M0D",
        "P0W0D",
        "PT0H0M",
        "PT0H0S",
        "PT0M0S",
        "P0DT0H",
        "P0DT0M",
        "P0DT0H0M",
        "P0DT0H0S",
        "P0DT0M0S",
        "P0Y0M0DT0S",
        "P0Y0M0W0DT0H0M0S",
        "P0YT0H0M0S",
        "P0MT0S",
        "P0WT0S",
        0,
    }
)

# Explicit #28 (m02_test) ↔ #29 (p1-03) TypedRef link seeds.
# Mapping is table-driven — never derived by prefix stripping.
M02_ISSUER_A = "m02-test-issuer-a"
M02_ISSUER_B = "m02-test-issuer-b"
M02_TENANT_A = "m02-test-tenant-a"
M02_TENANT_B = "m02-test-tenant-b"
M02_USER_A_LOCAL_ID = "u-a-0001"
M02_USER_B_LOCAL_ID = "u-b-0001"
M02_USER_A_AGENT_LOCAL_ID = "u-a-agent-0001"
M02_USER_A_VIEWER_LOCAL_ID = "u-a-viewer-0001"
M02_USER_B_AGENT_LOCAL_ID = "u-b-agent-0001"
M02_USER_B_VIEWER_LOCAL_ID = "u-b-viewer-0001"
M02_ORG_A_LOCAL_ID = "7"
M02_ORG_B_LOCAL_ID = "7"
M02_EVENT_A_LOCAL_ID = "m02-test-evt-0001"
M02_EVENT_B_LOCAL_ID = "m02-test-evt-other"

# Gate principal bindings stored on the authoritative TypedRef link (P1-03a).
P103A_EVENT_A = "p1-03a-evt-a"
P103A_EVENT_B = "p1-03a-evt-b"
P103A_OWNER_A = "p1-03a-owner-a"
P103A_OWNER_B = "p1-03a-owner-b"
P103A_AGENT_A = "p1-03a-agent-a"
P103A_AGENT_B = "p1-03a-agent-b"
P103A_VIEWER_A = "p1-03a-viewer-a"
P103A_VIEWER_B = "p1-03a-viewer-b"
P103A_ROLE_OWNER = "SYNTHETIC_OWNER"
P103A_ROLE_AGENT = "SYNTHETIC_AGENT"
P103A_ROLE_VIEWER = "SYNTHETIC_VIEWER"

INDEPENDENT_STATUSES = (
    "registration_status",
    "accreditation_status",
    "authority_status",
    "pd_operator_status",
    "technical_activation_status",
)

STATUS_VALUES = (
    "UNKNOWN",
    "DRAFT",
    "SYNTHETIC_ACTIVE",
    "REVOKED",
    "EXPIRED",
    "SUSPENDED",
)

DEFAULT_STATUS = "UNKNOWN"
ACTIVE_STATUS = "SYNTHETIC_ACTIVE"

STRICT_ID_MAX_LEN = 128

# ---------------------------------------------------------------------------
# Strict allowlists — only these synthetic IDs/codes may enter the contour.
# ---------------------------------------------------------------------------

ALLOWED_TENANT_IDS = frozenset({TENANT_A, TENANT_B})
ALLOWED_ORG_IDS = frozenset({ORG_A, ORG_B})
ALLOWED_LEGAL_ENTITY_IDS = frozenset({LEGAL_ENTITY_A, LEGAL_ENTITY_B})
ALLOWED_PD_OPERATOR_IDS = frozenset({PD_OPERATOR_A, PD_OPERATOR_B})
ALLOWED_SUBJECT_IDS = frozenset({SUBJECT_A, SUBJECT_B})
ALLOWED_SIGNER_IDS = frozenset({SIGNER_A, SIGNER_B})
ALLOWED_PROFILE_IDS = frozenset({PROFILE_A_ID, PROFILE_B_ID})
ALLOWED_CONSENT_IDS = frozenset({CONSENT_ID_A, CONSENT_ID_B})
ALLOWED_CONSENT_VERSIONS = frozenset({CONSENT_VERSION_A, CONSENT_VERSION_B})
ALLOWED_EVIDENCE_IDS = frozenset(
    {EVIDENCE_CHARTER_A, EVIDENCE_POA_A, EVIDENCE_CHARTER_B}
)
ALLOWED_RECIPIENTS = frozenset({RECIPIENT_ORG_A, RECIPIENT_AUDITOR, RECIPIENT_ORG_B})
ALLOWED_PURPOSES = frozenset({PURPOSE_EVENT_OPS, PURPOSE_AUDIT})
ALLOWED_DATA_CATEGORIES = frozenset(DATA_CATEGORIES)
ALLOWED_PROCESSING_BASES = frozenset(PROCESSING_BASES)

ALLOWED_AUDIT_EVENT_TYPES = frozenset(
    {
        "profile_committed",
        "profile_revoked",
        "profile_expired",
        "consent_stored",
        "consent_revoked",
        "disclose",
        "processing_authorized",
        "registry_seeded",
    }
)

ALLOWED_AUDIT_REASON_CODES = frozenset(
    {
        "SYNTHETIC_OWNER_REVOKE",
        "SYNTHETIC_TEST_REVOKE",
        "SYNTHETIC_EXPIRED",
        "SYNTHETIC_CONSENT_REVOKE",
        "VERSION_COMMIT",
        "DISCLOSE_ALLOWED",
        "REGISTRY_OK",
    }
)

ALLOWED_ID_PREFIXES = ("p1-03-", "SYNTHETIC_", "SYNTHETIC-")
