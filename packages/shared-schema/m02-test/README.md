# M02-TEST Shared Schemas (P1-01 / P1-02)

Изолированный синтетический контур идентичности для FVLS-ECO-ADR-001 v0.2.3.

**Не** часть production SoT Champ App.

## Canonical TypedRef (P1-02)

`local_id` — **только строка** (1..128, без whitespace).  
Отклоняются: `bool`, `int`, `float` (в т.ч. `7.0`), whitespace-only, длина > 128.

Коллизия Org A/B: оба используют `local_id = "7"` при разных `issuer`/`tenant_id`.

## Запреты

- Bare ID без `issuer`/`tenant_id` — невалиден.
- `person_id` без confirmed + evidence + active target — не выдаётся.
- Mapping всегда tenant-scoped (source **и** target).
- TypedRef — идентификатор, не credential; `/auth/session` требует отдельный synthetic credential.
