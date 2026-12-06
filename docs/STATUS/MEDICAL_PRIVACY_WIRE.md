# Medical flag privacy — локальная проводка

**Ветка:** `fix/champ-medical-privacy-wire`  
**Статус:** локально, **не production / не staging deploy**

## Поведение

| Кто | `has_medical_cert` в списке участников |
| --- | --- |
| organizer / federation_manager / event_admin / platform_admin | `true` / `false` |
| participant / judge / прочие | `null` (= неизвестно) |
| аноним | 401 |

URL справки по-прежнему не отдаётся.

## UI

`null` → «Сведения недоступны», не «Справки нет».  
Счётчик не агрегирует неизвестные значения как отсутствие справок.

## Проверка

```powershell
cd services/api
python -m pytest tests/test_medical_privacy_wire.py tests/test_competition.py -q
cd ../../apps/web
node --experimental-strip-types --test tests/medical-status.test.mjs
```

## Ограничения

Временное правило по роли staff (EVENT_WRITE_ROLES), не полная матрица calendar/revoke.  
Production merge/deploy — только после отдельного OK.
