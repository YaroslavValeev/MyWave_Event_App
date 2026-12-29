# P1-03a — Integration, regressions, isolated synthetic ApprovalRequest gate

**Источник:** ADR-001 task `P1-03a`; Dot acceptance P1-02/P1-03 + GO на integration  
**Задача:** `P1-03a` / merge `#28` + `#29` + regressions + ApprovalRequest gate  
**Дата:** 2026-12-28  
**Статус:** **DRAFT PR** (не merge / не deploy)  
**Dot Round 2:** блокеры закрыты на `feature/p1-03a-approval-gate` (база `be51b7c8…`)  
**Dot Round 3:** 4 оставшихся bypass закрыты на `feature/p1-03a-gate-fixes` (база `1c9e3cfadd729f2b63c3bf5d77116ef789cb7a75`)  
**P1-04a:** отказ при открытой транзакции, точная привязка `authority_basis_id`, гонки на раздельных соединениях — см. [P1-04a_REPORT.md](P1-04a_REPORT.md)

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
| Pre-exec re-verify | Live principal+link, DecisionRow binding, APPROVED+not expired, live consent, full `assert_registry_allows_profile`, 5-status matrix, live target version, fingerprint/hash match |
| Atomic idempotent execute | Single session + `BEGIN IMMEDIATE` where idle; unique `idempotency_key`; replay only after authz/reverify; conflict on key reuse with different payload; race → 1 success; injectable failure → full rollback |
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
python3 -m pytest tests/test_m02_test_*.py tests/test_p1_03_legal_profile_*.py tests/test_p1_03a_*.py -q
# 302 passed
python3 -m pytest -q
# 433 passed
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
| `services/api/app/p1_03a_approval_gate/` | Isolated ApprovalRequest gate + live M02 auth |
| `packages/shared-schema/m02-test/` | (consumed) TypedRef schemas |
| `packages/shared-schema/p1-03-legal-profile/` | Zero-duration enum expanded |
| `packages/shared-schema/p1-03a-approval-gate/` | ApprovalRequest + Decision + DecisionCommand + ExecutionResult |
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

---

## 9. Dot Round 2 — closure

| # | Blocker | Fix | Evidence |
|---|---------|-----|----------|
| 1 | Replay must not bypass authorization | `execute_approved_action` вызывает `reverify_before_execute` **до** lookup/return артефакта | `test_replay_denied_for_foreign_viewer_and_revoked_actor`: B / viewer / revoked M02 membership → deny; count=1; authorized A replay OK |
| 2 | Live M02 principal + single TypedRef registry | `CrossContourTypedRefLinkRow` расширен (`p1_03_event_id`, `principal_id`, `principal_role`, `link_digest`); дубль `CrossContourLinkRow` удалён; `live_auth.py`: Bearer → SessionStore → membership/event_role/authority → ServerScope | `test_p1_03a_live_auth.py`; E2E positives через `issue_gate_bearer`; revoke session/membership/event_role/authority блокирует execute/replay |
| 3 | Full legal policy in reverify | `assert_registry_allows_profile` (LE/PD/link/evidence/signer/window) + consent + 5-status + fingerprint | Negatives: revoke evidence / LegalEntity / PDOperator / entity link / смена signer role |
| 4 | Full decision binding | Fingerprint включает `expires_at` (ISO-8601 UTC), initiator, assigned approver; `DecisionCommand.expected_fingerprint`; execute читает immutable `DecisionRow`; DB triggers на identity-поля и APPROVED без DecisionRow | Tamper `expires_at` / assigned_approver / forge APPROVED / wrong fingerprint → refuse |
| 5 | Single-tx atomicity + revoke race | `execute_approved_action(session, …)` одна сессия; проверки + artifact + consume в одной TX; `BEGIN IMMEDIATE` на idle connection | two-session race: revoke vs execute и consent revoke vs execute — согласованный исход |
| 6a | Verified `target_object_version` | Таблица `p1_03a_target_object_versions`, seed `TARGET_A=v1`; execute читает live version | `test_live_target_version_change_denied` |
| 6b | Synthetic contract bounds | `idempotency_key` только `^p1-03a-idem-[a-z0-9-]{1,96}$`; `ExecutionResult` allowlist | schema + Pydantic validators |

**Pytest (Round 2):** target suite **293 passed**; full **424 passed**.  
**`services/api/app/main.py`:** не изменялся.

---

## 10. Dot Round 3 — closure of 4 remaining bypasses

База: `1c9e3cfadd729f2b63c3bf5d77116ef789cb7a75` (`main`). Ветка: `feature/p1-03a-gate-fixes`.  
**Не трогали:** `services/api/app/main.py`, PR `#28`/`#29`/`#26`, `CHECKLIST-01`, `main`, prod DB, secrets, real PII, любые `p1_04*`.

| # | Remaining bypass | Fix | Evidence |
|---|------------------|-----|----------|
| 1 | Public pre-built `ServerScope` / `_exec` replay after live deny | Единственный публичный boundary: `create_approval_live` / `decide_live` / `execute_live` / `replay_live` / `revoke_live` (Bearer → SessionStore → membership/event_role/authority → server-built `ServerScope`). Store helpers `_create_approval_request` / `_decide` / `_execute_approved_action` / `_replay_execution_result` / `_revoke_approval` — private (не в `__all__`). Acceptance-тесты больше не вызывают `_exec` со stale scope | `test_replay_denied_for_foreign_viewer_and_revoked_actor` только через `replay_live`; positives/isolation/negatives/idempotency → live API |
| 2 | Client `replay: bool` permission switch | Удалён client flag. Две операции: `execute_live` (`GATE_ACTION_EXECUTE`, first-time only) и `replay_live` (`GATE_ACTION_REPLAY`, read-only). `AlreadyExecutedUseReplay` если execute видит готовый артефакт. Replay **никогда** не создаёт артефакты; execute **никогда** не читает stored result под execute-permission | `test_replay_permission_cannot_first_time_execute` (0 artifacts); `test_execute_permission_cannot_bypass_revoked_replay`; E2E через `execute_live` затем `replay_live` |
| 3 | Target / `authority_basis_id` bound loosely | `TargetObjectVersionRow` → `(tenant_id, organization_id, event_id, TypedRef issuer+entity_type+local_id)` + `target_object_ref` unique in contour. `AuthorityBasisBindingRow` фиксирует exact `authority_id` / signer / role / tenant / org / `valid_from`/`valid_to` / version / digest vs live `AuthorityRegistryRow`. Проверка на `create` и `_reverify_before_execute` | `test_target_object_from_foreign_contour_denied` (A→TARGET_B); `test_authority_basis_from_foreign_contour_denied` (A→AUTHORITY_BASIS_B); `test_authority_basis_wrong_version_digest_denied_at_execute` |
| 4 | `live_auth` вне TX + swallow `except Exception` в race | `live_auth._run_in_controlled_tx`: `BEGIN IMMEDIATE` + resolve live principal/link + legal/state mutation в одной TX; всегда `commit` или `rollback`. `assert_session_txn_closed` после execute/replay/deny. Детерминированные sequence-тесты revoke↔execute и consent↔execute; barrier race без bare `except Exception` — только `GateDeniedError` / `OperationalError` | `test_revoke_commits_first_then_execute_refused`; `test_execute_commits_first_then_revoke_keeps_artifact`; consent seq1/seq2; `test_two_session_lock_serialization_exact_exceptions`; `test_session_not_left_open_after_execute_replay_deny` |

**Pytest (Round 3):** target suite **302 passed**; full **433 passed**.  
**`services/api/app/main.py`:** не изменялся.  
**Owner decisions:** все automated approvals остаются **`decision_mode=SIMULATED`**.
