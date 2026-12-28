# P1-03 — Synthetic Legal Profile (M02-TEST)

**Источник:** Dot acceptance `P1-02` (ACCEPTED) + GO на `P1-03`  
**Задача:** `P1-03` / `M02-TEST` synthetic legal profile  
**Дата:** 2026-12-28  
**Статус:** draft PR (не merge / не deploy)

## Цель

Построить **изолированный** синтетический юридический профиль, который доказывает:

1. Четыре identity-поля никогда не смешиваются.
2. Обязательные / условные поля с маркером `SYNTHETIC`.
3. Пять независимых статусов (не коллапсируют; default `UNKNOWN`/`DRAFT`).
4. Append-only immutability committed-версий.
5. Official release **всегда запрещён**, даже при 5× `SYNTHETIC_ACTIVE`.

**Вне скоупа:** mount на `app.main`, production DB, secrets, real PII, PR #26 / CHAMP-04, CHECKLIST-01, правки `m02_test` / `P1-01` / `P1-02` (zero overlap с PR #28).

---

## 1. Architecture & isolation guarantees

| Правило | Как соблюдено |
|---------|----------------|
| Отдельный SQLAlchemy `DeclarativeBase` | `app.p1_03_legal_profile.base.P103LegalProfileBase` |
| Не shared с main / m02_test | metadata disjoint; table prefix `p1_03_` |
| In-memory SQLite only | `create_p1_03_engine` — reject arbitrary/real URLs **до** connect |
| Не монтировать на main FastAPI | нет импортов/`include_router` в `app.main` |
| Только синтетика | `synthetic_marker == "SYNTHETIC"`, `is_synthetic == True` |
| Zero overlap с PR #28 | не трогаем `m02_test/*`, `P1-01_M02_TEST.md`, `P1-02_REPORT.md` |

---

## 2. Table of mandatory and conditional fields

| Поле | Обязательность | Ограничения |
|------|----------------|-------------|
| `legal_entity_id` | mandatory | string-only, non-empty, ≤128, ≠ org/tenant/pd_operator |
| `organization_id` | mandatory | string-only, non-empty, ≤128 |
| `tenant_id` | mandatory | string-only, non-empty, ≤128 |
| `pd_operator_id` | mandatory | string-only, non-empty, ≤128 |
| `processing_basis` | mandatory | enum `SYNTHETIC_*` only |
| `purpose` | mandatory | `SYNTHETIC_[A-Z0-9_]+` |
| `retention_period` | mandatory | ISO-8601 duration **или** positive days |
| `allowed_recipients` | mandatory | non-empty list `SYNTHETIC_RECIPIENT_*` |
| `data_category` | mandatory | synthetic-only enum; real PII forbidden |
| `consent_version` | **conditional** | mandatory iff `processing_basis == SYNTHETIC_CONSENT`; bound to tenant+org+subject+purpose |
| `signer_authority` | mandatory | signer id, role, `valid_from`/`valid_to`, status; bound to org+legal_entity |
| `valid_from` / `valid_to` | mandatory | UTC; `valid_to > valid_from` |
| `evidence_refs` | mandatory | non-empty; each `SYNTHETIC` + `issued_at <= now` |
| `synthetic_marker` | mandatory | const `SYNTHETIC` |
| `is_synthetic` | mandatory | const `true` |
| `official_release_forbidden` | mandatory | const `true` |

---

## 3. Independent status model & immutability

### Statuses (never collapsed)

1. `registration_status`
2. `accreditation_status`
3. `authority_status`
4. `pd_operator_status`
5. `technical_activation_status`

Values: `UNKNOWN` | `DRAFT` | `SYNTHETIC_ACTIVE` | `REVOKED` | `EXPIRED` | `SUSPENDED`.  
Default: `UNKNOWN`. `technical_activation_status=SYNTHETIC_ACTIVE` **не** означает активность остальных.

### Immutability (append-only)

- Committed version **cannot** be mutated, overwritten, or deleted in place → `ImmutabilityError`.
- New decision → `version + 1`, `previous_version_id` = prior `version_record_id`.
- Revoke/expire → новая версия; history остаётся читаемой для audit.

---

## 4. Test matrix

| Группа | Файл | Покрытие |
|--------|------|----------|
| Isolation | `test_p1_03_legal_profile_isolation.py` | separate Base, no main mount, DB URL reject |
| Schema parity | `test_p1_03_legal_profile_schemas.py` | real `jsonschema` ↔ Pydantic table (bool, ws, float, >128) |
| Statuses | `test_p1_03_legal_profile_statuses.py` | independence + official release deny |
| Immutability | `test_p1_03_legal_profile_immutability.py` | mutate/delete deny; append version; revoke append |
| Negatives | `test_p1_03_legal_profile_negatives.py` | official release, real PII, basis/consent, expired authority/profile, cross-tenant, org mismatch, disallowed recipient, foreign consent, revoke lifecycle |
| Positives | `test_p1_03_legal_profile_positives.py` | commit/read, consent bind, disclose, identity separation |

### Проверка

```bash
cd services/api
python -m pytest tests/test_p1_03_legal_profile_*.py -q
python -m pytest -q
```

---

## 5. Regression checklist notes **before P1-03a**

Из Dot review `P1-02` (не блокируют P1-03, фиксируем как регрессии перед `P1-03a`):

1. **Full TypedRef resource lookup** — при одинаковом `local_id` у разных issuer внутри одного tenant запрос ресурса должен учитывать **полный** TypedRef (issuer+entity_type+local_id+tenant_id), чтобы не было same-tenant ambiguity.
2. **Confirmation evidence binding** — evidence подтверждения mapping привязывать к **конкретному** mapping и проверять `issued_at`, а не только статус и tenant.
3. **P1-01 doc / parity hygiene** — в `P1-01_M02_TEST.md` примеры: `local_id` строка `"7"`; внешний отказ `access_denied`; для parity — настоящий JSON Schema validator (в P1-03 уже используется `jsonschema.Draft202012Validator`).

> Эти три пункта **не** правятся в этом PR (zero overlap с PR #28 / `m02_test`). Трекинг — для `P1-03a`.

---

## 6. Артефакты

| Путь | Роль |
|------|------|
| `packages/shared-schema/p1-03-legal-profile/` | JSON Schemas |
| `services/api/app/p1_03_legal_profile/` | Isolated Python package |
| `services/api/tests/test_p1_03_legal_profile_*.py` | Positive / negative / regression |
| `docs/ARCHITECTURE/P1-03_REPORT.md` | Этот отчёт |

**Не тронуто:** `app.main`, `m02_test/*`, `P1-01_M02_TEST.md`, `P1-02_REPORT.md`, CHAMP-04, CHECKLIST-01.
