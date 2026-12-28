# P1-02 — M02-TEST server principal & authorization hardening

**Источник:** Dot review PR #27 (`bbea4430`) + BACKLOG P1-02  
**Задача:** `P1-02` / `M02-TEST` identity & authz  
**Дата:** 2026-12-28  
**Статус:** draft PR (не merge / не deploy)

## Цель

Закрыть **все 5 блокеров** приёмки P1-01 и выполнить критерии P1-02:

1. Server-issued synthetic principal (TypedRef ≠ credential)
2. Resource-derived event + strict membership / event_role / authority
3. Strict tenant-scoped resolution + non-disclosure
4. Strict DB isolation (in-memory / synthetic temp only)
5. Pydantic ↔ JSON Schema parity

**Вне скоупа:** P1-03 (legal profile), mount на main FastAPI, CHAMP-04 / CHECKLIST-01.

---

## 1. Закрытие блокеров P1-01

| # | Блокер Dot | Исправление |
|---|------------|-------------|
| 1 | Доверие к `actor` / `requester_tenant_id` из HTTP body; resolve без principal | `POST /m02-test/auth/session` выдаёт opaque Bearer; `actor`/`tenant` только из `SessionStore`. Body spoof-поля **игнорируются**. Resolve требует principal + membership + `resolve_mapping` authority. |
| 2 | `target_event = event_id or resource.event_id`; любая роль; слабая org-связь | Event всегда из `resource.event_id`; client `event_id` — только matching filter (`event_id_mismatch`). `ACTION_ALLOWED_ROLES`. Membership привязан к `organization_issuer` + `organization_local_id` + tenant. Authority: basis, action, resource, window. |
| 3 | Target tenant не проверялся; confirmed без evidence; oracle | Target tenant == requester; reject pending/revoked; `confirmed_by`+`confirmed_at` обязательны; cross-tenant → единый `access_denied` (403). |
| 4 | `create_m02_test_engine` принимал произвольный URL | `validate_m02_test_database_url` до connect: только `sqlite://` / `:memory:` или temp path с маркером `m02_test_synthetic_`. |
| 5 | bool→int, 129 chars, 7 vs "7", пустые issuer/tenant | Strict validators + schema maxLength/pattern; канон ключа `str(local_id)` **явно** задокументирован. |

---

## 2. Дизайн principal / authz / schema

### Principal

- `app.m02_test.principal.SessionStore` — opaque token → `SyntheticPrincipal`
- `SyntheticPrincipal`: `actor: TypedRef`, `tenant_id`, `organization_issuer`, `organization_local_id`
- Login (`/auth/session`) — тестовый выбор seeded-аккаунта; после выдачи identity неизменяема
- Unauthenticated / unknown token → **HTTP 401**

### Authorization

- `authorize_resource_read(principal=…)` — HTTP path
- `authorize_resolve_mapping(principal)` — membership + `resolve_mapping` authority
- Event from resource; role must be in `ACTION_ALLOWED_ROLES[action]`

### Resolution

- Source tenant + target tenant must equal principal tenant
- `require_confirmed=True` by default
- Uniform `TenantScopeError(code=access_denied)` — no existence oracle

### DB

- Allowed: `sqlite://`, `sqlite:///:memory:`, `sqlite:////tmp/.../m02_test_synthetic_.../file.sqlite`
- Rejected before connect: postgresql/mysql/arbitrary sqlite paths

### TypedRef canonicalization

```
normalized_local_id() = str(local_id)
# int 7 and str "7" → same key "7" (explicit policy, tested)
# bool True/False → ValidationError (no coercion to 1/0)
```

---

## 3. Матрица тестов

### HTTP negatives (Session A)

| Сценарий | Ожидание |
|----------|----------|
| Нет Bearer / invalid token | 401 |
| Body `actor`=Org B, read B resource | 403 `cross_tenant_denied`, без утечки title |
| Resolve Org B mapping (+ spoof tenant) | 403 `access_denied` |
| `event_id` = OTHER_EVENT | 403 `event_id_mismatch` |
| Pending / revoked / confirmed-без-evidence | 403 |
| Membership revoked | 403 `membership_revoked` |
| Authority / event_role removed | 403 |

### HTTP positives

| Org | Resource read | Resolve org mapping |
|-----|---------------|---------------------|
| A | 200 tenant A | 200 target tenant A |
| B | 200 tenant B | 200 target tenant B |

### Schema / DB

- bool local_id, 129-char ID, empty/whitespace issuer/tenant — reject
- int 7 vs str "7" — same canonical key (documented)
- postgresql / arbitrary sqlite — `UnsafeDatabaseUrlError` before connect

---

## 4. Артефакты

| Путь | Роль |
|------|------|
| `services/api/app/m02_test/principal.py` | Session store + Depends |
| `services/api/app/m02_test/{router,schemas,authz,resolution,db,typed_ref}.py` | Hardened contour |
| `services/api/tests/test_m02_test_*.py` | Tests |
| `packages/shared-schema/m02-test/` | Schema parity |
| `docs/ARCHITECTURE/P1-02_REPORT.md` | Этот отчёт |

**Не тронуто:** `services/api/app/{db,main,api/router,models}.py`, `conftest.py`, P1-03.

---

## 5. Проверка

```bash
cd services/api
python -m pytest tests/test_m02_test_*.py -q
python -m pytest -q
```

Ожидание: 100% pass; main app не монтирует `/m02-test`.

---

## 6. Риски / ограничения

- Session store process-local (достаточно для синтетического контура).
- `/auth/session` — test-harness login, не production IdP.
- M02-TEST остаётся **изолированным** прототипом; не production auth.
