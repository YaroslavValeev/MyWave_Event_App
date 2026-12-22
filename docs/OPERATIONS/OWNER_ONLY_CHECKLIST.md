# Owner-only checklist — только то, что может сделать владелец

Дата: 2026-12-18 (Europe/Moscow).  
Агенты закрывают код/CI/доки; ниже — шаги **только с вашими секретами, DNS, устройством и людьми**.

Рабочий корень на VPS (подставьте свой путь, если другой):

```bash
cd ~/MyWave_Event_App   # или фактический clone
git pull origin main
```

Локальный Windows-корень (если работаете с ПК):

```powershell
cd "F:\Проекты MyWave\NEW2026\App Champ\MyWave_Event_App"
git pull origin main
```

---

## A. SMTP на staging (реальные OTP / approve)

**Зачем:** без SMTP коды лежат только в `/data/mail_outbox`; на площадке нужны письма.

1. Google Account → Security → **2-Step Verification** (включено).
2. Security → **App passwords** → создать пароль «MyWave Event App», скопировать 16 символов.
3. На VPS отредактируйте `.env.staging` (не коммитьте):

```bash
nano .env.staging
```

Добавьте/проверьте:

```env
OWNER_APPROVAL_EMAIL=y.valeev@gmail.com
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USE_TLS=true
SMTP_USER=y.valeev@gmail.com
SMTP_PASSWORD=xxxx xxxx xxxx xxxx
SMTP_FROM=y.valeev@gmail.com
API_PUBLIC_URL=https://ВАШ_API_HOST
PUBLIC_WEB_URL=https://ВАШ_WEB_HOST
CORS_ORIGINS=https://ВАШ_WEB_HOST
```

4. Перезапуск API:

```bash
docker compose -f docker-compose.staging.yml --env-file .env.staging up -d api
curl -sS http://127.0.0.1:8001/health
```

5. Проверка: запросите OTP; копия всегда в outbox. Читайте **письмо**, не `*_ERROR.txt`:

```bash
# только команды по одной строке (не склеивайте)
docker compose -f docker-compose.staging.yml exec api \
  sh -c "ls -t /data/mail_outbox/*_at_*.txt | head -n 1 | xargs -r cat"

docker compose -f docker-compose.staging.yml exec api \
  sh -c "ls -t /data/mail_outbox/*ERROR*.txt | head -n 1 | xargs -r cat"
```

Если ERROR = `Network is unreachable`, а `getent hosts smtp.gmail.com` показывает только IPv6: на VPS нет IPv6-маршрута. Обход для пилота — OTP из outbox. Исправление SMTP: исходящий TCP 587 + предпочтение IPv4 (см. PR smtp-prefer-ipv4) или открыть IPv6 у хостера.

**Критерий готовности:** OTP в outbox (и желательно на почте); `/health` → `db_ok: true`.

### A2. Если письма не доходят: проверка исходящих портов Gmail

На VPS (агент панель хостера открыть не может):

```bash
python3 - <<'PY'
import socket
for port in (587, 465):
    try:
        infos = socket.getaddrinfo("smtp.gmail.com", port, socket.AF_INET, socket.SOCK_STREAM)
        ip = infos[0][4][0]
        s = socket.create_connection((ip, port), timeout=8)
        s.close()
        print(f"OK {ip}:{port}")
    except Exception as exc:
        print(f"FAIL {port}: {exc}")
PY
```

- `FAIL 587: timed out` — в панели хостера разрешите **исходящий TCP 587** (и при необходимости 465).
- После merge fallback 465: `git pull` и `docker compose ... up -d --build api`, затем новый OTP.
- Пока почта закрыта — вход по коду из outbox (см. выше).

---

## B. Публичный HTTPS URL (nginx + DNS)

**Зачем:** доступ без SSH-туннеля для судьи/организатора на площадке.

1. Выберите отдельные хосты (не ломая Site_MyWave), например:
   - web: `event.example.ru`
   - api: `event-api.example.ru` (или path `/api` на одном хосте — как в вашем nginx-плане)
2. DNS: A/AAAA на IP VPS.
3. Скопируйте пример и подставьте `server_name` / upstream:

```bash
sudo cp docs/OPERATIONS/nginx-mwe-staging.example.conf /etc/nginx/sites-available/mwe-staging
sudo nano /etc/nginx/sites-available/mwe-staging
sudo ln -sf /etc/nginx/sites-available/mwe-staging /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

4. Certbot (если используете Let’s Encrypt):

```bash
sudo certbot --nginx -d event.example.ru -d event-api.example.ru
```

5. Обновите в `.env.staging` `PUBLIC_WEB_URL`, `API_PUBLIC_URL`, `CORS_ORIGINS` на **https**-URL.
6. Пересоберите web с новым `NEXT_PUBLIC_API_BASE_URL`:

```bash
# в compose / .env.staging задайте NEXT_PUBLIC_API_BASE_URL=https://event-api.example.ru
docker compose -f docker-compose.staging.yml --env-file .env.staging up -d --build web api
```

7. UFW / панель хостинга: открыть 80/443; **не** открывать 8001 наружу без необходимости.

**Критерий готовности:** с телефона (мобильный интернет) открывается web, логин OTP работает, `curl https://…/health` ок.

Подробнее: [STAGING.md](./STAGING.md), [SERVER_COMMANDS.md](./SERVER_COMMANDS.md).

---

## C. Диск VPS (если `df -h /` ≥ 85%)

```bash
df -h /
docker system df
docker system prune -af --volumes=false
# НЕ удаляйте volume staging_api_data без бэкапа
df -h /
```

**Критерий:** использование корневого раздела < 85%.

---

## D. Полевой pilot dry-run (блокер DoD v1)

Агент может прогнать только виртуальный контур (`python3 scripts/dry_run_judge_organizer.py` на локальном development API). Полевой день с людьми — только вы.

**Нужны:** 1 организатор + 1 судья (можно вы), телефон с браузером, событие на staging (`https://event.mywavewake.ru`).

1. Убедитесь, что A+B сделаны (или стабильный туннель + outbox).
2. Войдите как организатор → создайте/откройте событие → статус `registration_open` / `live`.
3. Чеклист, документы, стартовый список, heats.
4. Судья: вкладка «Оценка» → выставить баллы; при обрыве сети — локальная очередь (0.5.19).
5. Организатор: табло (DNS/DNF), протокол, при необходимости PDF/DOCX.
6. Несовершеннолетний (опционально FVLS): профиль представителя → согласие «законный представитель» → staff на вкладке «Участники» создаёт/активирует связь → «Проверить допуск».
7. Зафиксируйте результат в чат/issue: PASS/FAIL по шагам, скрин/заметки, модель телефона.

Виртуальный прогон (не заменяет поле): [KAZAN_VIRTUAL_DRY_RUN.md](../PRODUCT/KAZAN_VIRTUAL_DRY_RUN.md).

**Критерий DoD v1:** один полный день старта «судья+организатор» без критичных блокеров.

---

## E. Xiaomi 14 / SC10 (ручной)

1. Открыть staging URL на Xiaomi 14 (Chrome).
2. Пройти чек-лист X14-01…20 из docs (если файл в репо — `docs/QUALITY` / e2e notes).
3. Отметить NOT RUN → PASS/FAIL в CURRENT_STATE (или скажите агенту результат — обновит статус).

---

## F. APK debug (сейчас BLOCKED)

Нужны на вашей машине:

1. Установить JDK 17+ и Android SDK; задать `JAVA_HOME`, `ANDROID_HOME`.
2. В репо:

```bash
cd apps/mobile   # Capacitor scaffold
npx cap doctor
# далее sync/build только после doctor OK
```

3. Собрать debug APK и прогнать smoke на устройстве.

Пока doctor пишет MISSING — APK не обещаем.

---

## G. Боевые URL/ключи FVLS Contract / Media / Finance (после пилота)

1. Получить staging URL контрактного/медиа/finance контура от партнёра.
2. Положить в `.env.staging` (имена уточнить по INTEGRATIONS / feature flags) — **не в git**.
3. Сказать агенту: «ключи на staging есть» — включим HTTP вместо stub в отдельном PR.

---

## Чего агент уже не ждёт от вас для кода

- Исключение `guardian_sport_participation` из публичного каталога — **сделано** (PR #13).
- UI согласий / guardian staff / polish DNS-DNF табло — в PR этой итерации.
- Pytest / CI — агент гоняет сам.

После выполнения A–D напишите в чат одну строку:  
`Owner: SMTP=ok HTTPS=ok disk=ok pilot=PASS|FAIL` — обновим CURRENT_STATE.
