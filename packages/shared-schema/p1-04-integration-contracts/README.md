# P1-04 — Integration Contracts (Event App ↔ Calendar ↔ Knowledge)

Изолированные JSON Schema для контрактного паспорта `M02-TEST`.

**Не production SoT.** Не смешивать с историческим календарём `M02` / 9 ambiguous P0 records.

## Файлы

| Файл | Назначение |
|------|------------|
| `typed-ref.schema.json` | TypedRef (`issuer`, `entity_type`, `local_id`, `tenant_id`) |
| `contract-passport.schema.json` | Passport: producer/consumer, allowed/forbidden, ordering/retry/conflict/revocation/authz |
| `envelope.schema.json` | Outbox/inbox envelope: маршрут, `deadline`, payload и `enum` синтетических кодов |
| `calendar-projection.schema.json` | Read-only проекция Calendar: только `PROVISIONAL_TEST` даты |
| `knowledge-template.schema.json` | Knowledge template ref + `version_sha` + `verification_status` |
| `ownership-matrix.schema.json` | Ownership boundaries (Event App / site / Calendar / Knowledge) |
| `passport.fixture.json` | Канонический синтетический passport instance |

## Версия контракта

Активна `2.0.0`. От `1.0.0` она отличается несовместимо: `producer`, `consumer` и
`deadline` в envelope обязательны. `1.0.0` имеет статус `RETIRED` и не принимается.

## Инварианты

- Каждый `TypedRef` обязан совпасть с контуром сервера по `tenant_id`, `issuer`, `entity_type`, `local_id`.
- `discipline`, `region`, `event_level`, `event_type` — только значения из `enum`.
- `version_sha` — SHA-256 канонического JSON содержимого; пересчитывается при каждом использовании.
- Даты в проекции: `date_status=PROVISIONAL_TEST`, `is_official_published=false`, владелец опубликованных дат — `official_website`.
- `starts_at` / `ends_at` проекции заполнены только при `date_validity=ACTIVE`; отменённые, отозванные и заменённые даты — в `invalidated_dates`.
- `knowledge_template_ref` обязателен для новых дат; `null` допустим только при отмене или отзыве.
- `UNKNOWN` verification status **никогда** не повышается до `VERIFIED`.
- Calendar projection — **read-only**.
- Forbidden: roster/contacts/medical/identity documents (top-level и nested).
- Synthetic Event ID: `m02-test-evt-0001` (TypedRef `entity_type=event_id`).
