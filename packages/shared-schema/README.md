# packages/shared-schema

Общие контракты Этапа 1 для MyWave Event App.

- `stage1.schema.json` — Role, EventStatus, Event, AuditEvent, ConsentRecord, Notification, Publication.
- `organizer-checklist.v1.json` — версионируемый каталог 73 пунктов организатора (CHECKLIST-01).
- `m02-test/` — изолированный контур идентичности P1-01/P1-02 (не production SoT).
- `p1-03-legal-profile/` — изолированный синтетический legal profile P1-03 (не production SoT).
- `p1-03a-approval-gate/` — изолированный синтетический ApprovalRequest gate P1-03a (не production SoT).
- `p1-04-integration-contracts/` — изолированный контрактный паспорт Event App ↔ Calendar ↔ Knowledge (P1-04 / M02-TEST; не production SoT).
- Источник истины реализации: `services/api` models/schemas.
- При изменении API обновить этот файл и `docs/API/API_CONTRACT.md` в одной транзакции.
