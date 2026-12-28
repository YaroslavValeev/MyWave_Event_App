# P1-04 — Integration Contracts (Event App ↔ Calendar ↔ Knowledge)

Изолированные JSON Schema для контрактного паспорта `M02-TEST`.

**Не production SoT.** Не смешивать с историческим календарём `M02` / 9 ambiguous P0 records.

## Файлы

| Файл | Назначение |
|------|------------|
| `typed-ref.schema.json` | TypedRef (`issuer`, `entity_type`, `local_id`, `tenant_id`) |
| `contract-passport.schema.json` | Passport: producer/consumer, allowed/forbidden, ordering/retry/conflict/revocation/authz |
| `envelope.schema.json` | Outbox/inbox envelope + payload allowlist |
| `knowledge-template.schema.json` | Knowledge template ref + `version_sha` + `verification_status` |
| `ownership-matrix.schema.json` | Ownership boundaries (Event App / site / Calendar / Knowledge) |
| `passport.fixture.json` | Канонический синтетический passport instance |

## Инварианты

- `UNKNOWN` verification status **никогда** не повышается до `VERIFIED`.
- Calendar projection — **read-only**.
- Forbidden: roster/contacts/medical/identity documents (top-level и nested).
- Synthetic Event ID: `m02-test-evt-0001` (TypedRef `entity_type=event_id`).
