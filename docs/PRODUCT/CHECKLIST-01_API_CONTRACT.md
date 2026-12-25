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

Импорт не принимает токены, ПДн и паспорт. Один `idempotency_key` привязан к одному будущему соревнованию: повтор и параллельный retry возвращают тот же `import_id` и тот же Event ID. Новый ключ создаёт второе событие.
Сайтовые галочки сохраняются как `imported_wish`, статус остаётся `not_started`.

Предпросмотр `sport` без авторизации организатора не отдаёт ФИО участников и неопубликованные оценки.
Предпросмотр `spectator` не показывает ФИО без согласия `publish_name_and_results`.
