# P1-01 — M02-TEST (изолированный синтетический контур)

**Источник:** FVLS-ECO-ADR-001 v0.2.3  
**Задача:** `P1-01` / `M02-TEST`  
**Дата:** 2026-12-28  
**Статус:** принято как изолированный прототип ID; серверная авторизация ужесточена в **P1-02** (см. `P1-02_REPORT.md`)

## Цель

Построить **изолированный** тестовый контур идентичности и авторизации, который доказывает:

1. Коллизия `local_id = "7"` у двух организаций **не** означает общий доступ.
2. Bare ID (`user_id = 7` без `issuer` + `tenant_id`) **никогда** не принимается для resolve/access.
3. `person_id` не выдаётся без подтверждённого линка.
4. Mapping и authz строго tenant-scoped; cross-tenant → HTTP 403.
5. `membership` / `event_role` / `authority` (basis + `valid_from`/`valid_to`) enforcement на сервере.

## Изоляция (обязательная)

| Правило | Как соблюдено |
|---------|----------------|
| Отдельный SQLAlchemy `DeclarativeBase` | `app.m02_test.base.M02TestBase` |
| Отдельный in-memory/temp engine | `app.m02_test.db.create_m02_test_engine` |
| Не монтировать на main FastAPI | `create_m02_test_app()` только в тестах |
| Не трогать `db.py` / `main.py` / `router.py` / `conftest.py` | additive-only diff |
| Только синтетика | Org Alpha/Beta, без PII / email / Telegram |

**Synthetic Event ID:** `m02-test-evt-0001`

## TypedRef

```json
{
  "issuer": "m02-test-issuer-a",
  "entity_type": "organization_id",
  "local_id": "7",
  "tenant_id": "m02-test-tenant-a"
}
```

Типы entity (различимы):  
`person_id`, `user_id`, `athlete_id`, `club_id`, `organization_id`, `tenant_id`,
`legal_entity_id`, `event_id`, `calendar_event_id`, `spot_id`, `installation_id`,
`operator_id`, `document_id`.

`organization_id` ≠ `tenant_id`: связь только через таблицу `m02_test_org_tenant_links`
(даже если в MVP 1:1).

## ID mapping

Ключ: `(issuer, entity_type, local_id, tenant_id)` → target TypedRef +  
`link_status` / `confirmed_by` / `confirmed_at`.

Resolve **никогда** не возвращает записи другого tenant.

## Коллизия Org A / Org B

| Org | issuer | tenant_id | local_id |
|-----|--------|-----------|----------|
| A (Alpha) | `m02-test-issuer-a` | `m02-test-tenant-a` | `7` |
| B (Beta) | `m02-test-issuer-b` | `m02-test-tenant-b` | `7` |

TypedRef различны → данные не пересекаются.

## Негативные кейсы (ожидаемый отказ)

| Кейс | Ожидание |
|------|----------|
| Bare ID `user_id=7` | 400/403 `bare_id_rejected` |
| Shared/common ID без TypedRef | нет доступа |
| Org A actor → Org B resource | HTTP 403 `access_denied` |
| Source tenant ≠ principal tenant (P1-02) | 403 `access_denied` (без утечки существования) |
| Missing / mismatched issuer\|tenant | отказ |
| Нет membership | 403 `membership_missing` |
| Revoked / inactive membership | 403 |
| Authority/membership expired | 403 `authority_expired` |
| Authority/membership not yet valid | 403 `authority_not_yet_valid` |
| Client `event_id` ≠ resource event (P1-02) | 403 `event_id_mismatch` |
| Event role другого event | 403 `event_role_wrong_event` |
| `person_id` / mapping без confirmed+evidence (P1-02) | 403 `link_not_confirmed` / `confirmation_evidence_missing` |

> **P1-02:** HTTP больше не доверяет `actor` / `requester_tenant_id` из body.
> Идентичность — только `Authorization: Bearer` (server-issued session).

## Расположение артефактов

- Схемы: `packages/shared-schema/m02-test/`
- Код: `services/api/app/m02_test/`
- Тесты: `services/api/tests/test_m02_test_*.py`
- Standalone HTTP app: `app.m02_test.app.create_m02_test_app`

## Проверка

```bash
cd services/api
python -m pytest tests/test_m02_test_schemas.py tests/test_m02_test_id_collision.py \
  tests/test_m02_test_authz.py tests/test_m02_test_http.py \
  tests/test_m02_test_isolation.py -q
python -m pytest -q
```

## Вне скоупа

- Merge в `main`, deploy, prod DB
- CHAMP-03.2 / PR #26, CHECKLIST-01 (HOLD)
- Реальные аккаунты / внешние записи
