# P1-03a — Synthetic ApprovalRequest Gate (draft stub)

**Задача:** `P1-03a` / isolated synthetic `ApprovalRequest` gate  
**Дата:** 2026-12-28  
**Статус:** draft implementation stub; полный отчёт координатор дополнит после merge.

## Цель

Изолированный синтетический контур одобрения: `WAIT_OWNER` → решение Owner → повторная проверка → атомарное локальное исполнение. Без mount на `app.main`, без сети, без реальных PII и без финансовых действий.

## Изоляция

| Правило | Как соблюдено |
|---------|----------------|
| Отдельный `DeclarativeBase` | `P103AApprovalGateBase` |
| Table prefix | `p1_03a_` |
| In-memory SQLite only | `create_p1_03a_engine` |
| Append-only | BEFORE UPDATE/DELETE + `PRAGMA recursive_triggers=ON` |
| Не монтировать на main | нет импортов / `include_router` в `app.main` |
| Cross-contour | тонкая таблица TypedRef #28↔#29 внутри пакета (Dot helpers P1-03 придут отдельно) |

## SIMULATED

Все автоматические Owner-решения в этом контуре принимаются только с `decision_mode="SIMULATED"`. `decision_actor_id` берётся из verified ServerScope, не из клиента.

## Вне скоупа

Production deploy, real adapters (email/Telegram/Slack/webhooks), изменение `m02_test`, правки `app.main`.
