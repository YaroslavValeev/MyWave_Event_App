# Модель данных — MyWave Event App

**Дата:** 2026-08-24  
**Владелец storage:** `services/api` (+ выбранный engine: SQLite / Postgres)

## 0. Stage 1 implementation note

Публичные id в runtime — **integer autoincrement**, не UUID. UUID остаётся целевым для внешних интеграций (TD-01). Ниже — логическая модель; колонки кода см. SQLAlchemy models.

### ExternalRef + Event venue/calendar (фаза A, 2026-11-07, ADR-0018)

| Сущность / поле | Описание |
|-----------------|----------|
| `external_refs` | `system`, `external_id`, `entity_type`, `entity_id`, `label` — связь Champ ↔ FVLS calendar/contracts/… |
| `events.venue_id` | стабильный код площадки (`venues_catalog`) |
| `events.calendar_event_id` | denormalized ID слота в FVLS Digital Calendar |

Каталоги: `GET /api/v1/rules/venues`, `GET /api/v1/rules/legal-basis-codes`. Discipline codes — уже в `rules_catalog`.

### ConsentRecord (добавлено 2026-08-24)

| Поле | Тип | Обяз. | Описание |
|------|-----|-------|----------|
| id | int | ✓ | PK |
| user_id | int | ✓ | → User |
| purpose | string | ✓ | `terms_of_use` \| `privacy_policy` \| `publish_name_and_results` \| `product_analytics` |
| version | string | ✓ | версия документа, напр. `2026-08-24` |
| source | string | ✓ | `register` \| `profile` |
| granted_at | datetime | ✓ | |
| revoked_at | datetime | | null = активно |

История: при повторном grant предыдущая активная строка того же purpose закрывается `revoked_at`.

### Notification (добавлено 2026-08-24)

| Поле | Тип | Обяз. | Описание |
|------|-----|-------|----------|
| id | int | ✓ | PK |
| user_id | int | ✓ | → User |
| kind | string | ✓ | `role.pending`, `application.submitted`, … |
| title | string | ✓ | |
| body | string | ✓ | |
| entity_type | string | | `user` / `participant` |
| entity_id | string | | |
| is_read | bool | ✓ | |
| created_at | datetime | ✓ | |

### EventChecklistItem (добавлено 2026-08-24)

| Поле | Тип | Обяз. | Описание |
|------|-----|-------|----------|
| id | int | ✓ | |
| event_id | int | ✓ | → Event |
| code | string | ✓ | documents / categories / officials / … + day_* (0.5.8) |
| title | string | ✓ | |
| is_done | bool | ✓ | |
| sort_order | int | ✓ | |
| done_at | datetime | | |
| done_by_user_id | int | | → User |

SoT подготовки — в Event App, не на сайте.

### EventReport (добавлено 2026-10-27, ADR-0012)

| Поле | Тип | Обяз. | Описание |
|------|-----|-------|----------|
| id | int | ✓ | |
| event_id | int | ✓ | unique → Event |
| status | string | ✓ | `draft` \| `published` \| `void` |
| title | string | ✓ | |
| body_markdown | text | ✓ | редактируемая хроника |
| facts_json | text | ✓ | снимок SoT на assemble |
| source | string | ✓ | `template` \| `llm` |
| created_by / updated_by / published_by | int | | → User |
| published_at | datetime | | |

Цифры SoT остаются в `results` / start list; отчёт не дублирует их как второй store.

### Heat / StartListEntry / Run (foundation, 2026-08-24)

**Heat** (≠ TrainingSlot): `event_id`, `category_id?`, `code`, `title`, `heat_number`, `scheduled_at?`, `status` (`planned`\|`ready`\|`on_water`\|`completed`\|`cancelled`).

**StartListEntry**: `heat_id`, `participant_id`, `start_order`, `bib_number?`, `status` (`scheduled`\|`checked_in`\|`ready`\|`on_water`\|`completed`\|`dns`\|`dnf`) + timestamps check-in/ready/on_water/completed.

**Run**: attempt для entry (`attempt_no`, sync status с entry при смене статуса).

### SportRound (CHAMP-03, 2026-12-27)

Иерархия: Event → Category (+discipline) → **SportRound** → Heat (стартовая группа) → StartListEntry → Run.

| Поле | Тип | Обяз. | Описание |
|------|-----|-------|----------|
| id | int | ✓ | PK |
| event_id / category_id | int | ✓ | → Event / Category |
| discipline_code | string | | код каталога |
| round_kind | string | ✓ | `qualification`\|`lcq`\|`quarterfinal`\|`semifinal`\|`final` |
| code / title_ru | string | ✓ | |
| rules_pack_id | string | ✓ | |
| bracket_pack_id | string | | DRAFT pack №808/IWWF |
| lcq_enabled | bool\|null | | решение главного судьи |
| status | string | ✓ | planned\|ready\|live\|completed\|cancelled |

`Heat.sport_round_id` — nullable. Legacy heats **без** круга; квалификация автоматически **не** присваивается. Новые bracket/scoring packs — status `DRAFT` до согласования ГС.

### JudgeHeatAssignment (CHAMP-01 / 0.5.23)

Цепочка доступа судьи: **Judge ID → Event ID → Heat ID**.

| Поле | Тип | Обяз. | Описание |
|------|-----|-------|----------|
| id | int | ✓ | PK |
| event_id | int | ✓ | → Event |
| heat_id | int | | → Heat; `null` только если у события нет заездов |
| judge_user_id | int | ✓ | → User с ролью `judge` |
| assigned_by_user_id | int | ✓ | → User organizer+ |
| created_at | datetime | ✓ | |

Уникальность: `(event_id, heat_id, judge_user_id)`.

### JudgeScore

Лист судьи уникален по `(event_id, heat_id, participant_id, judge_user_id, attempt_no)`. Один спортсмен в двух заездах даёт два независимых листа. Агрегация панели при наличии заездов требует `heat_id` и не смешивает H1/H2. Обновление существующего листа требует `expected_version`. Повтор с тем же Idempotency-Key и другими оценками даёт 409, без тихой перезаписи. Движок берётся только из rule-pack события.

Document upload пишет в существующую таблицу `documents` + файлы `data/documents/{slug}/`.


- Один SoT на инсталляцию приложения.
- UUID (строка) для публичных идентификаторов.
- Soft-delete опционально через `deleted_at`; для Stage 1 допустим hard-delete только админом с audit.
- Временные метки UTC ISO-8601.

## 2. Сущности Stage 1

### User

| Поле | Тип | Обяз. | Описание |
|------|-----|-------|----------|
| id | UUID | ✓ | PK |
| email | string | ✓* | уникальный; *или phone для будущего |
| display_name | string | ✓ | |
| password_hash | string | ✓ | Stage 1 password auth |
| is_active | bool | ✓ | |
| created_at / updated_at | datetime | ✓ | |

### Event

| Поле | Тип | Обяз. | Описание |
|------|-----|-------|----------|
| id | UUID | ✓ | |
| slug | string | ✓ | уникальный URL-ключ |
| title | string | ✓ | |
| description | text | | |
| starts_at / ends_at | datetime | ✓ | |
| venue | string | | |
| status | enum | ✓ | `draft`\|`published`\|`archived` |
| visibility | enum | ✓ | `public`\|`unlisted`\|`private` |
| settings_json | json | ✓ | флаги (judge_can_publish и т.д.) |
| created_by | UUID | ✓ | → User |
| created_at / updated_at | datetime | ✓ | |

### EventMembership

| Поле | Тип | Обяз. | Описание |
|------|-----|-------|----------|
| id | UUID | ✓ | |
| event_id | UUID | ✓ | |
| user_id | UUID | ✓ | |
| role | enum | ✓ | см. USER_ROLES |
| status | enum | ✓ | `invited`\|`active`\|`revoked` |
| created_at | datetime | ✓ | |

Уникальность: `(event_id, user_id, role)` или одна primary role на пользователя (решение реализации: Stage 1 — multi-role rows).

### Category

| Поле | Тип | Обяз. |
|------|-----|-------|
| id | UUID | ✓ |
| event_id | UUID | ✓ |
| code | string | ✓ |
| title | string | ✓ |
| sort_order | int | ✓ |

### Entry (заявка / участник в категории)

| Поле | Тип | Обяз. |
|------|-----|-------|
| id | UUID | ✓ |
| event_id | UUID | ✓ |
| category_id | UUID | ✓ |
| athlete_user_id | UUID | ✓ |
| team_name | string | |
| bib_number | string | |
| status | enum | ✓ | `draft`\|`submitted`\|`accepted`\|`rejected`\|`withdrawn` |
| created_at / updated_at | datetime | ✓ |

### Session (сессия / старт / heat)

| Поле | Тип | Обяз. |
|------|-----|-------|
| id | UUID | ✓ |
| event_id | UUID | ✓ |
| category_id | UUID | |
| title | string | ✓ |
| starts_at | datetime | |
| status | enum | ✓ | `planned`\|`live`\|`finished`\|`cancelled` |

### Result

| Поле | Тип | Обяз. |
|------|-----|-------|
| id | UUID | ✓ |
| event_id | UUID | ✓ |
| session_id | UUID | |
| entry_id | UUID | ✓ |
| judge_user_id | UUID | ✓ |
| payload_json | json | ✓ | дисциплинарно-специфичные поля |
| status | enum | ✓ | `draft`\|`submitted`\|`published`\|`void` |
| published_at | datetime | |
| version | int | ✓ | optimistic lock |
| created_at / updated_at | datetime | ✓ |

### Artifact

| Поле | Тип | Обяз. |
|------|-----|-------|
| id | UUID | ✓ |
| event_id | UUID | ✓ |
| kind | string | ✓ | `document`\|`media`\|`export` |
| storage_key | string | ✓ |
| content_type | string | ✓ |
| created_by | UUID | ✓ |
| created_at | datetime | ✓ |

### AuditEvent

| Поле | Тип | Обяз. |
|------|-----|-------|
| id | UUID | ✓ |
| actor_user_id | UUID | |
| event_id | UUID | |
| action | string | ✓ |
| entity_type / entity_id | string | ✓ |
| payload_json | json | |
| created_at | datetime | ✓ |

### ConsentRecord

| Поле | Тип | Обяз. |
|------|-----|-------|
| id | UUID | ✓ |
| user_id | UUID | ✓ |
| purpose | string | ✓ |
| version | string | ✓ |
| granted_at | datetime | ✓ |
| revoked_at | datetime | |

### CHECKLIST-01 organizer instance (2026-12-25)

| Сущность | Поля | Владелец |
|----------|------|----------|
| Catalog `organizer-checklist` `2026.12.1` | 73 стабильных ID сайта | предложен Knowledge, pinned copy в `packages/shared-schema` |
| `checklist_import_sessions` | `import_id`, уникальный `idempotency_key` одного будущего события, wishes, `consumed_event_id` | Event App |
| `event_organizer_checklists` | `event_id`, `template_version`, уникальный `import_id` | Event App |
| `event_organizer_checklist_items` | `item_id`, status, assignee, due, comment, evidence, `imported_wish` | Event App |

Операционная таблица `event_checklist_items` не заменяется.

## 3. Связи (кратко)

```text
User 1—* EventMembership *—1 Event
Event 1—* Category 1—* Entry *—1 User(athlete)
Event 1—* Session
Entry 1—* Result
Event 1—* Artifact
User 1—* AuditEvent
User 1—* ConsentRecord
```

## 4. Что сознательно отсутствует на Stage 1

- Отдельная сущность `Run` оркестрации AI (это не Personal_Helper merge).
- Репликация в внешний сайт.
- Таблицы Telegram chat mapping (адаптер Stage 4).

## 5. Миграции

- Alembic в `services/api` (целевой стандарт).
- Bootstrap SQLite для local без Postgres.
