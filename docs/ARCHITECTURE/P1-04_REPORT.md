# P1-04 — Event App ↔ Calendar ↔ Knowledge contract passport

**Источник:** ADR-001 task `P1-04`; INTEGRATION-CONTRACTS §0–0.1  
**Задача:** `P1-04` / isolated synthetic `M02-TEST` integration contract passport + tests  
**Дата:** 2026-12-28  
**Статус:** **DRAFT PR** (не merge / не deploy)  
**Обновлено в P1-04a:** контракт `2.0.0`, жизненный цикл envelope и Knowledge, привязка подтверждения к gate P1-03a — см. [P1-04a_REPORT.md](P1-04a_REPORT.md). Текст ниже описывает исходный P1-04 (`1.0.0`).

## Exact base SHA

| Ref | Exact SHA |
|-----|-----------|
| `main` HEAD (branch point) | `1c9e3cfadd729f2b63c3bf5d77116ef789cb7a75` |

Branch: `feature/p1-04-integration-contracts`  
Created from: `git checkout -b feature/p1-04-integration-contracts 1c9e3cfadd729f2b63c3bf5d77116ef789cb7a75`

**Untouched:** `services/api/app/main.py`, `p1_03a_approval_gate/*`, `p1_03_legal_profile/*`, `m02_test/*`, PR `#28`/`#29`/`#26`, `CHECKLIST-01`, `main`, production DB, secrets, real PII.

---

## 1. Ownership boundaries & M02-TEST isolation

| Actor | Owns / role | Machine-checkable |
|-------|-------------|-------------------|
| **Event App** | preparation, versions/revisions, authoritative Event ID | `ownership.event_app` |
| **Website (`site`)** | current source of published dates (until later migration) | `ownership.website_site` |
| **Calendar** | **read-only projection** — cannot mutate Event App/Knowledge, cannot self-publish | `role=read_only_projection`, all mutate flags `false` |
| **Knowledge** | verified sources, requirements, templates + immutable `version_sha` | `unknown_never_promoted_to_verified=true` |

**Synthetic Event ID:** `m02-test-evt-0001` (TypedRef `entity_type=event_id`).

**Hard isolation from historical calendar `M02` / 9 P0 ambiguous records:**

- Deny-list `HISTORICAL_M02_CALENDAR_IDS` includes bare `M02`/`m02`/`M02-MOSCOW` and `p0-cal-m02-ambig-01` … `09`.
- Rejected in TypedRef parsing, envelope validation, and before inbox/projection write.
- Historical records are **not imported**.

**Invariant:** `UNKNOWN` verification status **MUST NEVER** be promoted/transformed into `VERIFIED` (passport flag + Knowledge adapter + tests).

---

## 2. Contract passport summary

Structured passport (`packages/shared-schema/p1-04-integration-contracts/` + Pydantic):

| Field | Value / policy |
|-------|----------------|
| `producer` / `consumer` | `event_app` → `calendar` |
| `contract_id` | `p1-04-event-app-calendar-knowledge` |
| `version` | `1.0.0` |
| `allowed_fields` | TypedRef refs, `event_level`/`discipline`/`region`/`event_type`, `organization_ref`, `revision_id`/`version`/`revision_seq`, schedule deadlines, Knowledge template refs + `version_sha` + `verification_status` |
| `forbidden_fields` | roster/athlete/participant lists; phone/email/telegram/contact/address; medical/health/clearance_doc/diagnosis; passport/snils/inn_personal/id_document/birth_cert |
| `ordering` | monotonic `revision_seq` per `event_ref`; out-of-order → `ignore_stale` |
| `retry` | max 5 attempts, backoff metadata, `DEAD_LETTER` |
| `conflict` | same `idempotency_key` + different payload SHA-256 → reject, no overwrite |
| `revocation` | propagate to projection, preserve audit history |
| `authz` | tenant + issuer allowlist (`m02-test-tenant-a` / `m02-test-issuer-a`) |

Validation: Pydantic `extra="forbid"` + recursive forbidden-key guard **and** JSON Schema `additionalProperties: false` + `not`/`required` forbidden-key checks via `jsonschema.Draft202012Validator`.

### Outbox / Inbox / Projection

| Stage | Behavior |
|-------|----------|
| Atomic write | Event App preparation + outbox envelope in **one** DB transaction; injectable failure rolls back both |
| Delivery | outbox → inbox only (independent) |
| Processing | inbox → read-only Calendar projection (ordered, authz, Knowledge-verified) |
| Human confirmation | `SIMULATED` flag/record — decoupled from delivery/processing |
| Calendar API | read-only query; direct mutate / self-publish raise `CalendarMutationDenied` |
| Knowledge adapter | local synthetic store only; resolve by `template_id` + `version_sha`; reject stale/deprecated/mismatched SHA; reject `UNKNOWN` when `VERIFIED` required |

Isolation: `P104IntegrationBase`, table prefix `p1_04_`, in-memory SQLite only (file/Postgres URLs rejected before connect).

---

## 3. Test matrix

| Group | File | Covers |
|-------|------|--------|
| Schema parity | `test_p1_04_schemas.py` | Draft202012 passport/envelope/ownership/knowledge; positive + negative |
| Forbidden fields | `test_p1_04_forbidden.py` | Top-level + nested roster/contacts/medical/ID docs — Pydantic + JSON Schema |
| Outbox/inbox | `test_p1_04_outbox_inbox.py` | Happy path, duplicate idempotency, lost-message retry, out-of-order, conflict, foreign tenant/issuer, atomicity, revocation/reschedule |
| Knowledge | `test_p1_04_knowledge.py` | SHA mismatch/deprecated, UNKNOWN≠VERIFIED, promotion denied |
| Isolation | `test_p1_04_isolation.py` | Separate Base, memory-only DB, zero `app.main` mounts, zero network, zero P1-03a coupling, historical M02 deny-list (9 P0 IDs), stage independence, Calendar read-only |

### Verification (this run)

```bash
cd services/api
PYTHONPATH=. python3 -m pytest tests/test_p1_04_*.py -q
# 91 passed

PYTHONPATH=. python3 -m pytest -q
# 515 passed
```

---

## 4. Artifacts

| Path | Role |
|------|------|
| `packages/shared-schema/p1-04-integration-contracts/` | JSON Schemas + passport fixture |
| `packages/shared-schema/README.md` | Additive bullet for P1-04 |
| `services/api/app/p1_04_integration_contracts/` | Isolated package (passport, store, projection, knowledge) |
| `services/api/tests/test_p1_04_*.py` | Contract test suite |
| `docs/ARCHITECTURE/P1-04_REPORT.md` | This report |

---

## 5. Explicit non-effects confirmation

| Claim | Status |
|-------|--------|
| Zero external network / HTTP / email / Telegram / Slack / webhook | Confirmed — no adapters in package |
| Zero new external services / repositories | Confirmed |
| Zero `app.main` changes / mounts / imports | Confirmed — isolation test asserts no `p1_04` |
| Zero coupling to `P1-03a` gate execution | Confirmed — no imports of `p1_03a_approval_gate` |
| Zero import of 9 historical P0 ambiguous calendar records | Confirmed — deny-list + reject tests |
| `main` not rewritten / force-pushed | Confirmed |
| No merge / deploy | Confirmed — DRAFT PR only |
| Real PII | Forbidden / absent |

---

## 6. Вне скоупа

- Wiring into `app.main` or production API routes
- P1-03a ApprovalRequest gate execution
- Real Calendar / Knowledge HTTP integrations
- Merge to `main`, deploy, prod DB
