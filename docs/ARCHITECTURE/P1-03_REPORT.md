# P1-03 — Synthetic Legal Profile (M02-TEST)

**Источник:** Dot acceptance `P1-02` (ACCEPTED) + GO на `P1-03`; Dot review PR #29 (`fdc40c18`) — APPROVE WITH CHANGES  
**Задача:** `P1-03` / `M02-TEST` synthetic legal profile  
**Дата:** 2026-12-28  
**Статус:** draft PR #29 (не merge / не deploy); **5 дельт Dot закрыты**; **4 targeted checks P1-03a закрыты**

## Цель

Построить **изолированный** синтетический юридический профиль, который доказывает:

1. Четыре identity-поля никогда не смешиваются.
2. Обязательные / условные поля с маркером `SYNTHETIC` + **strict allowlist**.
3. Пять независимых статусов (не коллапсируют; default `UNKNOWN`/`DRAFT`).
4. Append-only immutability committed-версий (**включая SQLite triggers**).
5. Official release **всегда запрещён**, даже при 5× `SYNTHETIC_ACTIVE`.

**Вне скоупа:** mount на `app.main`, production DB, secrets, real PII, PR #26 / CHAMP-04, CHECKLIST-01, правки `m02_test` / `P1-01` / `P1-02` (zero overlap с PR #28).

---

## 1. Architecture & isolation guarantees

| Правило | Как соблюдено |
|---------|----------------|
| Отдельный SQLAlchemy `DeclarativeBase` | `app.p1_03_legal_profile.base.P103LegalProfileBase` |
| Не shared с main / m02_test | metadata disjoint; table prefix `p1_03_` |
| In-memory SQLite only | `create_p1_03_engine` — reject arbitrary/real URLs **до** connect |
| DB-level append-only | SQLite `BEFORE UPDATE` / `BEFORE DELETE` triggers on COMMITTED/REVOKED/EXPIRED |
| Synthetic registry | LegalEntity ↔ Org ↔ PDOperator ↔ Authority + Evidence |
| Server scope | `ServerScope(tenant_id, organization_id)` на read / revoke / audit / processing |
| Не монтировать на main FastAPI | нет импортов/`include_router` в `app.main` |
| Zero overlap с PR #28 | не трогаем `m02_test/*`, `P1-01_M02_TEST.md`, `P1-02_REPORT.md` |

---

## 2. Five Dot deltas (closed)

| # | Delta | Fix |
|---|-------|-----|
| 1 | Consent `pass` + client-trust | `authorize_processing` / `transfer_or_disclose` load consent **only from store** by `consent_id`/`consent_version`; require `status==SYNTHETIC_ACTIVE`, `issued_at<=now`, `expires_at>now`, subject/purpose/org/tenant bind; DRAFT/UNKNOWN/expired/revoked/missing/spoofed → deny |
| 2 | Authority UNKNOWN/DRAFT | Processing requires `signer_authority.status==SYNTHETIC_ACTIVE` + authorized role + confirmed basis + org/legal bind; `read_profile_metadata` separated from `authorize_processing` |
| 3 | Registry | Minimal registry tables; unknown/revoked/mismatched evidence or broken entity links cannot activate; negatives covered |
| 4 | Versioning / scope / DB | Frozen `tenant_id`/`organization_id` for `version>1`; `new_version_from` uses `model_validate`; `ServerScope` on read/revoke/audit; revoke does **not** alter LegalEntity registry; SQLite triggers + duplicate version rollback tests |
| 5 | Allowlist / no P0D | Strict ID/code allowlists; audit stores only allowlisted `event_type` + `detail_code`; `P0D`/`PT0S`/`0` forbidden in Pydantic **and** JSON Schema parity table |

### Four targeted Dot checks (P1-03a)

| # | Check | Fix |
|---|-------|-----|
| 1 | Live `AuthorityRegistryRow` | После нахождения authority-строки проверяются live `role` (равенство с профилем + `AUTHORIZED_SIGNER_ROLES`), `tenant_id`, окно `valid_from <= now < valid_to`, статус. Истекший / отозванный / mismatched registry отклоняется и на `authorize_processing`. |
| 2 | Five-status action matrix | `ACTION_STATUS_MATRIX` в `policy.py`: `authorize_processing` / `transfer_or_disclose` / `execute_synthetic_action` требуют 5× `SYNTHETIC_ACTIVE`. `UNKNOWN`/`DRAFT`/`REVOKED` блокируются. Revoke профиля не меняет `LegalEntity` registry. |
| 3 | Cross-contour #28 ↔ #29 | Таблица `p1_03_cross_contour_typed_ref_links` + `build_server_scope_from_principal`: lookup только по полному m02 TypedRef, без prefix-stripping. Unlinked ID и client-supplied `ServerScope` отклоняются. |
| 4 | Commit boundary / immutability | `commit_profile(..., scope=)` обязателен; re-validate + live registry. Atomic `revoke_profile` через nested transaction. `PRAGMA recursive_triggers=ON` + BEFORE INSERT против `INSERT OR REPLACE`. Compound zero ISO-8601 durations запрещены. |

---

## 3. Table of mandatory and conditional fields

| Поле | Обязательность | Ограничения |
|------|----------------|-------------|
| `legal_entity_id` | mandatory | allowlisted string-only ≤128; registry-active |
| `organization_id` | mandatory | allowlisted; frozen after v1 |
| `tenant_id` | mandatory | allowlisted; frozen after v1 |
| `pd_operator_id` | mandatory | allowlisted; linked via registry |
| `processing_basis` | mandatory | allowlisted `SYNTHETIC_*` enum |
| `purpose` | mandatory | allowlisted `SYNTHETIC_*` |
| `retention_period` | mandatory | ISO-8601 / positive days; **нулевые длительности запрещены**, включая compound zeros (`P0Y0M0DT0H0M0S`, `PT0H`, `P0Y0M0D`, …) |
| `allowed_recipients` | mandatory | allowlisted `SYNTHETIC_RECIPIENT_*` |
| `data_category` | mandatory | allowlisted synthetic enum |
| `consent_id` + `consent_version` | **conditional** | mandatory iff `SYNTHETIC_CONSENT`; store-authoritative |
| `signer_authority` | mandatory | processing requires `SYNTHETIC_ACTIVE` |
| `valid_from` / `valid_to` | mandatory | UTC; `valid_to > valid_from` |
| `evidence_refs` | mandatory | must exist in registry, not revoked |
| `synthetic_marker` / `is_synthetic` | mandatory | const |
| `official_release_forbidden` | mandatory | const `true` |

---

## 4. Independent status model & immutability

### Statuses (never collapsed)

1. `registration_status`
2. `accreditation_status`
3. `authority_status`
4. `pd_operator_status`
5. `technical_activation_status`

Values: `UNKNOWN` | `DRAFT` | `SYNTHETIC_ACTIVE` | `REVOKED` | `EXPIRED` | `SUSPENDED`.  
Default: `UNKNOWN`.

### Immutability

- Application layer: `ImmutabilityError` on in-place mutate/delete.
- **SQLite triggers** abort real `UPDATE`/`DELETE` on committed rows.
- Duplicate `(profile_id, version)` → IntegrityError → clean nested-transaction rollback.
- Profile revoke appends version; **LegalEntity registry status unchanged**.

---

## 5. Test matrix

| Группа | Файл | Покрытие |
|--------|------|----------|
| Isolation + DB triggers | `test_p1_03_legal_profile_isolation.py` | Base isolation, URL reject, SQL UPDATE/DELETE abort |
| Schema parity | `test_p1_03_legal_profile_schemas.py` | real `Draft202012Validator` incl. **P0D** |
| Statuses | `test_p1_03_legal_profile_statuses.py` | independence + official release deny |
| Immutability | `test_p1_03_legal_profile_immutability.py` | append, frozen scope, triggers, duplicate rollback, LegalEntity intact |
| Negatives | `test_p1_03_legal_profile_negatives.py` | consent/authority/registry/scope dens |
| Positives | `test_p1_03_legal_profile_positives.py` | metadata / authorize / disclose |

### Проверка

```bash
cd services/api
python -m pytest tests/test_p1_03_legal_profile_*.py -q   # 120 passed
python -m pytest -q                                       # full suite
```

---

## 6. Regression checklist notes **before P1-03a**

Из Dot review `P1-02` (не блокируют P1-03; zero overlap с PR #28):

1. **Full TypedRef resource lookup** — одинаковый `local_id` у разных issuer в одном tenant → полный TypedRef.
2. **Confirmation evidence binding** — evidence ↔ конкретный mapping + `issued_at`.
3. **P1-01 doc / parity hygiene** — `local_id` строка `"7"`; `access_denied`; real JSON Schema validator (в P1-03 уже `Draft202012Validator`).

---

## 7. Артефакты

| Путь | Роль |
|------|------|
| `packages/shared-schema/p1-03-legal-profile/` | JSON Schemas (P0D forbidden, SYNTHETIC_ACTIVE) |
| `services/api/app/p1_03_legal_profile/` | Isolated package + registry + triggers + cross-contour TypedRef links |
| `services/api/tests/test_p1_03_legal_profile_*.py` | Positive / negative / regression / cross-contour |
| `docs/ARCHITECTURE/P1-03_REPORT.md` | Этот отчёт |

**Не тронуто:** `app.main`, `m02_test/*`, `P1-01_M02_TEST.md`, `P1-02_REPORT.md`, CHAMP-04, CHECKLIST-01.
