# P1-02 — M02-TEST server principal & authorization hardening

**Источник:** Dot review PR #27 (`bbea4430`) + Dot review PR #28 (`184e946e`)  
**Задача:** `P1-02` / `M02-TEST` identity & authz  
**Дата:** 2026-12-28  
**Статус:** draft PR #28 (не merge / не deploy); 5 дельт Dot закрыты

## Цель

Закрыть блокеры P1-01 и **5 дельт** Dot по SHA `184e946e` (APPROVE WITH CHANGES → закрытие HOLD).

**Вне скоупа:** P1-03, mount на main FastAPI, CHAMP-04 / CHECKLIST-01.

---

## 1. Пять дельт Dot (закрыты)

| # | Дельта | Исправление |
|---|--------|-------------|
| 1 | `/auth/session` mint по TypedRef без proof of possession | Требуется `credential` на seeded `SyntheticAccountRow`; A не может получить токен B. SessionStore: expiry + revoke → 401. |
| 2 | Resource не привязан к org; resolve authority с `resource=None` глобален; unknown action | `ResourceRow.organization_*`; membership vs owning org; same-tenant Org1/Org2 тест; resolve требует явный scope `scope:resolve_mapping`; `action_unknown` default-deny. |
| 3 | `resource_not_found` vs `cross_tenant_denied` oracle; evidence/future/target | Query только в tenant principal → единый `access_denied`; `ConfirmationEvidenceRow`; reject future `confirmed_at`; target registry active/revoked/missing. |
| 4 | URL bypass (query marker / preexisting dir) | `create_m02_test_engine` — **только** in-memory; file DB только через `create_m02_test_file_engine()` (внутренний `mkdtemp`). Негативы: query, preexisting, symlink — отказ **до** connect. |
| 5 | Pydantic↔Schema: `"   "`, `7.0`, 129-digit int | Canonical `local_id` = **string only**; shared `PARITY_CASES` table — Pydantic и JSON Schema согласны на каждом кейсе. |

---

## 2. Дизайн (кратко)

### Principal
- `POST /m02-test/auth/session` `{ actor, credential }`
- Opaque Bearer + TTL + revoke
- TypedRef ≠ credential

### Authz
- Event from resource; client `event_id` = filter
- Membership vs **resource owning organization**
- Authority: basis + window + action + **explicit resource/scope**
- Unknown action → deny

### Resolution
- Source+target tenant; confirmed + evidence + active target
- Uniform cross-tenant denial

### DB
- Memory only via `create_m02_test_engine`
- Optional file via dedicated helper only

### TypedRef
- `local_id`: string 1..128, no whitespace
- Reject bool / int / float

---

## 3. Проверка

```bash
cd services/api
python -m pytest tests/test_m02_test_*.py -q   # 110 passed
python -m pytest -q                           # full suite
```

---

## 4. Артефакты

| Путь | Роль |
|------|------|
| `services/api/app/m02_test/principal.py` | Credential login + session TTL/revoke |
| `services/api/app/m02_test/{authz,resolution,db,models,seed,typed_ref,router,schemas}.py` | Hardened contour |
| `services/api/tests/test_m02_test_*.py` | Negatives + positives |
| `packages/shared-schema/m02-test/` | String-only LocalId parity |
| `docs/ARCHITECTURE/P1-02_REPORT.md` | Этот отчёт |

**Не тронуто:** main app, P1-03, `#26` / CHECKLIST-01.
