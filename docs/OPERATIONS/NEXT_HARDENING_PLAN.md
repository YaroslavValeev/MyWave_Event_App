# План дожима staging / DoD v1 (сверка 2026-12-24)

## Цель

Закрыть всё, что можно кодом и ops-доками до полевого пилота. Пилот на площадке и боевые секреты SMTP — только владелец.

## Порядок

| # | Шаг | Кто | Статус |
|---|-----|-----|--------|
| 1 | DATA_DIR=/data в Docker (mail_outbox рядом с БД) | код 0.5.14 | в этом релизе |
| 2 | Compose profile `ollama` + сеть `ai-team_default` | код 0.5.14 | в этом релизе |
| 3 | `scripts/staging_up.sh` — up + network + health | код 0.5.14 | в этом релизе |
| 4 | Runbook: туннель SSH, UFW, диск, SMTP, nginx-пример | docs | в этом релизе |
| 5 | `/health` отдаёт `version` | код 0.5.14 | в этом релизе |
| 6 | Owner: SMTP-доставка OTP (порты 465/587 с VPS сейчас timeout) | owner | pending |
| 7 | Публичный URL `https://event.mywavewake.ru` + web `b393adb` | owner/агент | **done** 2026-12-24 |
| 8 | Диск VPS (`/` = 92% после prune/rebuild 2026-12-24) | owner | pending, всё ещё ≥85% |
| 9 | Owner: полевой dry-run судья+организатор | owner | **блокер DoD v1** |
| 10 | Media / FieldMoment / STT | код Stage 5+ | после пилота |
| 11 | ~~Live board polish / PDF protocol~~ | код | PDF 0.5.18; DNS/DNF polish 0.5.20 |
| 12 | Owner checklist (SMTP/HTTPS/pilot) | owner | [OWNER_ONLY_CHECKLIST.md](./OWNER_ONLY_CHECKLIST.md) |

## Критерий «staging hardened»

- [x] `curl /health` → `version` = текущий semver, `db_ok` true (стенд 0.5.20, 2026-12-24)  
- [ ] OTP: либо SMTP delivered, либо файл в `/data/mail_outbox` (outbox есть; SMTP 465/587 timeout)  
- [ ] EventReport assemble → `AI: openai` при profile ollama (или cloud proxy)  
- [x] Web доступен: публичный URL `https://event.mywavewake.ru`  
- [ ] Диск < 85% после prune (после выкладки 2026-12-24 `/` = 92%)  

## Rollback

`git checkout` предыдущего tag / `docker compose ... up -d --build` с прошлым SHA. Volume `staging_api_data` не удалять.
