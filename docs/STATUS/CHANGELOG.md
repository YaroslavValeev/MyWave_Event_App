# Changelog

## Unreleased

- CHAMP-03 (DRAFT): спортивные круги `SportRound` + nullable `Heat.sport_round_id` без авто-квалификации; DRAFT bracket packs №808 В/С и IWWF Wakesurf 2026 Appendix B; тесты N=3/6/8/13/29; DRAFT scoring `IWWF_WAKESURF_EIDV_2026` (4×1–10, сумма); RU UI частично (пульт проведения, компактный чек-лист, судья «Сохранить и перейти дальше»). Staging/пилот Xiaomi не трогали.
- CHAMP-02 Isolation Gate: изолированный HTTPS-стенд из чистого checkout, новый временный каталог, эфемерный SECRET_KEY, SMTP/LLM/Telegram выключены, `dev-login` только с loopback, повтор после потерянного ответа не двоит лист. Staging не выкладывался.
- CHAMP-01 / 0.5.23: агрегация панели требует `heat_id` при наличии заездов; смена заезда не переносит черновик; назначения первого заезда грузятся сразу; повтор Idempotency-Key с другими оценками → 409. Staging не выкладывался.
- CHAMP-01 / 0.5.22: назначение судьи Judge→Event→Heat; уникальность листа с Heat ID; ФИО только назначенному судье; обязательный `expected_version`; запрет подмены engine. Миграция только на копии/тестовой БД. Staging не выкладывался.
- CHAMP-01 / 0.5.21: рабочее место судьи `/events/{id}/judge`, очередь по судье, heat+start list+попытка, шкала из rule-pack. Staging не выкладывался.
- CHECKLIST-01 P0: каталог 73 пунктов, идемпотентный импорт с сайта, экземпляр чек-листа события, 3 предпросмотра. Production не выкладывался.
- CHECKLIST-01 review: sport preview закрыт без организатора; spectator не показывает ФИО без согласия публикации; один ключ импорта = одно событие.
- CHECKLIST-01 re-review: внутренний чек-лист и official preview только для organizer/admin; concurrent consume на тестовой БД даёт один Event ID.
- SMTP: при недоступности порта 587 пробуем implicit TLS 465 (Gmail), IPv4 first.
- Script: `scripts/dry_run_judge_organizer.py` — виртуальный organizer+judge (не замена полевого пилота).
- UI: публичные страницы в водном стиле — hero, шапка с WaveMark, афиша событий, карточки входа. Функции и состав данных не менялись.
- Docs: HTTPS стенда `event.mywavewake.ru` отмечен как живой; диск VPS 94% и SMTP timeout зафиксированы как owner-шаги.
- Staging: выложен web `b393adb` (PR #19) на `https://event.mywavewake.ru`.

## 0.5.20 — 2026-12-18

- API `__version__` / `/health.version` = **0.5.20** (синхрон с package.json).
- UI: профиль — группы согласий + helper для `guardian_sport_participation`; ссылки publish/analytics на регистрации; legal → профиль если сессия есть.
- Staff: панель допуска/guardian link на вкладке «Участники» события.
- Табло: RU-лейблы DNS/DNF, danger tone, сортировка scored→DNF→DNS, фильтр и счётчик.
- Docs: `OWNER_ONLY_CHECKLIST.md` (SMTP/HTTPS/диск/pilot/Xiaomi/APK/FVLS keys).
- Legal catalog fix (#13) уже в main: guardian purpose не в публичном каталоге.

## 0.5.19 — 2026-11-04

- SCORE-13C: `JudgeScore.version` + `Idempotency-Key` / `expected_version` → 409 без silent overwrite.
- Offline queue оценок судьи в localStorage (`scoreDrafts`) + кнопка «Отправить очередь».
- Табло: флаги DNS/DNF из start list (`run_flag`).
- Docs/program: статусы QA SC01–09 и backlog синхронизированы.

## 0.5.18 — 2026-11-04

- Native protocol PDF (reportlab) + DOCX (python-docx): live + revision downloads (JSON/HTML live остаются).
- Capacitor mobile shell scaffold `apps/mobile` + ANDROID_BUILD doctor (APK **BLOCKED**: нет JDK/SDK).
- Playwright E2E `e2e/`: API SC01–SC09 **PASS**; SC10 Xiaomi manual/NOT RUN.
- Xiaomi 14 checklist: X14-13…20 (guidance/scoreboard/PDF/DOCX); device NOT RUN.
- UI: кнопки PDF/DOCX для live и утверждённых ревизий.

## 0.5.17 — 2026-11-04

- Role guidance: `GET /events/{id}/guidance` + UI «Что делать дальше?» (ADR-0015); journey_phase поверх EventStatus.
- Live scoreboard: `GET .../scoreboard` + SSE `.../scoreboard/stream` + вкладка «Табло» (ADR-0016); SoT = Result.
- Protocol revisions: immutable snapshots `POST/GET .../official-protocol/revisions` (ADR-0017).
- Workflow diagrams: `docs/PRODUCT/WORKFLOW_DIAGRAMS.md` (схемы A–I, матрица Role×Action×State).
- Agents 11–14 интегрированы в программу модернизации без второго scoring engine.

## 0.5.16 — 2026-11-03

- Домен **Publications** (лента поста/новости): API + RBAC capabilities, media upload с magic-bytes, Idempotency-Key (ADR-0013).
- UI: вкладка «Лента», камера/галерея, предпросмотр, локальные offline-черновики, модерация staff.
- Policy: `packages/shared-policy/content_publish.yaml`; схема в `shared-schema`.
- Android: ADR-0014 — PWA сейчас, Capacitor/APK позже; чек-лист Xiaomi 14.
- Программа оркестрации: `docs/STATUS/CHAMP_MODERNIZATION_PROGRAM.md`.

## 0.5.15 — 2026-11-03

- Participant: поле `name_latin` (RU + латиница в одной карточке состава).
- Seed Казани: импорт колонки «на латинице»; кириллица остаётся `full_name`.
- `scripts/fix_ru_en_participant_dupes.py` — диагностика/слияние RU/EN-дублей.

## 0.5.14 — 2026-11-01

- Staging harden: `DATA_DIR` (mail_outbox на volume `/data`), `/health.version`, FastAPI version = package.
- `docker-compose.staging.ollama.yml` + `scripts/staging_up.sh`.
- Runbooks: STAGING.md, NEXT_HARDENING_PLAN.md, nginx example, disk/tunnel/SMTP notes.

## 0.5.13 — 2026-11-01

- EventReport AI для Ollama/CPU: slim facts, `max_tokens≈700`, timeout default **300с** (после повторных `timed out` на 180с).

## 0.5.12 — 2026-11-01

- EventReport AI: таймаут по умолчанию 180с, `max_tokens`, урезанный facts JSON — чтобы Ollama/`llama3.2` на CPU не падала в `local` из‑за 45с timeout.
- Env `OPENAI_TIMEOUT_SECONDS` (+ staging compose).

## 0.5.11 — 2026-10-31

- `OPENAI_BASE_URL` — OpenAI-compatible endpoint для EventReport AI (прокси / OpenRouter), если прямой `api.openai.com` даёт 403 territory с VPS.
- Staging compose пробрасывает `OPENAI_BASE_URL`.

## 0.5.10 — 2026-10-27

- Deep-link в уведомлениях: поле `href` (заявка → `/events/{id}#apps`, роль staff → `/admin/approvals`, отчёт → `#report`).
- UI `/notifications`: кнопка «Открыть».
- `scripts/dev.ps1`: автопорт API 8000→8010 если 8000 занят Docker; пишет `apps/web/.env.local`.
- `scripts/dry_run_kazan.ps1` + npm `dry-run:kazan` — E2E heat/DNS/result/AI report/Excel/publish.
- Staging compose пробрасывает `OPENAI_API_KEY` / `ENABLE_EVENT_REPORT_LLM`.

## 0.5.9 — 2026-10-27

- AI EventReport **включён** по умолчанию: local heuristic + optional OpenAI (`OPENAI_API_KEY`).
- Excel-выгрузка отчёта: `GET .../event-report/excel` (листы Summary/Podium/Results/DNS_DNF/Officials/RoleActions/Narrative) — не SoT.
- Матрица физ. действий между ролями: `role_physical_actions` + `GET .../role-actions` + `ROLE_PHYSICAL_ACTIONS.md`.
- UI: вкладка **Отчёт** на карточке события (assemble / edit / publish / Excel / handoffs).
- Ops: `EVENT_REPORT_COMMANDS.md`, `scripts/smoke_event_report.ps1`.
- `ENABLE_EVENT_REPORT_LLM=1` default; template остаётся через `use_llm=false`.

## 0.5.8 — 2026-10-27

- Канон отчётности: Dual-track Live ops + sparse moments + human-approved EventReport (ADR-0012).
- Виртуальный прогон Казани: `docs/PRODUCT/KAZAN_VIRTUAL_DRY_RUN.md` (сценарии P/N + пробелы seed).
- API: `GET/POST .../event-report`, assemble template из published results + DNS/DNF start list + officials; publish; flags `ENABLE_EVENT_REPORT_LLM` / `ENABLE_EVENT_REPORT_STT`.
- ROADMAP этап 6.5; ParserNews питается от published EventReport.

## docs — 2026-10-27

- Синхронизация статуса с фактом кода **0.5.7**: `CURRENT_STATE`, `ROADMAP`, `TECH_DEBT`, `GAP_VS_ATTACHED_DOCS`.
- DoD v1 ~80%; главный следующий шаг — pilot dry-run; закрыты устаревшие P0 (Athlete ID, bulk start list, git remote).

## 0.5.7 — 2026-08-27

- Светлая тема: белый/мятный фон, тёмный текст, бирюзовые обводки и тени кнопок.
- Просроченный/битый Bearer на публичных GET не даёт 401: гость видит витрину. Карточка события показывает «Сессия истекла» + «Войти снова» с `?next=`.
- Закрыты тупики ролей: создание события, доступы, профиль, уведомления — вход или понятный отказ, не голый error.
- GET `/heats` доступен гостю на публичных событиях (стартовый список — только с сессией).
- PWA theme_color / иконка под светлую палитру.
- Версия API `__version__` / OpenAPI = 0.5.7. Staging compose передаёт `NEXT_PUBLIC_API_BASE_URL` в Docker build.

## 0.5.6 — 2026-08-27

- Публичная витрина: GET `/api/v1/events`, detail, categories, officials, published results, schedule-hint — без токена (только публичные статусы).
- UI: ролевые вкладки на карточке события; русские статусы (заявка / заезд / результат / протокол).
- Вход: dev-login только `?dev=1` в development. Регистрация — участник по умолчанию, staff по отдельному запросу.
- Навигация: «Доступы» вместо коллизии «Заявки»; `/health` убран из меню; нижняя панель на мобильном.
- Participant не видит «Создать соревнование». После входа — последнее событие.
- Каноническое имя продукта не менялось: MyWave Event App.
- Pytest: **58 passed** (включая публичную витрину).

## 0.5.5 — 2026-08-26

- MyWave Athlete ID (`MW-XXXXXXXX`) на User: выдаётся при register/dev-login/`GET /me`.
- Roster и профиль показывают athlete_id (без PII в самом ID).
- Read-only archive: `completed`/`cancelled` блокируют мутации (409 `event_archived`).
- Escape hatch: `PATCH .../status` (и кнопка «Вернуть в live»).
- UX: DNS/DNF labels на start list; баннер архива.
- Pytest: athlete + archive suite.

## 0.5.4 — 2026-08-26

- Official protocol export: JSON bundle + download + printable HTML.
- Readiness check: FVLS/IWWF + published results or protocol captures.
- UI: кнопки «Скачать JSON» / «Печатная HTML» на вкладке «Протокол».
- Pytest: **52 passed**.

## 0.5.3 — 2026-08-25

- Structured scoring engines: WSWS_DRIVE, IWWF_CABLE_TI, IWWF_BOAT_EIC (+ MANUAL_PLACE meta).
- JudgeScore API: submit sheet, list, aggregate panel → result draft.
- UI: вкладка «Судейство» на карточке события.
- Gap-анализ vs прикреплённые DOCX экосистемы / Production Hub.
- UX create event: даты, авто-slug, чекбоксы дисциплин.

## 0.5.2 — 2026-08-25

- Rules catalog API: governing bodies, P0 disciplines, rules packs, scoring modes.
- EventRulesProfile: FVLS + IWWF sanction, discipline codes, scoring mode (create + upsert).
- ProtocolCapture: upload JPG/PNG/WebP/PDF (organizer+/judge), verify → publish, file download.
- UI: wizard `/events/new` (дисциплины + режим протокола), вкладка «Протокол».
- ADR-0006 governing bodies / scoring profiles (draft).
- Pytest: **46 passed**.

## 0.5.1 — 2026-08-24

- Bulk fill start list из roster/category (`POST .../start-list/fill`).
- Results foundation: draft → verified → published → void + `result_history` audit.
- UI: «Заполнить из roster», вкладка Results.

## 0.5.0 — 2026-08-24

- Document upload/delete организатора (PDF/XLSX/XLS, ≤25 МБ, audit).
- Event checklist внутри Event App (auto-seed + auto-tick по данным).
- Foundation дня старта: Heat, StartListEntry, Run + статусы check-in/DNS/DNF/on-water.
- UI: вкладки Чеклист / Документы (upload) / Heats.
- Pytest: **40 passed**.

## 0.4.0 — 2026-08-24

- Email-ссылки approve/reject больше не меняют статус по GET: нужна POST-форма подтверждения (ADR-0005).
- Очередь ролей в API не отдаёт raw token; UI утверждает по `approval_id`.
- In-app журнал уведомлений: заявка/роль видны в `/notifications` без SMTP.
- Лимит OTP: 5 запросов на номер за 10 минут.
- Production отказывается стартовать с дефолтным/коротким `SECRET_KEY`.
- Удалены неиспользуемые `app/schemas.py` и `app/services/core.py`.
- Версии синхронизированы до `0.4.0` (root/web/api).
- Release discipline + staging runbook (`RELEASE.md`, `STAGING.md`, `docker-compose.staging.yml`, workflow `release.yml`).
- Roadmap: Competition Platform DoD v1 (подготовка → archive без Excel SoT).
- Pytest: **36 passed**. Next.js build: passed (в т.ч. `/notifications`).

## 0.3.0 — 2026-08-24

- Минимальный контур согласий Stage 1: `ConsentRecord`, каталог `docs/LEGAL/*`, публичный API документов.
- Регистрация требует `terms_of_use` и `privacy_policy`; опционально публикация имени и аналитика.
- Профиль: просмотр/выдача/отзыв опциональных согласий; обязательные нельзя отозвать.
- Публичный roster маскирует ФИО self-serve заявок без publish-consent (`Участник №id`); импорт организатора без изменений.
- Audit: `consent.granted` / `consent.revoked`.
- ADR-0004. Pytest: 29 passed.

## 0.2.0 — 2026-08-05

- Домен соревнования: категории, участники, документы.
- Seed ЧР/ПР Казань 2026 из Excel/PDF организатора (без телефонов/медссылок).
- UI карточки события `/events/[id]`.
- `npm run dev` — однокомандный локальный запуск.

## 0.1.0 — 2026-08-04

- Инициализация standalone-репозитория MyWave Event App.
- Архивация Download Center в `releases/download-center-2026-08-02/`.
- Stage 1 API: health/ready, JWT dev-login, roles, events, audit.
- Stage 1 Web/PWA shell.
- Канонические документы и серверные команды.
