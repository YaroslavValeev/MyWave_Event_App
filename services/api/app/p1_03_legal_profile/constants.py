"""Synthetic fixture constants for P1-03 legal profile (public-repo safe)."""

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

STRICT_ID_MAX_LEN = 128
