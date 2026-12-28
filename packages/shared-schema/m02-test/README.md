# M02-TEST Shared Schemas (P1-01)

Изолированный синтетический контур идентичности для FVLS-ECO-ADR-001 v0.2.3.

**Не** часть production SoT Champ App. Только контракты для негативных/позитивных тестов
коллизий `local_id`, TypedRef и tenant-scoped mapping.

## Файлы

| Файл | Назначение |
|------|------------|
| `entity-ids.schema.json` | Различие типов ID (`person_id` … `document_id`) |
| `typed-ref.schema.json` | `TypedRef`: `{ issuer, entity_type, local_id, tenant_id }` |
| `id-mapping.schema.json` | Таблица маппинга + статусы линка |
| `organization-tenant.schema.json` | Org ≠ Tenant + link table |
| `access-control.schema.json` | `membership`, `event_role`, `authority` |

## Event ID контура

`m02-test-evt-0001` (синтетический).

## Запреты

- Bare ID (`user_id = 7` без `issuer`/`tenant_id`) — невалиден.
- `person_id` не выдаётся без `link_status = confirmed`.
- Mapping всегда tenant-scoped.
