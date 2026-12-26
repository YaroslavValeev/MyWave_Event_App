# CURRENT_STATE

Дата: 2026-12-26
Версия продукта: **0.5.23** локально на временной интеграции CHECKLIST-01 + CHAMP-01 (heat-scoped агрегация, lock смены заезда, 409 на повтор ключа с другими оценками). Staging web по-прежнему `b393adb` / API **0.5.20**, пока нет отдельной приёмки и свободного диска VPS. PR #21, #22 и draft #23 не мержить.
Путь до DoD v1 (аудит): ~**80%** — остаток почти целиком **пилот на площадке**, не «дыры» ядра Stage 1.
План дожима: [NEXT_HARDENING_PLAN.md](../OPERATIONS/NEXT_HARDENING_PLAN.md).
Программа Champ modernization: [CHAMP_MODERNIZATION_PROGRAM.md](./CHAMP_MODERNIZATION_PROGRAM.md).

Сверка с прикреплёнными DOCX: [GAP_VS_ATTACHED_DOCS.md](./GAP_VS_ATTACHED_DOCS.md) — **не всё из экосистемы/Hub относится к этому репо**.

## Работает

- Remote + CI + release + staging runbook.
- Auth / roles / consent / notifications / applications / roster / training slots.
- Documents, checklist, heats / start list / runs.
- Results draft → verified → published → void.
- Rules catalog + EventRulesProfile (FVLS/IWWF).
- ProtocolCapture (фото/PDF).
- Structured scoring, official protocol export (JSON + HTML), Athlete ID, archive lock.
- **UX 0.5.6:** публичная витрина событий (J4); ролевые вкладки; русские статусы; вход без dev-console; регистрация участником по умолчанию; нижняя навигация на телефоне.
- **UX 0.5.7:** светлая тема, бирюзовые обводки и тени кнопок. Просроченный токен не тупик: гостевой просмотр + «Войти снова» с возвратом. Ролевые пути закрыты CTA. GET heats публичный на витрине (start list по-прежнему с входом).
- **Отчётность 0.5.8–0.5.13:** Dual-track; AI assemble (local / OpenAI-compatible / Ollama); Excel; role handoffs. VPS РФ: `api.openai.com` → 403 territory; staging использует Ollama.
- **Staging ops 0.5.14:** `DATA_DIR=/data`, `/health.version`, `scripts/staging_up.sh`, compose ollama override, nginx example, SMTP/tunnel runbooks.
- **Roster 0.5.15:** `name_latin` + оба написания на карточке; скрипт слияния RU/EN-дублей.
- **Publications 0.5.16:** лента post/news, серверный RBAC, media JPG/PNG/WebP, Idempotency-Key, UI вкладка «Лента», локальные offline-черновики (не полный offline MVP).
- **Guidance / Scoreboard / Protocol revisions 0.5.17:** ролевые подсказки; табло + SSE; immutable protocol revisions; workflow Mermaid A–I.
- **Protocol PDF/DOCX 0.5.18:** native export (reportlab/python-docx) для live и утверждённых ревизий.
- **JudgeScore offline/idempotency 0.5.19:** version lock, Idempotency-Key, local score queue, DNS/DNF на табло.
- **Field Ops UX v3 (PR1, merged):** фазы навигации + `PreparationActionList` + `fieldControl`; spec в `docs/PRODUCT/field-ops-v3/`.
- **E2E 0.5.18+:** Playwright API SC01–SC09 **PASS**; SC10 Xiaomi — manual/NOT RUN; UI smoke — при поднятом web.
- **FVLS Contract System:** ADR-0018; §10a утверждено. Фазы **A–E в API** + pytest dry-run F: ExternalRef, contract-pack stub, EligibilityGate, guardian, delegation, media permits, outbox stubs, cancel-cascade. HTTP Contract/Media/Finance — flags off (stub). Медиа-consent ≠ отказ в спортивном допуске.
- **Legal catalog:** `guardian_sport_participation` **не** в публичном `GET /legal/documents` (PR #13); grant через `/me/consents`, текст по прямому URL.
- **0.5.20 UI:** профиль группирует согласия + guardian helper; register links на publish/analytics; staff-панель допуска/guardian на вкладке «Участники»; табло — RU DNS/DNF, danger tone, сортировка, фильтр, счётчик.
- **Публичный UI (PR #19, стенд `b393adb`):** водный hero, WaveMark в шапке, афиша `/events`, карточки входа/регистрации. Гость по-прежнему видит только опубликованные события.
- **CHAMP-01 (локально 0.5.23):** `/events/{id}/judge`, очередь по user/event/heat/athlete/attempt, назначение судьи на heat, уникальность листа с Heat ID, агрегация только внутри heat, ФИО только назначенному судье. Полевой пилот и Xiaomi 14 — ещё не PASS. Draft PR #22 не мержить.
- **CHAMP-02 Isolation Gate (локально, не production):** стенд поднимается из чистого checkout на новом временном каталоге, без реальных `.env`, с эфемерным SECRET_KEY, без SMTP/LLM/Telegram. `dev-login` только loopback. Повтор после потерянного HTTP-ответа не создаёт дубль листа. Xiaomi 14 по-прежнему NOT RUN до решения владельца.

- **CHECKLIST-01 P0 (feature branch, не production):** каталог организатора, импорт с сайта, экземпляр 73 пунктов, предпросмотры official/sport/spectator. Внутренний чек-лист и official/sport preview требуют организатора; spectator показывает ФИО только с согласием публикации; ключ импорта привязан к одному событию.

## Частично / нет

- ~~Live board polish / DNS-DNF UX~~ — базовый polish 0.5.20 (RU labels / danger / filter); дальнейший mobile start-list compact — optional
- ~~Offline scoring queue~~ — локальная очередь JudgeScore + 409 version (0.5.19); изоляция по судье (0.5.21); назначение на heat и уникальность с Heat ID (0.5.22); heat-scoped агрегация и 409 на конфликт ключа (0.5.23); полный IndexedDB Stage 3 — нет
- Field moments / STT — flags off; ParserNews только published report
- Media / Photographer Mode Stage 5 (EXIF ↔ heat) — ещё нет; лента публикаций — первый слой
- Broadcast Stage 8 — нет
- Offline sync Stage 3 (IndexedDB queue auto-flush) — нет; только localStorage drafts ленты
- Score-now / Excel import adapters (seed Excel есть; live-import — нет)
- ~~PDF protocol export~~ — PDF/DOCX есть (0.5.18); юридическая «официальность» только через revision
- **SMTP на staging** — код 587→465 есть; исходящие порты VPS и доставка писем — **owner**
- **Публичный HTTPS URL** — `https://event.mywavewake.ru` открыт, web `b393adb` выложен 2026-12-24
- Диск VPS — после prune/rebuild **92%** (`/` 46G/50G); дальнейшая очистка — **owner**
- Telegram/MAX — не Stage 1 этого репо
- Native iOS/Android APK — **нет** (PWA / ADR-0014)
- Полевой dry-run судья+организатор на площадке — **не выполнен** (главный блокер DoD v1)
- Проверка на Xiaomi 14 — **не выполнена** (чек-лист готов)
- FVLS Contract **реальный HTTP** к Contracts/Media/Finance — stub/outbox only (нужны URL/ключи owner)
- Полевой интеграционный dry-run с живыми людьми — **автотест есть**, ручной pilot — нет

## Следующий P0

| # | Что | Кто | Зачем |
|---|-----|-----|-------|
| 1 | Pilot dry-run одного события (судья + организатор) | owner + 1–2 роли | закрыть DoD v1; см. [OWNER_ONLY_CHECKLIST.md](../OPERATIONS/OWNER_ONLY_CHECKLIST.md) |
| 2 | SMTP-доставка OTP + диск VPS 92% | owner | письма на почту; место на диске до следующей пересборки |
| 3 | ~~Deep-link / UI Отчёт / Ollama AI~~ | **done 0.5.9–0.5.14** | — |
| 4 | ~~PDF protocol export~~ | **done 0.5.18** | JSON/HTML live + PDF/DOCX |
| 5 | Media / photographer mode | код Stage 5 | после стабильного дня старта |
| 6 | JDK/SDK → debug APK + Xiaomi X14-* | owner tooling + device | APK сейчас BLOCKED |

Виртуальный прогон: [KAZAN_VIRTUAL_DRY_RUN.md](../PRODUCT/KAZAN_VIRTUAL_DRY_RUN.md). Модель отчёта: [EVENT_REPORTING_MODEL.md](../PRODUCT/EVENT_REPORTING_MODEL.md).

## Проверки

- pytest 0.5.7: public events + invalid bearer as guest + guest heats
- pytest 0.5.9: `test_event_report.py` — AI assemble / excel / role-actions / flags / authz
- pytest 0.5.18: `test_protocol_documents.py` — PDF/DOCX live + revision (2 passed)
- pytest 0.5.19: `test_judge_score_idempotency.py` + scoring/guidance (8 passed)
- Playwright 0.5.18: API SC01–SC09 passed; SC10 skipped (device manual)
- Android: `apps/mobile` Capacitor scaffold; doctor — Java/ANDROID_HOME **MISSING** → APK **BLOCKED**
- Xiaomi 14: чек-лист X14-01…20 готов; device **NOT RUN**
- UI: светлый фон; бирюза на кнопках; истекшая сессия → «Войти снова»
- UI public redesign: локальная проверка desktop/mobile; стенд 2026-12-24 — `/`, `/events`, `/login`, `/register` с новой вёрсткой. Гостевая афиша стенда пустая (`items: []`).
- pytest 2026-12-24: `test_public_events` + `test_mail_service` + `test_health` + `test_auth` — 24 passed.
- Virtual dry-run 2026-12-24: `scripts/dry_run_judge_organizer.py` на изолированной БД — PASS (не замена полевого пилота).
- CHAMP-01 2026-12-26: локальный контур 0.5.23 — heat-scoped агрегация, lock смены заезда, автозагрузка назначений, 409 на гонку и повтор ключа с другими оценками. Xiaomi 14 и ручной пилот владельца — **NOT RUN**. Draft PR #22. См. [CHAMP-01_REPORT.md](./CHAMP-01_REPORT.md).
- Integration #21+#22 2026-12-26: ветка `cursor/integration-checklist-champ` из #21 `8654bbc` и #22 `7a11661`. pytest **128 passed**; HTTP-маршрут на копии БД: Site #126 → Event ID 2 → повтор импорта без потери галочек → 2 заезда / 2 судьи / 2 попытки / DNS/DNF / 403 → offline sync один лист → 409 → смена судьи → агрегация H1=75 / H2=58 → протокол = табло. Xiaomi 14 — **NOT RUN**. PR #21/#22/#23 не мержить.

## Факт репозитория на 2026-11-04

- Не заявлять: mobile APK/IPA, prod deploy, полный offline MVP, Xiaomi PASS — этого нет.
- Publications 0.5.16 + guidance/scoreboard/revisions 0.5.17 + PDF/DOCX/E2E 0.5.18 в коде.
- `data/downloads/` — служебные; в git не коммитить без необходимости.
