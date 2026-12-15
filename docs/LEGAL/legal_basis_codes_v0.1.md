# legal_basis_code — каталог v0.1

Дата: 2026-11-07  
Статус: **утверждено владельцем** (MVP-default, план FVLS Contract §10a)  
Машинный SoT кодов: `services/api/app/domain/legal_basis.py`

Юрист ФВЛС может уточнять формулировки `title_ru`. **Коды стабильны**; breaking change = новая версия файла (`v0.2`).

| Code | Блокирует спортдопуск? | Смысл |
|------|------------------------|-------|
| `REG_ENTRY_CLOSED` | да | регистрация/заявка закрыта регламентом |
| `REG_AGE_CATEGORY` | да | возраст/категория |
| `MED_REQUIRED_MISSING` | да | нет меддопуска при требовании |
| `MED_EXPIRED` | да | медсправка просрочена |
| `GUARD_CONSENT_MISSING` | да | нет согласия представителя |
| `GUARD_CONSENT_REVOKED` | да | согласие представителя отозвано |
| `ORG_REFUSED_WITH_BASIS` | да | отказ организатора с основанием |
| `SANCTION_DQ` | да | дисквалификация |
| `EVENT_CANCELLED` | да | мероприятие отменено |
| `DOC_SPORT_CONSENT_MISSING` | да | нет обязательного спортивного согласия |
| `MEDIA_AD_CONSENT_MISSING` | **нет** | нет рекламного согласия |
| `MEDIA_PROGRAM_OPT_OUT` | **нет** | нет медиапрограммы |
| `MEDIA_COMMERCIAL_IMAGE_OPT_OUT` | **нет** | нет commercial image |
| `PUBLISH_NAME_OPT_OUT` | **нет** | маскируем ФИО, допуск сохраняем |
