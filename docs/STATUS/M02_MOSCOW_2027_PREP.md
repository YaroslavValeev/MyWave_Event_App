# M02 Москва 26–27 июня 2027 — локальная подготовка

**Ветка:** `feature/m02-moscow-2027-06`  
**Статус:** локальный учебный профиль, **не production**

## Что сделано

- Фикстура: `services/api/tests/fixtures/m02_moscow_2027.json`
- Тесты: `services/api/tests/test_m02_moscow_profile.py`
  - каталог дисциплин
  - создание draft-события
  - сценарий: регистрация → 2 синтетических участника → фото-протокол → verify
- Дисциплины: `wakeboard_boat`, `wakesurf_boat`, `wakeskim` (уже в каталоге)

## Что не входит

- Deploy / staging / SSH
- Медицинские поля (отдельный OK на privacy)
- Реальные ФИО / медсправки
- Официальное положение Федерации

## Проверка

```powershell
cd services/api
python -m pytest tests/test_m02_moscow_profile.py -q
```
