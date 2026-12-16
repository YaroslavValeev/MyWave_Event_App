# FVLS Contract System × Champ App — план интеграции

Дата: 2026-11-07  
Статус: docs-first (код не начат)  
Канон границ: [ADR-0018](../ARCHITECTURE/decisions/ADR-0018-fvls-contract-system-adapter.md)  
Запрос: интеграция договорной системы в организацию соревнований (ФВЛС Москва)

## 1. Что обнаружено (база Champ App 0.5.19)

| Нужно по ТЗ | Уже есть в Champ App | Разрыв |
|-------------|----------------------|--------|
| Athlete ID | `User.athlete_id` (`MW-XXXXXXXX`) | OK |
| Event ID | Event PK + slug | OK; нет стабильной связи с календарём Федерации |
| Discipline ID | строки / codes в Category + EventRulesProfile | нет канонического Discipline entity/ID |
| Venue ID | `Event.venue` string | нет Venue entity/ID |
| Договорные основания | ConsentRecord Stage 1 (terms/privacy/publish/analytics) | нет связки с Contract System, нет комплекта «на событие» |
| Меддопуск | `Participant.has_medical_cert` | нет доказательств/срока/основания отказа |
| Согласия представителей | нет | нужна модель guardian ↔ minor |
| Стартовые списки / заявки | applications, heats, start list | нет «списков делегаций» как сущности |
| Регламенты | EventRulesProfile FVLS/IWWF | OK как спортивный rule pack; не договорной комплект |
| Экипировка / символика | нет | contract purposes |
| Media Center / аккредитация | лента публикаций 0.5.16; Photographer Mode — нет | адаптер + permits |
| Спортпрофиль / финансы | нет outbound | адаптеры после подтверждения |
| Отмена мероприятия | статусы Event есть | нет каскада обязательств Contract/Finance |
| История протоколов | ProtocolRevision + Result lifecycle | OK; экспорт во внешние контуры — политика |

**Критическое правило ТЗ (закреплено в ADR-0018):**  
отсутствие рекламного / медиа / необязательного commercial image consent **не** = отказ в спортивном допуске. Отказ только с `legal_basis_code`.

## 2. Почему это важно

Без явных границ команда начнёт дублировать договоры в Event App или блокировать допуск «из осторожности». Тогда сломаются: минимализм UX, PWA, и принцип SoT соревнования (ADR-0001 / ADR-0003).

## 3. Целевая формула

```
Календарь Федерации ──links──► Champ Event (SoT спорта)
         │                         │
         │                         ├── EligibilityGate (спорт/мед/guardian + legal_basis)
         │                         ├── Start lists / delegations / protocols / results
         │                         └── refs → Contract System / Media / Finance
         │
         └── Contract System (SoT договоров и подписей)
```

Champ App оркестрирует **спортивный процесс**; Contract System оркестрирует **договорной комплект**; календарь связывает внешние ID.

## 4. Карта задач ТЗ → реализация

| # | Задача ТЗ | Слой | Фаза | Критерий готовности |
|---|-----------|------|------|---------------------|
| 1 | Связать Athlete / Event / Discipline / Venue + договорные основания | schema + adapter | A | `EventLink` + `ContractBinding` с внешними ID |
| 2 | Автокомплект документов на мероприятие | Contract adapter | B | `GET …/events/{id}/contract-pack` → список refs/status |
| 3 | Спорт/мед допуски | EligibilityGate | B | gate decision + basis; мед ≠ media consent |
| 4 | Согласия законных представителей | Consent + guardian | B | minor не стартует без guardian purpose (спорт/мед) |
| 5 | Стартовые списки, заявки, делегации | Champ core | C | Delegation + экспорт; start list уже есть |
| 6 | Регламенты | EventRulesProfile | A/C | версия pack на Event; checklist «регламент применён» |
| 7 | Экипировка / символика | Contract purposes | C | optional gate только если регламент требует |
| 8 | Права освещения → Media Center | adapter out | D | publish только confirmed rights package |
| 9 | Разрешения фото/оператор/вещатель | Media permits | D | accreditation badge + scope |
| 10 | Результаты/протоколы → спортпрофиль | adapter out | D | только published / approved revision |
| 11 | Расходы → финансы | adapter out | D | только confirmed expenses |
| 12 | Отмена + корректировка обязательств | Event cancel flow | E | cascade cancel/amend refs + audit |

## 5. Целевые сущности (черновик shared schema)

Не путать с SoT договоров: это **проекции и связи** в Champ App.

| Сущность | Обязательные поля | Owner | Lifecycle |
|----------|-------------------|-------|-----------|
| `ExternalRef` | system, external_id, entity_type, entity_id | Champ | create/update |
| `ContractBinding` | event_id, purpose, contract_ref, status, version | Champ+Contract | draft→signed→void |
| `EligibilityDecision` | subject_id (athlete/participant), event_id, allowed, legal_basis_code, reason, decided_at | Champ | immutable + supersede |
| `GuardianLink` | minor_user_id, guardian_user_id, relation, status | Champ | pending→active→revoked |
| `Delegation` | event_id, org_name, members[] | Champ | draft→submitted→accepted |
| `MediaPermit` | event_id, person/org, role (photo/camera/broadcast), scope, contract_ref | Champ+Media | issued→revoked |
| `CancelCase` | event_id, reason, cascade_status | Champ | open→closed |

**Discipline ID / Venue ID:** ввести стабильные коды (`discipline_code`, `venue_id`) рядом со строками; миграция без ломки UI.

## 6. Eligibility policy (минимум)

**Блокируют допуск (при наличии основания в регламенте/законе):**

- нет обязательного спортивного согласия / регламентного допуска;
- нет действующего меддопуска, если регламент события требует;
- несовершеннолетний без согласия законного представителя на участие;
- дисквалификация / отказ организатора с зафиксированным `legal_basis_code`.

**Не блокируют допуск:**

- нет `publish_name_and_results` (уже маскируем ФИО);
- нет рекламного согласия;
- нет подписки на медиапрограмму;
- нет необязательного commercial image license.

Каждый `allowed=false` → audit + UI показывает основание.

## 7. Последовательность работ

| Шаг | Что | Rollback | Авто / Owner |
|-----|-----|----------|--------------|
| 0 | ADR-0018 + этот план + index | revert docs | auto |
| A | ExternalRef + discipline/venue codes + calendar_event_id | feature flag off | auto + owner IDs |
| B | ContractBinding + pack API (mock/stub) + EligibilityGate + guardian | flag off | auto; legal texts — owner |
| C | Delegation + equipment purposes + rules checklist | flag off | auto |
| D | Media Center / sports profile / finance outbound (stubs→real) | flag off | **owner API keys + endpoints** |
| E | CancelCase cascade | flag off | auto + owner policy |
| F | Integration dry-run (4 роли) | seed reset | **owner + 1–2 участника** |

Совместимость: до включения `ENABLE_FVLS_CONTRACTS=1` поведение 0.5.19 без изменений.

## 8. Dry-run сценарий (критерий приёмки ТЗ)

Роли: организатор, судья, взрослый спортсмен, несовершеннолетний + законный представитель.

1. Организатор создаёт Event, привязывает calendar/venue/discipline, получает contract-pack.
2. Взрослый: заявка → медфлаг → **без** media consent → допуск **разрешён**, ФИО маскируется публично.
3. Minor: guardian consent на участие → допуск; без guardian → отказ с basis.
4. Судья: scoring → protocol revision → published results.
5. Outbound stubs: media rights / sports profile / expense refs логируются.
6. Cancel сценарий на копии события: обязательства помечены amend/cancel.

PWA: сценарий на телефоне + desktop; без раздувания UI (статусы + ссылки).

## 9. Риски

| Риск | Митигация |
|------|-----------|
| Дублирование памяти договоров | только refs; тексты в Contract System |
| Два оркестратора допуска | один EligibilityGate в Champ API |
| Блокировка «из осторожности» без basis | тест на media-consent ≠ deny |
| Календарь vs Event SoT | ExternalRef; не reverse-sync без ADR |
| Раздувание UI | статусы/checklist, deep-link наружу |
| Нет API Contract System | фазы A–C на stub; D ждёт owner |

## 10. Блокирующие вопросы владельцу

Без ответов нельзя закрыть фазу D (и часть A):

1. Базовый URL / OpenAPI FVLS Contract System и кто выдаёт service credentials?
2. Кто SoT цифрового календаря (система + поле ID)?
3. Идентификаторы Venue / Discipline: есть ли федеральный справочник?
4. Endpoint’ы Media Center, спортпрофиля, финансового контура?
5. Каталог `legal_basis_code` (минимум 10 кодов) утверждается юристом ФВЛС?

## 10a. Рекомендуемые ответы владельца (MVP-default)

**Статус: УТВЕРЖДЕНО владельцем 2026-11-07** (сообщение t104u).  
Ниже — канонические ответы MVP. URL/имена систем можно уточнять без ломки ADR-0018; смена границ — только новым ADR.

### 1) Contract System — URL / OpenAPI / credentials

**Ответ:** до появления боевого Contract API работаем в режиме **stub + contract-ref**.

| Параметр | MVP-default |
|----------|-------------|
| Base URL (prod) | `https://contracts.fvls.ru/api/v1` *(placeholder; заменить при выдаче)* |
| Base URL (staging) | `https://contracts-staging.fvls.ru/api/v1` или mock в Champ: `/api/v1/adapters/fvls-contracts/*` |
| OpenAPI | хранить копию в `docs/API/external/fvls-contracts.openapi.yaml` после выдачи; до этого — минимальный внутренний контракт адаптера |
| Auth | service account **Champ → Contracts**: `FVLS_CONTRACTS_CLIENT_ID` + `FVLS_CONTRACTS_CLIENT_SECRET` только в `.env` / secret store; ротация у владельца ФВЛС IT |
| Кто выдаёт credentials | владелец ФВЛС (Ярослав) + ответственный IT Contract System; Champ App **не** шарит пользовательские JWT во внешнюю систему |
| Scope MVP | `pack.read`, `binding.read`, `binding.write_status`, `signature.status` — без полного CRUD шаблонов в Champ |

**Почему так:** не блокируем фазы A–C ожиданием прод-URL; outbound реальный включаем флагом, когда URL и секреты выданы.

### 2) SoT цифрового календаря

**Ответ:** SoT календаря = **FVLS Digital Calendar** (федеральный контур), не Champ App и не Site_MyWave как единственный источник.

| Параметр | MVP-default |
|----------|-------------|
| Система | `fvls_calendar` |
| Поле связи в Champ | `ExternalRef(system=fvls_calendar, entity_type=event, external_id=calendar_event_id)` |
| Направление MVP | Calendar → создаёт/утверждает слот → Champ Event получает `calendar_event_id` (link-on-create или link-later) |
| Обратная запись | только статус соревнования (`draft/live/completed/cancelled`) — **по ADR**, без переноса roster/results в календарь |
| Если календаря ещё нет в API | хранить `calendar_event_id` вручную (строка/UUID) у Event; UI — одно поле «ID в календаре ФВЛС» |

**Почему так:** календарь остаётся связующим звеном экосистемы; Champ не становится вторым календарём (ADR-0001 / 0018).

### 3) Venue ID / Discipline ID

**Ответ:** двухслойная модель — **федеральный код + локальная подпись**.

| Тип | MVP-default | Пример |
|-----|-------------|--------|
| Discipline ID | канон Champ `rules_catalog` codes | `wakeboard_boat`, `wakeboard_cable`, `wakesurf_boat`, `wakeskim` (как в `domain/rules_catalog.py`) |
| Расширение | префикс `fvls:` если федерация выдаст свой справочник | `fvls:WB-BOAT` → map на `wakeboard_boat` |
| Venue ID | `venue_{slug}` стабильный slug + display name; федеральный ID — optional ExternalRef | `venue_nizhny_kaban_kazan` |
| Федеральный справочник площадок | если есть у ФВЛС — импорт read-only в stub catalog; если нет — Champ ведёт минимальный `venues` table в своей БД как **операционный** справочник, а федеральный ID линкуется позже |

**Почему так:** Discipline уже частично канонизирован в Event App; Venue сейчас строка — нормализуем без ожидания идеального реестра Федерации.

### 4) Media Center / спортпрофиль / финансы

**Ответ:** три отдельных outbound-адаптера; до выдачи endpoint’ов — **outbox + stub success**.

| Контур | system key | MVP поведение | Когда real HTTP |
|--------|------------|---------------|-----------------|
| Media Center | `fvls_media` | после signed media-rights binding: событие `media.rights_package` в outbox | URL вида `https://media.fvls.ru/api/v1/...` + credentials от Media owner |
| Спортпрофиль | `fvls_athlete_profile` | только `Result.status=published` + approved ProtocolRevision → `profile.results_push` | отдельный API профиля; Athlete ID = `MW-XXXXXXXX` как ключ стыковки |
| Финансы | `fvls_finance` | только **confirmed** expenses (явный статус в Champ/Contract) → `finance.expense_confirmed` | 1C/финконтур ФВЛС; Champ не считает бухгалтерию |

Общие правила outbound:

- Idempotency-Key на каждое сообщение.
- Retry + dead-letter; UI показывает «отправлено / ошибка / не настроено».
- PII минимизировать: в спортпрофиль — Athlete ID + результат; ФИО только при наличии publish-consent или по организаторскому каналу.
- Feature flags: `ENABLE_FVLS_MEDIA`, `ENABLE_FVLS_PROFILE`, `ENABLE_FVLS_FINANCE` (все default 0).

**Почему так:** не смешиваем три SoT; не блокируем спортивный цикл отсутствием фин/медиа API.

### 5) Каталог `legal_basis_code` (минимум 10)

**Ответ:** утвердить рабочий каталог ниже как **v0.1**; юрист ФВЛС может переименовать labels, но **коды стабильны** (breaking change = новая версия каталога).

| Code | Блокирует спортдопуск? | Смысл |
|------|------------------------|-------|
| `REG_ENTRY_CLOSED` | да | регистрация/заявка закрыта регламентом события |
| `REG_AGE_CATEGORY` | да | не подходит возраст/категория по регламенту |
| `MED_REQUIRED_MISSING` | да | нет действующего меддопуска, когда EventRules/регламент требует |
| `MED_EXPIRED` | да | медсправка просрочена на дату старта |
| `GUARD_CONSENT_MISSING` | да | несовершеннолетний без согласия законного представителя на участие |
| `GUARD_CONSENT_REVOKED` | да | согласие представителя отозвано |
| `ORG_REFUSED_WITH_BASIS` | да | отказ организатора с письменным основанием |
| `SANCTION_DQ` | да | дисквалификация / санкция по протоколу |
| `EVENT_CANCELLED` | да | мероприятие отменено |
| `DOC_SPORT_CONSENT_MISSING` | да | нет обязательного спортивного согласия/регламентного допуска (не media) |
| `MEDIA_AD_CONSENT_MISSING` | **нет** | нет рекламного согласия — только ограничение медиа/рекламы |
| `MEDIA_PROGRAM_OPT_OUT` | **нет** | нет подписки на медиапрограмму |
| `MEDIA_COMMERCIAL_IMAGE_OPT_OUT` | **нет** | нет необязательного commercial image license |
| `PUBLISH_NAME_OPT_OUT` | **нет** | нет `publish_name_and_results` — маскируем ФИО, допуск сохраняем |

Утверждение: **владелец продукта + юрист ФВЛС** подписывают v0.1 в `docs/LEGAL/legal_basis_codes_v0.1.md` (создать при старте фазы B). До подписи юриста коды уже можно использовать в тестах EligibilityGate.

## 11. Что делаем сейчас / что откладываем

**Сделано:** ADR-0018 + план; §10a; фазы **A–E в API** + авто dry-run F (`test_fvls_contract_phases_b_f.py`).  
**Не сейчас:** реальный HTTP Contract/Media/Finance, UI «юридический кабинет», prod deploy, обязательный Telegram.  
**Далее:** подключить credentials owner → включить flags; ручной pilot 4 ролей на staging.

## 12. Отчёт агента

| | |
|--|--|
| Сделано | Канон + §10a approved + фаза A (schema/API/tests 3 passed) |
| Pending | Фаза B EligibilityGate/guardian; HTTP Contract; dry-run 4 ролей |
| Риски | Contract URL placeholder; федеральный venue registry ещё optional |
