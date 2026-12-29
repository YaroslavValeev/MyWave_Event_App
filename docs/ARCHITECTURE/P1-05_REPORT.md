# P1-05 — Цифровой бриф организатора и черновик положения

**Источник:** Design Pack v2 + 6 улучшений Dot (addendum); ADR-001 / изоляция тестовых контуров  
**Дата:** 2026-12-28  
**Статус:** **DRAFT PR** (не merge / не deploy)  
**Ветка:** `feature/p1-05-organizer-brief`  
**База:** PR `#33` `feature/p1-04a-integration-acceptance` @ `d8ae4b4369b2d8a4b30fc97e057767de3f605084`  
**Зависимость:** явно зависит от `#33`; не мержить раньше `#33`

## 1. Точная база

| Ref | SHA |
|-----|-----|
| PR `#33` head (точка ветвления) | `d8ae4b4369b2d8a4b30fc97e057767de3f605084` |
| Коммит API-контура | `5374d95` |
| Коммиты web UI | `6a9c37e`, `7580fc9` + follow-up (empty brief / Step 6 order) |

`services/api/app/main.py` и файлы PR `#33` **не изменялись**.

---

## 2. Что сделано

### 2.1. Изолированный server test contour

- Пакет `services/api/app/p1_05_organizer_brief/` + `create_p1_05_test_app()` (uvicorn `:8105`).
- Отдельные таблицы `p1_05_*`, in-memory SQLite, append-only ревизии.
- Auth: Bearer session + synthetic M02-TEST principal / tenant / org (две организации).
- Optimistic locking: `expected_version` + `If-Match` / ETag.
- One-way адаптер к P1-04 Knowledge/outbox; полный multi-discipline exchange = **UNKNOWN**.
- JSON Schema: `packages/shared-schema/p1-05-organizer-brief/` + draft v3 `sport_program`.

### 2.2. Web UI (маршрутный gate)

- Маршрут `apps/web/src/app/p1-05-organizer-brief/` включается только при `NEXT_PUBLIC_P1_05_API_BASE_URL`, иначе `notFound()`.
- Шестишаговый мастер, без `AppHeader` (нижняя навигация не перекрывает action bar).
- Режим `?empty=1` — пустой бриф (`POST /p1-05/briefs`); иначе seed fixture катерных дисциплин.

### 2.3. Шесть улучшений Dot

| # | Улучшение | Реализация | Доказательство |
|---|-----------|------------|----------------|
| 1 | Компактный header 360×800 | `compactHeader`: «Создать соревнование» + badge «Тестовый контур» + «N из 6 · short» | `step1-fixture-360x800.png` |
| 2 | Чекбоксы + «Добавить свой вариант» + rules catalog | `CatalogCheckboxes`; `rules_id` из каталога | `step2-checkboxes-360x800.png` |
| 3 | Совместимость дисциплина / буксировка / установка | Server + client validation; fixture boat + `m02-test-inst-boat-0001` | `test_p1_05_compatibility.py`; title «…по катерным дисциплинам» |
| 4 | Честная готовность (без double negation) | «Поля заполнены», «Требования проверены», venue/safety, «Ожидает согласования»; P1-04 UNKNOWN отдельно | `step6-document-*.png` |
| 5 | Зритель = медиапродукт | date / venue / вход / «Что смотреть»; reserved scoreboard/media/partner; без fake live/reg | `step6-spectator-*.png`, `step6-spectator-highlights-*.png` |
| 6 | Compact bottom bar + вкладки «Документ · Спортсмен · Зритель» + jump-to-edit | sticky actionbar; tabs; кнопки «изменить» в официальном предпросмотре | `bottom-bar-saved-*.png`, `jump-edit-*.png` |

---

## 3. Автотесты

Локально: Python 3.12, Node 20.

| Набор | Результат |
|-------|-----------|
| `tests/test_p1_05_*.py` | **25 passed** |
| Полный `python3 -m pytest -q` (services/api) | **797 passed**, 1 warning (Starlette TestClient deprecation) |
| `node --test tests/p1-05-dates.test.mjs` | **4 passed** |
| `node --test tests/p1-05-validation.test.mjs` | **3 passed** |
| `npm run build` (без `NEXT_PUBLIC_P1_05_API_BASE_URL`) | OK (маршрут в бандле; runtime `notFound` без env) |
| `NEXT_PUBLIC_P1_05_API_BASE_URL=… npm run build` | OK |
| `npx tsc --noEmit` | OK (в web worktree до merge) |

Покрытые зоны API: lifecycle / optimistic lock, authz двух org, compatibility Dot#3, views/readiness Dot#4–5, P1-04 adapter UNKNOWN, contract-extension draft v3, isolation (не трогает main).

---

## 4. Браузерные скриншоты (видимая область)

Сняты Playwright Chromium, **реальные клики** (Войти → Далее ×5 → вкладки → Сохранить / изменить / empty validation).  
Артефакты: `docs/ARCHITECTURE/assets/p1-05/` (копии в `/opt/cursor/artifacts/p1-05-*.png`).

| Viewport | Сценарии |
|----------|----------|
| **360×800** | login, empty brief (+ validation), fixture step1, step2 checkboxes, step6 document/athlete/spectator (+ highlights), bottom bar, jump-edit |
| **390×844** | empty, fixture step1, step6 document/athlete/spectator, bottom bar, jump-edit |
| **1280×800** | empty (+ validation), fixture step1, step6 document/athlete/spectator (+ highlights), bottom bar, jump-edit |

Ключевой пустой бриф: `empty-brief-step1-360x800.png` (placeholder «Название», без seed title).

---

## 5. `NOT RUN`

Этот PR **не** проверял и **не** доказывает:

| Что | Статус | Что использовано вместо |
|-----|--------|-------------------------|
| Production / staging deploy | **`NOT RUN`** | локальный uvicorn `:8105` + Next `:3005` |
| Монтирование контура в `services/api/app/main.py` | **`NOT RUN`** | изолированный `create_p1_05_test_app()` |
| Реальный транспорт P1-04 / Knowledge / Calendar | **`NOT RUN`** | one-way in-process adapter; multi UNKNOWN |
| Postgres | **`NOT RUN`** | in-memory SQLite |
| Реальный owner approval / P1-03a gate execute | **`NOT RUN`** | `approval-request` в тестовом контуре; без live gate |
| Целевой бриф → P1-03a approval target binding | **`NOT RUN`** | вне scope draft; зафиксировать после `#33` merge |
| Официальная публикация положения / экспорт PDF | **`NOT RUN`** | только черновые allowlist-views |
| Перенос между устройствами / shared session store | **`NOT RUN`** | process-local `SessionStore` |
| Реальные персональные данные / org МФВЛС | **`NOT RUN`** | синтетика M02-TEST |
| Mobile native / PWA offline | **`NOT RUN`** | Stage 1 web only |
| Правки файлов PR `#33` / `#26` / production DB | **`NOT RUN`** | diff пустой по design |

---

## 6. Подтверждение отсутствия побочных эффектов

| Утверждение | Статус |
|-------------|--------|
| `services/api/app/main.py` | diff с `d8ae4b43…` пустой |
| Файлы контуров P1-04 / P1-04a / P1-03a | не менялись (только read-адаптер внутри `p1_05_*`) |
| `releases/` | не трогали |
| Секреты в git | нет |
| Merge / deploy | не выполнялись |

---

## 7. Pending и риски

- **Pending:** ревью Dot; merge только после `#33`.
- **Риск:** fingerprint readiness устаревает при несохранённых правках перед ack/approval — UI требует save; гонки двух вкладок покрыты 409, но UX можно усилить.
- **Риск:** клиентская совместимость дублирует серверную логику частично; источник истины — API.
- **Риск:** GitHub Actions `web` job не запускает `node --test`; даты/compat проверяются локально и в отчёте.

## 8. Как воспроизвести локально

```bash
# API
cd services/api && PYTHONPATH=. python3 -m app.p1_05_organizer_brief.app
# Web
cd apps/web && NEXT_PUBLIC_P1_05_API_BASE_URL=http://127.0.0.1:8105 npm run dev -- --port 3005
# Открыть http://127.0.0.1:3005/p1-05-organizer-brief
# Пустой бриф: ?empty=1
```
