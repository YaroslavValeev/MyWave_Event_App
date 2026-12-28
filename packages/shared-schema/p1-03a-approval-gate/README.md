# P1-03a — Synthetic ApprovalRequest Gate

Изолированные JSON Schema для синтетического approval gate `M02-TEST`.

**Не** production SoT. Только контракты для P1-03a (draft). Без реальных PII, без сетевых адаптеров.

## Файлы

| Файл | Назначение |
|------|------------|
| `approval-request.schema.json` | ApprovalRequest + allowlisted action/status |
| `decision.schema.json` | Decision; `decision_mode` только `SIMULATED` |

## Инварианты

- Все ID — **string only**, non-empty, `<= 128`.
- `artifact_sha256` / `payload_sha256` / `decision_fingerprint` — lowercase SHA-256 hex.
- Автоматические Owner-решения помечаются `decision_mode=SIMULATED`.
- `decision_actor_id` задаёт только серверный principal / ServerScope.
- Пакет не монтируется на `app.main`.
