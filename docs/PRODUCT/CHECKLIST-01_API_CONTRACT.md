# CHECKLIST-01 API contract

См. также Site: `docs/checklist-01/CHECKLIST-01_API_CONTRACT.md`.

Event App endpoints:

- `GET /api/v1/checklist-templates/organizer`
- `POST /api/v1/checklist-imports`
- `GET /api/v1/checklist-imports/{import_id}`
- `POST /api/v1/checklist-imports/{import_id}/consume`
- `GET /api/v1/events/{id}/organizer-checklist`
- `PATCH /api/v1/events/{id}/organizer-checklist/{item_pk}`
- `POST /api/v1/events/{id}/organizer-checklist/custom`
- `GET /api/v1/events/{id}/previews/{kind}`

Импорт не принимает токены, ПДн и паспорт. Повтор `idempotency_key` и повторный consume не создают второе событие.
Сайтовые галочки сохраняются как `imported_wish`, статус остаётся `not_started`.
