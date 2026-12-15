# Интеграции

**Дата:** 2026-08-04  

## 1. Правило

Интеграции — **адаптеры** вокруг API. Source of truth остаётся в MyWave Event App DB.

## 2. Матрица

| Система | Stage | Направление | Статус |
|---------|-------|-------------|--------|
| Browser / PWA | 1 | Client → API | В работе (scaffold) |
| Postgres | 1 optional / prod | API → DB | Documented |
| Redis | optional | cache/queue | Не обязателен Stage 1 |
| Site_MyWave Download Center | archive | Site → files | Архив в `releases/`; не runtime app |
| Telegram | 4 | Adapter ↔ API | Feature flag off |
| MAX | 4 | Adapter ↔ API | Feature flag off |
| Analytics sink | 2+ | API/Web → sink | События описаны; sink TBD |
| Object storage (S3/local) | 2 | Artifacts | TBD |
| FVLS Contract System | 2 (adapter) | Champ ↔ Contracts | ADR-0018; план `docs/PRODUCT/FVLS_CONTRACT_INTEGRATION.md`; flag `ENABLE_FVLS_CONTRACTS` |
| FVLS Digital Calendar | 2 (external SoT) | Calendar ↔ Event refs | только `ExternalRef`; не ядро Champ |
| FVLS Media Center | 2+ | rights rights / permits | после Contract bindings |
| Sports profile / Finance | 2+ | outbound confirmed artifacts | только published/confirmed |

## 3. Feature flags (.env)

```text
ENABLE_TELEGRAM_ADAPTER=0
ENABLE_MAX_ADAPTER=0
ENABLE_FVLS_CONTRACTS=0
ENABLE_AUDIT_LOG=1
```

## 4. Контракт адаптера (будущий)

- Auth: service account / webhook secret.
- Только вызовы `/api/v1/...`.
- Не пишет напрямую в БД.
- Не хранит копию PII дольше политики retention.

## 5. Download Center

Связан с **дистрибуцией билдов**, когда они появятся. Команды деплоя Flask-карточки **не** являются командами деплоя этого приложения. См. архив `releases/download-center-2026-08-02/`.

## 6. Запреты

- Не делать Telegram primary UX Stage 1.
- Не синхронизировать Event SoT в сайт двусторонне без отдельного ADR.
- Не дублировать полный Contract System внутри Champ App (только refs + eligibility).
- Не блокировать спортивный допуск из‑за отсутствия рекламного/медиа commercial consent (ADR-0018).
