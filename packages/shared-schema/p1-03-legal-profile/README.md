# P1-03 — Synthetic Legal Profile (M02-TEST)

Изолированные JSON Schema для синтетического юридического профиля `M02-TEST`.

**Не** production SoT. Только контракты для P1-03 (draft). Без реальных PII.

## Файлы

| Файл | Назначение |
|------|------------|
| `identity-ids.schema.json` | Раздельные `legal_entity_id` / `organization_id` / `tenant_id` / `pd_operator_id` |
| `statuses.schema.json` | Пять независимых статусов |
| `signer-authority.schema.json` | Полномочия подписанта |
| `consent.schema.json` | `consent_version` (условное) |
| `evidence.schema.json` | Синтетические evidence refs |
| `legal-profile.schema.json` | Полный профиль + immutability versioning |

## Инварианты

- Все ID — **string only**, non-empty, `<= 128`, без whitespace-only.
- `synthetic_marker == "SYNTHETIC"` и `is_synthetic == true` на каждой записи.
- Official release **запрещён** даже при 5× `SYNTHETIC_ACTIVE`.
- `retention_period`: нулевые ISO-8601 длительности запрещены, включая compound zeros (`P0Y0M0DT0H0M0S`, `PT0H`, `P0Y0M0D` и т.п.).
