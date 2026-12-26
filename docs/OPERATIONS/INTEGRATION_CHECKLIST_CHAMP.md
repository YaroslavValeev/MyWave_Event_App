# Интеграционный стенд CHECKLIST-01 + CHAMP-01

Ветка: `cursor/integration-checklist-champ`  
Статус PR: **draft, integration, do not merge**.  
Не использовать staging/production. Миграции только на копии БД.

## Автотест

Из `services/api`:

```powershell
C:\tmp\mw_event_api_venv\Scripts\python.exe -m pytest -q tests/test_integration_checklist_champ_route.py
```

Сценарий `test_site_126_reimport_heats_offline_aggregate_protocol_matches_scoreboard`:

1. Импорт с сайта (`source=site_checklist`, ключ Site #126) → consume → один Event ID.
2. Организатор ставит галочки, повторный импорт тем же ключом не создаёт второе событие и не стирает галочки.
3. Два заезда, два назначенных судьи, две попытки, DNS/DNF, 403 судье без назначения.
4. Повтор той же оценки с тем же Idempotency-Key оставляет один лист; тот же ключ с другими оценками → 409.
5. Смена судьи не показывает чужие листы.
6. Агрегация H1 и H2 раздельно; учебный протокол совпадает с табло по результатам, DNS/DNF видны на табло.

## Копия БД и HTTP-маршрут

Скрипты лежат в репозитории, без абсолютных путей и секретов:

- `scripts/integration/migrate_copy.py`
- `scripts/integration/route_http.py`

Пример (пути задаёт оператор, production не указывать):

```powershell
$CopyDir = Join-Path $PWD ".tmp\integration_stand"
New-Item -ItemType Directory -Force -Path $CopyDir | Out-Null
C:\tmp\mw_event_api_venv\Scripts\python.exe scripts/integration/migrate_copy.py --src C:\tmp\champ01_stand\champ01.db --dst (Join-Path $CopyDir "champ01.copy.db")
```

Поднять API на копии, затем:

```powershell
C:\tmp\mw_event_api_venv\Scripts\python.exe scripts/integration/route_http.py --api http://127.0.0.1:8012 --db .tmp\integration_stand\champ01.copy.db
```

Для изолированного HTTPS-стенда CHAMP-02 передайте `--api https://127.0.0.1:8022` и `--ca` на CA из нового каталога `C:\tmp\champ02_iso_*`. `dev-login` допустим только с loopback при `APP_ENV=development`. OTP, токены и `.env` в отчёт не писать. Прежний `C:\tmp\champ01_stand` не удалять.

Прогон 2026-12-26 на копии `.tmp/integration_stand/champ01.copy.db` и API `http://127.0.0.1:8012`: migrate_copy `missing_tables=[]`, unique index `uq_judge_score_sheet_heat`; `route_http.py` → `ROUTE_PASS`, Event ID 2, H1 panel 75.0, H2 panel 58.0.

Старые файлы `C:\tmp\integration_stand\migrate_copy.py` и `route_http.py` — временные артефакты review2_3 с абсолютными путями. Рабочий канон — скрипты в `scripts/integration/`.

## Что не проверяет этот стенд

- Xiaomi 14: **NOT RUN**, пока устройство не подключено.
- Production/staging deploy не выполняется.
- Draft PR #23 не мержить.
