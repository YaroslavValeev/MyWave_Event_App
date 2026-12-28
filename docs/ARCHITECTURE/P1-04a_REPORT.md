# P1-04a — Интеграционная приёмка: Event App → Knowledge → Calendar → P1-03a gate

**Источник:** ADR-001, задача `P1-04a`; замечания Dot к P1-04; ограничения интеграции P1-03a  
**Дата:** 2026-12-28  
**Статус:** **DRAFT PR** (не merge / не deploy)  
**Ветка:** `feature/p1-04a-integration-acceptance`  
**Dot Round 1:** `APPROVE WITH CHANGES` на `fd9e077a5c20b7034d47e4bdb2b4a5a53406da19`  
**Round 2:** замечания закрыты поверх этого коммита, без force-push (§3.1)

## 1. Точная база

| Ref | SHA |
|-----|-----|
| `main` (точка ветвления) | `3e2b922b05606e8cc673caed822a82633760d27a` |
| PR `#32` `feature/p1-03a-gate-fixes` | `fd221452d400ea55fb0f0f6576321da69d687de2` |
| Merge-коммит (`--no-ff`, 0 конфликтов) | `6e0c110068355103d55d0ddb5dbb21c537fe1166` |

Родители merge-коммита — ровно два SHA из первых строк таблицы.

---

## 2. Traceability — ограничения P1-03a

Пути — относительно `services/api/app/p1_03a_approval_gate/`, тесты — `services/api/tests/`.

| # | Требование | Решение | Доказательство |
|---|------------|---------|----------------|
| 1 | Отказ при уже открытой транзакции вызывающего | `store.py::begin_controlled_transaction` бросает `OpenTransactionDenied` (подкласс `GateDeniedError`) для открытой сессии, вложенной транзакции, занятого `Connection` и сырой DBAPI-транзакции. Отказ происходит до авторизации и изменений; транзакция вызывающего не трогается | `test_p1_03a_open_transaction.py` |
| 2 | `authority_basis_id` ↔ signer / authority / role / action | `assert_authority_basis_bound` требует точного signer профиля, активную строку реестра, роль, юрлицо и разрешённое действие. Digest включает `legal_entity_id` и `action_type`. Проверка идёт при create и при re-verify | `test_p1_03a_authority_binding.py` |
| 3 | Гонки revoke ↔ execute на раздельных соединениях | Shared-cache in-memory SQLite, отдельное DBAPI-соединение на каждую сессию. Проверены оба порядка для approval и для consent, плюс потоковая гонка без Python-lock | `test_p1_03a_separate_connections.py` |

Allowlist БД расширен ровно на один шаблон: `sqlite:///file:p1-03a-<имя>?mode=memory&cache=shared&uri=true`. Похожие URL (файл, другой режим, лишние параметры) отклоняются. `except Exception` в обоих пакетах нет.

## 3. Traceability — 4 замечания Dot к P1-04

Пути — относительно `services/api/app/p1_04_integration_contracts/`.

| # | Замечание | Решение | Доказательство |
|---|-----------|---------|----------------|
| 1 | Единый контур авторизации, полный `TypedRef` | `authz.py`: все `TypedRef` envelope проверяются по `tenant_id`, `issuer`, `entity_type`, `local_id`. `knowledge.py::resolve_template_ref` ищет по полному `TypedRef` + SHA | `test_p1_04_authz.py`; `test_ambiguous_template_id_resolves_only_by_full_typed_ref` |
| 2 | Идемпотентность, метаданные, жизненный цикл envelope | Digest идентичности включает контракт, версию, `revision_id`, consumer. `verification.py` перед применением сверяет inbox с outbox и preparation, а также TTL, активность версии контракта и отзыв ревизии. Уникальность ревизий закреплена в БД | `test_p1_04_lifecycle.py` |
| 3 | Актуальность Knowledge, реальные SHA-256, allowlist кодов | `CURRENT` / `SUPERSEDED` / `REVOKED` + `revoked_at` отдельно от `VERIFIED`. SHA-256 считается из содержимого и пересчитывается при каждом использовании. Старая версия доступна только через `read_template_for_audit`. Коды ограничены в Pydantic и JSON Schema | `test_p1_04_knowledge.py`; `test_p1_04_schemas.py` |
| 4 | Подтверждение и предварительные даты | `gate_binding.py::record_simulated_confirmation` требует `PROCESSED`, точного совпадения события, ревизии, payload и fingerprint, а также неизменяемую `DecisionRow` (`APPROVED`, `SIMULATED`). Поле `confirmed` удалено. Projection: `PROVISIONAL_TEST`, `is_official_published=False`, `published_date_owner=official_website` — в модели, JSON Schema и CHECK-ограничениях БД | `test_p1_04a_integration_acceptance.py`; `test_projection_*` |

### Как gate узнаёт, что право утрачено

`target_guard.py` в P1-03a принимает зарегистрированную проверку для типа объекта. `gate_binding.py` регистрирует её для ревизии паспорта. Проверка вызывается при create, при решении `APPROVED`, при execute и при replay. Если тип требует проверки, а она не зарегистрирована, gate отказывает.

Зависимость односторонняя: P1-04 импортирует P1-03a только в `gate_binding.py`; P1-03a о P1-04 не знает.

### Что доказывает `ConfirmationRecord`

`ConfirmationRecord` подтверждает **решение** владельца: `APPROVED` в `DecisionRow` относится именно к этой обработанной ревизии. Он **не доказывает исполнение**. Исполнение доказывает только артефакт P1-03a, созданный `execute_live`. Подтверждение можно записать и до исполнения, поэтому его наличие ничего не говорит об артефакте.

---

## 3.1. Round 2 — замечания Dot

### Отмена и отзыв важнее Knowledge

У проекции Calendar появилось поле `date_validity`. Даты видны в `starts_at` / `ends_at`, только пока оно равно `ACTIVE`. Иначе эти поля пусты, а прежние даты лежат в `invalidated_dates`. Потребитель, который не знает о новом поле, тоже не покажет старую дату как действующую.

| Событие в Event App | `date_validity` | Когда меняется |
|---------------------|-----------------|----------------|
| Создана новая ревизия, ещё не обработана | `SUPERSEDED` | в транзакции создания ревизии |
| `revoke_revision` показанной ревизии | `REVOKED` | в транзакции отзыва |
| Обработана ревизия `CANCELLED` | `CANCELLED` | при обработке |
| Обработана ревизия `REVOKED` / `SOURCE_REVOKED` | `REVOKED` | при обработке |

- Отменяющей ревизии Knowledge не нужен: шаблон может быть отозван, устареть или отсутствовать. Поля `knowledge_*` в проекции тогда пусты.
- Контур и `TypedRef`, целостность, срок доставки и активность версии контракта проверяются как раньше.
- Для новых дат (`SCHEDULED`, `RESCHEDULED`) актуальный шаблон обязателен, в том числе если ссылка на него не указана.
- История хранит ревизию, даты и `date_validity` каждого перехода; прежние записи не меняются.
- Если отмена отклонена (например, просрочена), прежние даты всё равно остаются `SUPERSEDED`.

Попутно исправлен дефект схемы: envelope без `knowledge_template_ref` или `registration_deadline` отклонялся, потому что модель передаёт `null`, а JSON Schema его не допускала.

### `CONFLICT` переживает rollback, чужой отправитель его не ставит

`receive_envelope` и `deliver_outbox_to_inbox` работают в собственной транзакции (`boundary.py`). `CONFLICT` фиксируется **до** того, как вызывающий получит исключение, поэтому его rollback ничего не отменяет. Если у вызывающего есть незафиксированные изменения, приём отказывает и не трогает их.

Порядок проверок в `receive_envelope`; до шага 5 запись в БД невозможна:

1. credential отправителя (`senders.py`, реестр на сервере);
2. схема envelope;
3. контур всех `TypedRef`;
4. отправитель говорит от своего producer, tenant и issuer; payload соответствует своему SHA-256;
5. поиск ключа. Ключ другого потока отклоняется без карантина, конфликт в своём потоке ставит `CONFLICT`.

Карантин меняет только статус сообщения в inbox. Preparation и проекция Calendar не перезаписываются. Обработка сначала берёт блокировку записи, поэтому не может затереть `CONFLICT`, поставленный через другое соединение.

---

## 4. Журнал полного цикла `M02-TEST`

Вывод `python3 -m pytest -q -s tests/test_p1_04a_integration_acceptance.py::test_full_m02_test_cycle`:

```text
01 knowledge.resolve: VERIFIED/CURRENT sha256=687b94b718e6…
02 event_app.prepare+outbox: p1-04-rev-0001 outbox=PENDING
03 inbox.deliver: inbox=RECEIVED
04 calendar.project: inbox=PROCESSED date_status=PROVISIONAL_TEST
05 gate.create_approval_live: status=WAIT_OWNER
06 gate.decide_live: APPROVED mode=SIMULATED
07 gate.execute_live: replayed=False artifacts=1
08 confirmation.record: mode=SIMULATED
09 gate.replay_live: replayed=True artifacts=1
```

Между шагами 05 и 06 тест дополнительно проверяет, что execute до решения владельца отклонён.

---

## 5. Таблица негативных тестов

### 5.1. Цикл P1-04a: ранее выданный `APPROVED` теряет право

Во всех строках, кроме двух контрольных в конце, `execute_live`, `replay_live` и подтверждение отклоняются, новые артефакты не появляются.

| Сценарий | Тест | Причина отказа |
|----------|------|----------------|
| Новая ревизия с другими датами | `test_date_change_in_new_revision_revokes_the_right` | `GateDeniedError` |
| Новая ревизия создана, но не доставлена | `test_undelivered_new_revision_already_revokes_the_right` | `revision_superseded`; Calendar: `SUPERSEDED` |
| Knowledge отозван, затем событие отменено | `test_cancellation_reaches_calendar_after_knowledge_is_revoked` | `GateDeniedError`; Calendar: `CANCELLED`, история сохранена |
| Отозван шаблон Knowledge | `test_revoked_knowledge_template_revokes_the_right` | `knowledge_revoked` |
| Отозван источник Knowledge | `test_revoked_knowledge_source_revokes_the_right` | `knowledge_revoked` |
| Источник отозван после execute | `test_revoked_knowledge_after_execution_blocks_replay_and_keeps_artifact` | `knowledge_revoked`; артефакт сохранён |
| Вышла новая версия шаблона | `test_superseded_knowledge_revokes_the_right` | `knowledge_not_current` |
| Отозвана ревизия | `test_revoked_revision_revokes_the_right` | `revision_revoked`; Calendar: `REVOKED` |
| Конфликтующий повтор, вызывающий сделал rollback | `test_conflicting_replay_survives_caller_rollback_and_revokes_the_right` | `CONFLICT` виден новой сессии; данные не изменены |
| Подменено сохранённое сообщение | `test_tampered_stored_message_revokes_the_right` | `envelope_tampered` |
| Отозвано само согласование | `test_revoked_approval_cannot_be_executed_or_confirmed` | `ApprovalRevoked` |
| Точный дубль сообщения (контроль) | `test_exact_duplicate_message_keeps_the_right` | право сохраняется, 1 артефакт |
| Конфликт от чужого отправителя (контроль) | `test_unauthorized_sender_cannot_quarantine_an_active_stream` | `SenderDenied`; поток не затронут, право сохраняется |

### 5.2. Цикл P1-04a: право не возникает

| Сценарий | Тест | Результат |
|----------|------|-----------|
| Сообщение потеряно: только outbox / только доставлено | `test_unprocessed_revision_cannot_enter_the_gate` | заявка не создаётся |
| Потеряно первое сообщение | `test_first_message_lost_means_no_target_at_all` | `TargetBindingDenied` |
| `REWORK` и `REJECTED` | `test_rework_and_rejected_give_no_right` | `ApprovalNotApproved` |
| Основание отозвано до решения | `test_ineligible_target_cannot_be_approved_but_can_be_reworked` | `APPROVED` невозможен, `REWORK` возможен |
| `decision_mode=LIVE` | `test_only_simulated_decisions_are_accepted` | отказ валидации |
| Проверка объекта не зарегистрирована | `test_gate_fails_closed_without_a_registered_guard` | `TargetGuardDenied` |
| Payload заявки не описывает живую ревизию | `test_approval_payload_must_describe_the_live_revision` | `TargetGuardDenied` |
| Изменение `DecisionRow` | `test_decision_row_is_immutable` | `immutability_violation` |

### 5.3. Подтверждение

| Сценарий | Тест |
|----------|------|
| Клиент прислал `confirmed` / `confirmed_at` | `test_client_confirmed_flag_is_not_accepted` |
| Только outbox или только доставлено | `test_confirmation_requires_processed_not_delivered` |
| Обработано, но не согласовано | `test_processed_is_not_approved` |
| Не совпали событие, ревизия, payload, fingerprint или envelope | `test_confirmation_requires_exact_match` |
| Согласование другого объекта | `test_approval_of_another_target_cannot_confirm_the_passport` |
| Bearer агента, поддельный, чужого владельца | `test_only_the_owner_bearer_can_confirm` |
| Повторное подтверждение | `test_confirmation_is_recorded_once` |

### 5.4. P1-04: контур, envelope, Knowledge

| Сценарий | Тест |
|----------|------|
| Чужая организация внутри tenant A | `test_foreign_organization_inside_tenant_a_is_refused` |
| Вложенный issuer B в envelope tenant A | `test_nested_foreign_issuer_inside_tenant_a_envelope_is_refused` |
| Вложенный чужой tenant; неверный `entity_type` | `test_nested_foreign_tenant_is_refused`, `test_wrong_entity_type_is_refused_by_the_server_contour` |
| Один `template_id` под разными `TypedRef` | `test_ambiguous_template_id_resolves_only_by_full_typed_ref` |
| Тот же ключ и payload, другая ревизия / consumer / версия | `test_same_key_and_payload_with_other_identity_conflicts` |
| Другой `contract_id` | `test_other_contract_id_is_not_representable` |
| Тот же `revision_id`, другое содержимое | `test_same_revision_id_with_different_content_is_refused` |
| Подмена метаданных или payload в inbox | `test_tampered_inbox_metadata_is_never_applied`, `test_tampered_payload_is_never_applied` |
| Согласованная подделка inbox; inbox и outbox | `test_consistently_forged_inbox_is_caught_by_the_outbox`, `test_forged_inbox_and_outbox_are_caught_by_the_preparation` |
| Истёк срок доставки | `test_expired_envelope_refused_at_every_stage` |
| Неактивная версия контракта | `test_inactive_contract_version_refused_at_write`, `test_contract_version_deactivated_in_flight` |
| Отозванная ревизия на каждом этапе | `test_revoked_revision_refused_at_every_stage` |
| Подмена содержимого шаблона | `test_tampered_content_is_refused_on_lookup_and_use` |
| Старая проверенная версия — только аудит | `test_superseded_verified_version_is_audit_only` |
| Код вне allowlist | `test_code_outside_allowlist_rejected_by_both_layers` |
| Projection объявляет дату опубликованной | `test_projection_can_never_claim_published_dates` |

### 5.5. Round 2: отмена и приём сообщений

| Сценарий | Тест |
|----------|------|
| Отмена без пригодного Knowledge, все виды | `test_withdrawal_is_projected_without_usable_knowledge` |
| Послабление не действует для новых дат | `test_withdrawal_exemption_does_not_leak_to_new_dates`, `test_new_dates_without_a_template_are_refused` |
| Отмена из чужого контура или с чужим шаблоном | `test_foreign_withdrawal_is_refused`, `test_withdrawal_with_template_outside_the_contour_is_refused` |
| Отмена просрочена, подменена или версия контракта неактивна | `test_withdrawal_still_passes_every_transport_check`, `test_unsendable_withdrawal_is_refused_at_write` |
| Запоздавшая ревизия при ожидающей более новой | `test_late_revision_is_not_shown_as_active_while_a_newer_one_is_pending` |
| Недействующие даты показаны как действующие | `test_schema_and_model_never_show_invalid_dates`, `test_cancelled_row_cannot_be_flipped_back_to_active` |
| Конфликт обнаружен при доставке из outbox | `test_conflict_found_by_the_relay_is_persisted_too` |
| Незафиксированные изменения вызывающего | `test_uncommitted_caller_work_is_refused_and_kept` |
| Неизвестный credential | `test_unknown_credential_stores_nothing` |
| Законный отправитель другого контура использует чужой ключ | `test_authorized_sender_of_another_contour_cannot_quarantine_by_key` |
| Повреждённый повтор | `test_corrupted_replay_is_refused_without_quarantine` |
| Карантин во время обработки того же сообщения | `test_quarantine_cannot_slip_in_while_the_message_is_being_applied` |

Оба обязательных сценария с `CONFLICT` проверены на общем и на раздельных соединениях SQLite.

### 5.6. P1-03a

| Сценарий | Тест |
|----------|------|
| Открытая транзакция сессии, до авторизации и изменений | `test_open_session_transaction_refused_before_auth_and_state` |
| То же для каждой `*_live` операции | `test_every_live_operation_refuses_an_open_transaction` |
| Сырая DBAPI-транзакция; занятое соединение | `test_raw_dbapi_transaction_on_shared_connection_refused`, `test_session_bound_to_open_connection_refused` |
| Та же организация, другой signer | `test_create_refuses_same_org_basis_of_another_signer`, `test_reverify_refuses_same_org_basis_of_another_signer` |
| Полномочие на другое действие | `test_create_refuses_basis_granted_for_another_action`, `test_reverify_refuses_basis_regranted_for_another_action` |
| Роль не допускает действие | `test_create_refuses_role_not_permitted_for_action`, `test_reverify_refuses_role_not_permitted_for_action` |
| Отозвана строка реестра | `test_revoked_registry_row_refused_at_create_and_reverify` |
| Revoke раньше execute (approval, consent) | `test_revoke_commits_first_then_execute_refused` |
| Execute раньше revoke (approval, consent) | `test_execute_commits_first_then_revoke_keeps_artifact_consistent` |
| URL, похожий на разрешённый | `test_shared_memory_allowlist_rejects_lookalikes` |

---

## 6. Проверка

Локально: Python 3.12, из `services/api`.

| Набор | Результат |
|-------|-----------|
| `test_m02_test_*.py` | 117 passed |
| `test_p1_03_legal_profile_*.py` | 120 passed |
| `test_p1_03a_*.py` | 106 passed |
| `test_p1_04_*.py` | 250 passed |
| `test_p1_04a_*.py` | 48 passed |
| **Целевые, всего** | **641 passed** |
| **Полный `python3 -m pytest -q`** | **772 passed**, 1 warning (deprecation в `fastapi.testclient`) |

---

### `NOT RUN`

Этот PR не проверял и не доказывает:

| Что | Статус | Что использовано вместо |
|-----|--------|-------------------------|
| Реальный транспорт между системами | **`NOT RUN`** | вызовы функций в одном процессе |
| Подпись сообщений | **`NOT RUN`** | синтетический credential в памяти и сверка записей в одной БД |
| Postgres | **`NOT RUN`** | in-memory SQLite |
| Решение реального владельца | **`NOT RUN`** | `decision_mode=SIMULATED` |

---

## 7. Решения, которые стоит проверить на ревью

1. **Контракт стал `2.0.0`, версия `1.0.0` — `RETIRED`.** `producer`, `consumer` и `deadline` теперь обязательны, поэтому старые envelope несовместимы.
2. **Подтверждение перенесено** из `store.py` в `gate_binding.py` и требует живой Bearer того владельца, который принял решение.
3. **Конфликтующий повтор снимает право с исходного сообщения.** Это fail-closed: авторизованный отправитель может заблокировать ревизию в своём потоке, но не подменить её. Чужой отправитель не может ничего (§3.1).
4. **Срок доставки ограничивает только транспорт.** Ревизия, применённая вовремя, после `deadline` остаётся действительной; срок согласования контролирует сам P1-03a.
5. **Закрыто в Round 2: отмена больше не зависит от Knowledge.** Раньше отмена без актуального шаблона не доходила до Calendar; теперь доходит (§3.1).
6. **`receive_envelope` требует реестр отправителей и credential.** Сигнатура изменилась; доставка из собственного outbox credential не требует.
7. **`CONFLICT` не меняет Calendar.** Исполнение запрещено, но даты остаются `ACTIVE`: по условию карантин не перезаписывает бизнес-данные. Чтобы снять их, нужны `revoke_revision` или новая ревизия.
8. **`SUPERSEDED` и `REVOKED` записываются в проекцию из транзакции Event App.** Это возможно, потому что контур работает в одной БД. При реальном транспорте понадобится отдельное сообщение об отзыве.

## 8. Подтверждение отсутствия побочных эффектов

| Утверждение | Статус |
|-------------|--------|
| `services/api/app/main.py` | diff с `3e2b922b…` пустой; контуры не смонтированы |
| Внешние эффекты (сеть, email, Telegram, Slack, webhook) | нет адаптеров и сетевых импортов |
| Решения владельца | только `decision_mode=SIMULATED` |
| Исторический `M02` и 9 неоднозначных записей P0 | не импортированы; остаются в deny-list |
| `#28` | head `d4f95340a8edf0248622915befa361858e6b83ca`, не изменён |
| `#29` | head `fc3c9b4bfabd19045ec528a32b3991664349e75e`, не изменён |
| `#26` | head `d6e40a1be505771c6371b07b5efa2d01c39cea1a`, не изменён |
| `#32` | head `fd221452d400ea55fb0f0f6576321da69d687de2`, не изменён |
| `CHECKLIST-01`, `m02_test/`, `p1_03_legal_profile/`, `releases/` | файлы не изменены |
| Production БД, секреты, реальные персональные данные | не использовались; только in-memory SQLite и синтетика |
| Merge / deploy | не выполнялись |

## 9. Pending и риски

- **Pending:** ревью Dot и решение владельца по merge. PR включает коммит `#32`, поэтому порядок слияния `#32` и этого PR нужно согласовать.
- **Риск:** блокировки проверены на in-memory SQLite. Поведение на Postgres этим PR не доказано.
- **Риск:** целостность опирается на сверку трёх записей в одной БД, а не на криптографическую подпись. Для реального транспорта понадобится подпись сообщений: credential отправителя в этом PR синтетический.
