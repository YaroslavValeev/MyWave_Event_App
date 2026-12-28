# P1-03a — Integration, regressions, isolated synthetic ApprovalRequest gate

**Источник:** ADR-001 task `P1-03a`; Dot acceptance P1-02/P1-03 + GO на integration  
**Задача:** `P1-03a` / merge `#28` + `#29` + regressions + ApprovalRequest gate  
**Дата:** 2026-12-28  
**Статус:** **DRAFT PR** (не merge / не deploy)

## Exact base SHAs

| PR / branch | Exact SHA (verified before merge) |
|-------------|-----------------------------------|
| `#28` `feature/p1-02-m02-test-authz` | `d4f95340a8edf0248622915befa361858e6b83ca` |
| `#29` `feature/p1-03-legal-profile` | `fc3c9b4bfabd19045ec528a32b3991664349e75e` |

Integration branch: `feature/p1-03a-approval-gate`  
First merge commit parents: `d4f95340…` + `fc3c9b4b…` (`--no-ff`).

**Untouched:** `main`, `#28`, `#29`, `services/api/app/main.py`, CHAMP-03.2 / `#26`, CHAMP-04, CHECKLIST-01, production DB, secrets, real PII.

---

## 1. Architecture & isolation

| Правило | Как соблюдено |
|---------|----------------|
| Integration only on dedicated branch | `feature/p1-03a-approval-gate` |
| Zero overlap rewrite of `#28`/`#29` heads | Heads remain exact SHAs above |
| Separate DeclarativeBase for gate | `P103AApprovalGateBase` / prefix `p1_03a_` |
| P1-03 Base unchanged isolation | `P103LegalProfileBase` / `p1_03_` |
| M02 Base unchanged isolation | `M02TestBase` / `m02_test_` |
| In-memory SQLite only | URL allowlists reject file/real DBs before connect |
| Append-only DB triggers | BEFORE UPDATE/DELETE + `PRAGMA recursive_triggers=ON` |
| Не монтировать на main FastAPI | нет импортов / `include_router` в `app.main` |
| Zero external effects | нет email / Telegram / Slack / webhook / network adapters |
| Owner decisions in tests | **`decision_mode=SIMULATED` only** |

---

## 2. Traceability — 3× P1-02 regressions

| # | Requirement | Fix | Evidence |
|---|-------------|-----|----------|
| 1 | Full TypedRef resource lookup | `authorize_resource_read` queries `issuer+entity_type+local_id+tenant_id`; `ResourceReadRequest.resource_ref: TypedRef`; unique constraint includes `entity_type`; seed `ISSUER_ALT` same `local_id` in `TENANT_A` | `test_m02_test_authz.py` disambiguation; HTTP TypedRef bodies |
| 2 | Confirmation evidence binding + `issued_at` | Evidence bound to `mapping_id` + source/target TypedRef; `issued_at <= now` and `<= valid_to`; per-mapping evidence in seed | Negatives: reuse A→B, future `issued_at` |
| 3 | Doc examples + real JSON Schema parity | `P1-01_M02_TEST.md`: `local_id: "7"`, external deny `access_denied`; `Draft202012Validator` + Registry | `test_m02_test_schemas.py` PARITY_CASES |

---

## 3. Traceability — 4× Dot P1-03 checks

| # | Requirement | Fix | Evidence |
|---|-------------|-----|----------|
| 1 | Live `AuthorityRegistryRow` | `assert_registry_allows_profile` checks live `status`, `valid_from`/`valid_to`, `role`, `tenant_id`, `organization_id` | Negatives: expired/role/tenant mismatch |
| 2 | 5-status action matrix + revoke isolation | `ACTION_STATUS_MATRIX` for `authorize_processing` / `transfer_or_disclose` / `execute_synthetic_action`; 5× UNKNOWN no longer discloses; profile revoke does not mutate LegalEntity | positives/statuses/immutability tests |
| 3 | Cross-contour `#28`↔`#29` + ServerScope provenance | Explicit TypedRef link table; `build_server_scope_from_principal(...)`; no client-supplied scope; no string-similarity | `test_p1_03_legal_profile_cross_contour.py` (+ gate-local duplicate for isolation) |
| 4 | Commit re-validate, atomic revoke, INSERT OR REPLACE, compound zero durations | `commit_profile(..., scope=)`; nested-tx revoke; recursive_triggers + REPLACE abort; zero ISO-8601 rejected in Pydantic **and** JSON Schema | immutability/isolation/schemas tests |

---

## 4. Traceability — ApprovalRequest gate

| Requirement | Implementation |
|-------------|----------------|
| Model + states | `WAIT_OWNER` → `APPROVED` \| `REWORK` \| `REJECTED` \| `EXPIRED`; allowlisted synthetic action only |
| Decision fingerprint | SHA-256 over approval identity + artifact/payload hashes + legal/authority refs |
| `decision_mode=SIMULATED` | Enforced in Pydantic, JSON Schema, and `store.decide()` |
| `decision_actor_id` | From verified ServerScope / principal only — never client-supplied |
| Self-approval / spoof | Denied (initiator==approver, non-Owner, client_actor_id) |
| Pre-exec re-verify | Principal+link, APPROVED+not expired, live consent, live AuthorityRegistryRow, active legal profile + 5-status matrix, fingerprint/hash match |
| Atomic idempotent execute | Single TX; unique `idempotency_key`; replay returns same result; conflict on key reuse with different payload; race → 1 success; injectable failure → full rollback |
| Zero `app.main` mount | Isolation test asserts no `p1_03a` in main |

---

## 5. Test matrix

| Группа | Файлы | Примечание |
|--------|-------|------------|
| M02 regressions | `test_m02_test_*.py` | TypedRef / evidence / Draft202012 |
| P1-03 Dot | `test_p1_03_legal_profile_*.py` | registry / matrix / cross-contour / immutability |
| P1-03a gate | `test_p1_03a_*.py` | E2E + negatives; Owner approvals **SIMULATED** |

### Verification

```bash
cd services/api
python -m pytest tests/test_m02_test_*.py tests/test_p1_03_legal_profile_*.py tests/test_p1_03a_*.py -q
# 274 passed
python -m pytest -q
# 405 passed
```

---

## 6. Synthetic end-to-end cycle log

1. Seed cross-contour TypedRef links + P1-03 registry/profile/consent (`SYNTHETIC_ACTIVE`).
2. Create `ApprovalRequest` → status `WAIT_OWNER`.
3. Owner decide with `decision_mode=SIMULATED` → `APPROVED` + fingerprint.
4. Pre-execution re-verify (principal, scope link, approval, consent, live authority, legal profile matrix, hashes).
5. Atomic synthetic execution → exactly one training-artifact record; approval consumed with `idempotency_key`.
6. Idempotent replay (same key + fingerprint) → same result, artifact count stays 1.
7. Negatives covered: pre-approval execute, foreign tenant/org, expired/revoked paths, REJECTED/REWORK, self-approval, tampering, key reuse conflict, concurrent race, mid-failure rollback, INSERT OR REPLACE, unlinked TypedRef.

---

## 7. Artifacts

| Path | Role |
|------|------|
| `services/api/app/m02_test/` | P1-02 regression fixes |
| `services/api/app/p1_03_legal_profile/` | Dot checks + `cross_contour.py` |
| `services/api/app/p1_03a_approval_gate/` | Isolated ApprovalRequest gate |
| `packages/shared-schema/m02-test/` | (consumed) TypedRef schemas |
| `packages/shared-schema/p1-03-legal-profile/` | Zero-duration enum expanded |
| `packages/shared-schema/p1-03a-approval-gate/` | ApprovalRequest + Decision JSON Schemas |
| `docs/ARCHITECTURE/P1-01_M02_TEST.md` | Doc hygiene (`"7"`, `access_denied`) |
| `docs/ARCHITECTURE/P1-03a_REPORT.md` | This report |

---

## 8. Explicit non-effects confirmation

| Claim | Status |
|-------|--------|
| Zero external network / email / Telegram / Slack / webhook | Confirmed — no adapters in package |
| Zero `app.main` changes / mounts | Confirmed — `git diff` empty for `main.py` |
| `#28` head unchanged | `d4f95340a8edf0248622915befa361858e6b83ca` |
| `#29` head unchanged | `fc3c9b4bfabd19045ec528a32b3991664349e75e` |
| `main` not rewritten / force-pushed | Confirmed |
| No merge of `#28`/`#29` into `main` | Confirmed — only integration draft branch |
| Automated Owner approvals | **SIMULATED** |
| Official release / signing / financial | Forbidden / out of scope |
