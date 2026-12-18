# OWNER_COMMANDS — точные команды владельца

Корень репозитория (PowerShell):

```powershell
cd "F:\Проекты MyWave\NEW2026\App Champ\MyWave_Event_App"
```

## 1) Запуск локально (API + Web)

```powershell
npm run dev
```

Или раздельно:

```powershell
# API
cd "F:\Проекты MyWave\NEW2026\App Champ\MyWave_Event_App\services\api"
$env:PYTHONPATH = (Get-Location).Path
$env:APP_ENV = "development"
$env:SECRET_KEY = "local-dev-secret-change-me-32chars!!"
$env:DATABASE_URL = "sqlite:///./data/mywave_event.db"
$env:CORS_ORIGINS = "http://127.0.0.1:3000,http://localhost:3000"
C:\tmp\mw_event_api_venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload

# Web (второй терминал)
cd "F:\Проекты MyWave\NEW2026\App Champ\MyWave_Event_App\apps\web"
npm run dev -- --hostname 127.0.0.1 --port 3000
```

Открыть: http://127.0.0.1:3000

## 2) Пересборка БД Казань (seed)

Рекомендуемый способ (сам остановит API, seed, поднимет API):

```powershell
cd "F:\Проекты MyWave\NEW2026\App Champ\MyWave_Event_App"
npm run reseed
```

Или вручную — **сначала** остановите процесс на порту 8000, иначе WinError 32:

```powershell
Get-NetTCPConnection -LocalPort 8000 -ErrorAction SilentlyContinue |
  ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }

cd "F:\Проекты MyWave\NEW2026\App Champ\MyWave_Event_App\services\api"
$env:PYTHONIOENCODING = "utf-8"
C:\tmp\mw_event_api_venv\Scripts\python.exe "..\..\scripts\seed_kazan_2026.py" --reset-db
```

## 3) Тесты API

```powershell
cd "F:\Проекты MyWave\NEW2026\App Champ\MyWave_Event_App\services\api"
C:\tmp\mw_event_api_venv\Scripts\python.exe -m pytest -q
```

## 4) SMTP на Gmail (реальные OTP + approve на y.valeev@gmail.com)

1. Google Account → Security → **App passwords** (нужна 2FA).
2. Создайте пароль приложения «MyWave Event App».
3. В корне проекта создайте/дополните `.env`:

```env
OWNER_APPROVAL_EMAIL=y.valeev@gmail.com
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USE_TLS=true
SMTP_USER=y.valeev@gmail.com
SMTP_PASSWORD=xxxx xxxx xxxx xxxx
SMTP_FROM=y.valeev@gmail.com
API_PUBLIC_URL=http://127.0.0.1:8000
PUBLIC_WEB_URL=http://127.0.0.1:3000
```

4. Перезапустите API. Письма начнут уходить через SMTP; копии всё равно пишутся в `data\mail_outbox\`.

Проверка outbox без SMTP:

```powershell
Get-ChildItem "F:\Проекты MyWave\NEW2026\App Champ\MyWave_Event_App\data\mail_outbox" | Sort-Object LastWriteTime -Descending | Select-Object -First 5
```

## 5) Быстрый smoke без UI

```powershell
# health
curl.exe http://127.0.0.1:8000/health

# регистрация участника
curl.exe -X POST http://127.0.0.1:8000/api/v1/auth/register -H "Content-Type: application/json" -d "{\"phone\":\"+79001110001\",\"email\":\"test.athlete@example.com\",\"display_name\":\"Тест Участник\",\"requested_role\":\"participant\"}"

# заявка судьи (нужен approve)
curl.exe -X POST http://127.0.0.1:8000/api/v1/auth/register -H "Content-Type: application/json" -d "{\"phone\":\"+79001110002\",\"email\":\"test.judge@example.com\",\"display_name\":\"Тест Судья\",\"requested_role\":\"judge\"}"

# OTP для уже существующего телефона из seed
curl.exe -X POST http://127.0.0.1:8000/api/v1/auth/phone/request-otp -H "Content-Type: application/json" -d "{\"phone\":\"+79647005403\"}"
```

Approve локально без почты:

- UI: войти как `organizer@example.com` через **dev-login** (только development) или как `y.valeev@gmail.com` после seed → http://127.0.0.1:3000/admin/approvals
- Либо открыть HTML-ссылку из последнего файла в `data\mail_outbox\`

Dev-login (только local):

```powershell
curl.exe -X POST http://127.0.0.1:8000/api/v1/auth/dev-login -H "Content-Type: application/json" -d "{\"email\":\"organizer@example.com\",\"role\":\"organizer\"}"
```

## 6) Git remote (обязательно)

История не должна жить только на локальном диске.

```powershell
cd "F:\Проекты MyWave\NEW2026\App Champ\MyWave_Event_App"

# Вариант A: создать private repo и сразу запушить
gh repo create MyWave_Event_App --private --source=. --remote=origin --push

# Вариант B: если repo уже создан на GitHub
git remote add origin https://github.com/<ORG_OR_USER>/MyWave_Event_App.git
git push -u origin main
git push origin v0.4.0
```

## 7) Staging (локальный Docker)

```powershell
Copy-Item .env.staging.example .env.staging
# Отредактировать SECRET_KEY (≥32 символов)
docker compose -f docker-compose.staging.yml --env-file .env.staging up --build -d
curl.exe http://127.0.0.1:8001/health
```

Подробнее: `docs/OPERATIONS/STAGING.md`

## 8) EventReport / AI / Excel / dry-run (0.5.10)

Точные команды: [EVENT_REPORT_COMMANDS.md](./EVENT_REPORT_COMMANDS.md)

```powershell
cd "F:\Проекты MyWave\NEW2026\App Champ\MyWave_Event_App"
npm run dev
# API часто на :8010 (если :8000 занят Docker) — .env.local пишется сам

npm run dry-run:kazan
# или: powershell -File .\scripts\dry_run_kazan.ps1 -ApiBase http://127.0.0.1:8010
```

UI: `/events/1#report` · уведомления с кнопкой «Открыть» → deep-link.

## 9) Что дальше по продукту

Сделано до 0.5.20: день старта, протокол, Athlete ID, AI-отчёт, Excel, handoffs, guardian UX, DNS/DNF polish табло.

**Актуальный owner-only чеклист (пошагово):** [OWNER_ONLY_CHECKLIST.md](./OWNER_ONLY_CHECKLIST.md)

Кратко остаётся за владельцем:
1. SMTP → реальные OTP/approve
2. Публичный HTTPS staging (nginx/домен)
3. Полевой pilot (судья+организатор) — цифровой dry-run уже прогнан скриптом
4. Xiaomi SC10 / APK tooling (JDK/SDK)
5. (после пилота) ключи HTTP Contracts/Media/Finance

