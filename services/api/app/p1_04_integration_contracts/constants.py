"""Synthetic fixture constants + allowlists for P1-04 (public-repo safe)."""

from __future__ import annotations

SYNTHETIC_MARKER = "SYNTHETIC"

# Authoritative synthetic Event ID for M02-TEST (distinct from historical M02).
SYNTHETIC_EVENT_ID = "m02-test-evt-0001"
SYNTHETIC_CALENDAR_EVENT_ID = "m02-test-cal-0001"

ISSUER_A = "m02-test-issuer-a"
ISSUER_B = "m02-test-issuer-b"
TENANT_A = "m02-test-tenant-a"
TENANT_B = "m02-test-tenant-b"
ORG_A_LOCAL_ID = "7"
ORG_B_LOCAL_ID = "7"

CONTRACT_ID = "p1-04-event-app-calendar-knowledge"
CONTRACT_VERSION = "1.0.0"

TEMPLATE_ID_A = "p1-04-tpl-requirements-a"
TEMPLATE_SHA_A = "a" * 64
TEMPLATE_SHA_STALE = "b" * 64
TEMPLATE_SHA_DEPRECATED = "c" * 64

ALLOWED_TENANT_IDS = frozenset({TENANT_A})
ALLOWED_ISSUERS = frozenset({ISSUER_A})

ALLOWED_EVENT_LOCAL_IDS = frozenset({SYNTHETIC_EVENT_ID})
ALLOWED_ORG_LOCAL_IDS = frozenset({ORG_A_LOCAL_ID})

# Historical calendar M02 / 9 P0 ambiguous records — NEVER accepted in M02-TEST.
HISTORICAL_M02_CALENDAR_IDS = frozenset(
    {
        "M02",
        "m02",
        "M02-MOSCOW",
        "m02-moscow",
        "m02-moscow-2027",
        "p0-cal-m02-ambig-01",
        "p0-cal-m02-ambig-02",
        "p0-cal-m02-ambig-03",
        "p0-cal-m02-ambig-04",
        "p0-cal-m02-ambig-05",
        "p0-cal-m02-ambig-06",
        "p0-cal-m02-ambig-07",
        "p0-cal-m02-ambig-08",
        "p0-cal-m02-ambig-09",
    }
)

FORBIDDEN_FIELD_KEYS = frozenset(
    {
        "roster",
        "athlete_list",
        "participant_list",
        "phone",
        "email",
        "telegram",
        "contact",
        "address",
        "medical",
        "health",
        "clearance_doc",
        "diagnosis",
        "passport",
        "snils",
        "inn_personal",
        "id_document",
        "birth_cert",
    }
)

ALLOWED_PAYLOAD_FIELDS = frozenset(
    {
        "event_level",
        "discipline",
        "region",
        "event_type",
        "starts_at",
        "ends_at",
        "registration_deadline",
        "schedule_status",
        "knowledge_template_ref",
        "revocation_status",
    }
)

VERIFICATION_VERIFIED = "VERIFIED"
VERIFICATION_UNKNOWN = "UNKNOWN"
VERIFICATION_DEPRECATED = "DEPRECATED"
ALLOWED_VERIFICATION_STATUSES = frozenset(
    {VERIFICATION_VERIFIED, VERIFICATION_UNKNOWN, VERIFICATION_DEPRECATED}
)

SCHEDULE_SCHEDULED = "SCHEDULED"
SCHEDULE_RESCHEDULED = "RESCHEDULED"
SCHEDULE_REVOKED = "REVOKED"
SCHEDULE_CANCELLED = "CANCELLED"

REVOCATION_NONE = "NONE"
REVOCATION_REVOKED = "REVOKED"
REVOCATION_SOURCE_REVOKED = "SOURCE_REVOKED"

OUTBOX_PENDING = "PENDING"
OUTBOX_DELIVERED = "DELIVERED"
OUTBOX_DEAD_LETTER = "DEAD_LETTER"

INBOX_RECEIVED = "RECEIVED"
INBOX_PROCESSED = "PROCESSED"
INBOX_CONFLICT = "CONFLICT"
INBOX_REJECTED = "REJECTED"

CONFIRMATION_MODE_SIMULATED = "SIMULATED"

IDEMPOTENCY_KEY_PATTERN = r"^p1-04-idem-[a-z0-9-]{1,96}$"
SHA256_HEX_LEN = 64
STRICT_ID_MAX_LEN = 128

RETRY_MAX_ATTEMPTS = 5
RETRY_BACKOFF_BASE_MS = 100

DEFAULT_EVENT_LEVEL = "regional"
DEFAULT_DISCIPLINE = "wakeboard_boat"
DEFAULT_REGION = "moscow"
DEFAULT_EVENT_TYPE = "championship"

REAL_PII_MARKERS = (
    "@gmail.com",
    "@yandex.ru",
    "+7",
    "telegram.me",
    "t.me/",
)
