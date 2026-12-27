# Интеграционный стенд CHECKLIST-01 + CHAMP-01

Ветка: `cursor/champ-integration-regression`  
Статус PR: **draft, supersedes #23, do not merge**.  
Не использовать staging/production. Миграции только на копии БД. Прежний `C:\tmp\champ01_stand` не трогать и не удалять.

## Автотест

Из `services/api`:

```powershell
C:\tmp\mw_event_api_venv\Scripts\python.exe -m pytest -q tests/test_integration_checklist_champ_route.py tests/test_integration_scripts_safety.py
```

Сценарий `test_site_126_reimport_heats_offline_aggregate_protocol_matches_scoreboard`:

1. Импорт с сайта (`source=site_checklist`, ключ Site #126) → consume → один Event ID.
2. Организатор ставит галочки, повторный импорт тем же ключом не создаёт второе событие и не стирает галочки.
3. Два заезда, два назначенных судьи, две попытки, DNS/DNF, 403 судье без назначения.
4. Повтор той же оценки с тем же Idempotency-Key оставляет один лист; тот же ключ с другими оценками → 409.
5. Смена судьи не показывает чужие листы.
6. Агрегация H1 и H2 раздельно; учебный протокол совпадает с табло по результатам, DNS/DNF видны на табло.

Негативные проверки `test_integration_scripts_safety.py`:

- внешние API-хосты отклоняются;
- HTTP-редиректы не следуются;
- несинтетическая / production-like БД отклоняется;
- `migrate_copy.py` не перезаписывает `--dst` без `--overwrite` и не наследует секреты из shell/.env.

## Копия БД и HTTP-маршрут

Скрипты лежат в репозитории, без абсолютных путей и секретов:

- `scripts/integration/migrate_copy.py`
- `scripts/integration/route_http.py`

### `migrate_copy.py`

- Не перезаписывает существующий `--dst`, пока оператор явно не передаст `--overwrite`.
- Источник и назначение — только синтетический/тестовый стенд: каталог `.tmp/`, либо путь/имя с `integration` / `stand` / `copy` / `synthetic` / `champ01` / `champ02`, либо файл-маркер `INTEGRATION_SYNTHETIC` рядом с БД. Одного системного `/tmp` недостаточно.
- Отказывает для `data/mywave_event.db` и путей под `repo/data`, `staging`, `production`.
- Перед `init_db` сбрасывает чувствительные env и ставит **новый случайный** `SECRET_KEY` (не из `.env`).
- `DATA_DIR` по умолчанию — `<dst-dir>/data` (не `repo/data`). После копирования пишет маркер `INTEGRATION_SYNTHETIC`.

### `route_http.py`

- `--api` только loopback, частные LAN-адреса или хост из `--allow-host`.
- HTTP-редиректы **не следуются** (редирект → отказ).
- `--db` должен быть синтетическим (те же правила пути/маркера, что у migrate).
- `dev-login` допустим только с loopback при `APP_ENV=development` на самом API.

Пример (пути задаёт оператор, production не указывать):

```powershell
$CopyDir = Join-Path $PWD ".tmp\integration_stand"
New-Item -ItemType Directory -Force -Path $CopyDir | Out-Null
C:\tmp\mw_event_api_venv\Scripts\python.exe scripts/integration/migrate_copy.py --src <local-stand-copy.db> --dst (Join-Path $CopyDir "stand.copy.db")
```

Поднять API на этой копии с **отдельным** `DATA_DIR` и ephemeral `SECRET_KEY` (не из checkout `.env`), затем:

```powershell
C:\tmp\mw_event_api_venv\Scripts\python.exe scripts/integration/route_http.py --api http://127.0.0.1:8012 --db .tmp\integration_stand\stand.copy.db
```

Для изолированного HTTPS-стенда передайте `--api https://127.0.0.1:<api-port>` и `--ca` на CA нового каталога стенда. OTP, токены и `.env` в отчёт не писать.

Старые файлы `C:\tmp\integration_stand\migrate_copy.py` и `route_http.py` — временные артефакты review2_3 с абсолютными путями. Рабочий канон — скрипты в `scripts/integration/`.

## Что не проверяет этот стенд

- Xiaomi 14: полевой пилот делает Owner отдельно, не этим draft PR.
- Production/staging deploy не выполняется.
- Этот draft PR не мержить.
