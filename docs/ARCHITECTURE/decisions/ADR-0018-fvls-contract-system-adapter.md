# ADR-0018: FVLS Contract System — адаптер, не ядро Champ App

Дата: 2026-11-07  
Статус: accepted (фаза A в коде; адаптер Contract — по флагам)  
Владелец запроса: Ярослав Валеев / ФВЛС Москва  
Утверждение §10a плана интеграции: **2026-11-07** (owner)

## Контекст

Нужна интеграция договорной системы (FVLS Contract System) в подготовку и проведение соревнований: документы, допуски, согласия представителей, медиаправа, финансы, отмена мероприятия. Цифровой календарь Федерации остаётся связующим звеном экосистемы.

Champ App уже SoT соревнования (Event, roster, heats, results, protocol revisions, Athlete ID, consent Stage 1). Нельзя превратить ядро в «второй Contract System» или привязать UX к сайту MyWave.

## Решение

1. **Champ App API + БД** остаются Source of Truth для спортивного события: Event, Participant, Heat/StartList, Result, ProtocolRevision, JudgeScore, Checklist, Applications.
2. **FVLS Contract System** — внешний **адаптер** (как Telegram/MAX): выдаёт/хранит договорные основания, комплекты документов, статусы подписей; Champ App хранит **ссылки и статусы проверки**, не дублирует полный текст всех договоров.
3. **Цифровой календарь Федерации** — внешний связующий слой. Champ App получает/отдаёт `calendar_event_id` / внешние ключи; не становится SoT календаря без отдельного ADR владельца.
4. **Eligibility gate ≠ commercial consent.** Отсутствие рекламного согласия, подписки на медиапрограмму или разрешения на необязательное коммерческое использование изображения **не** блокирует спортивный допуск. Каждый отказ допуска обязан иметь `legal_basis_code` + человекочитаемое основание.
5. **Протоколы и результаты** остаются в Champ App с прослеживаемой историей (ADR-0017 revisions + Result lifecycle). Во внешние контуры (спортпрофиль, Media Center, финансы) уходят только **подтверждённые** артефакты по явной политике.
6. UX: минимализм Champ App / PWA сохраняется. Договорный UI — узкие статусы и deep-link во внешнюю систему, без «юридического кабинета» внутри event card.

## Анти-дублирование

| Данные | Владелец | В Champ App |
|--------|----------|-------------|
| Договор / подпись / шаблон | Contract System | `contract_ref`, status, purpose, version |
| Спортивный допуск / медфлаг / заявка | Champ App (+ medical evidence) | Participant, Application, checklist |
| Официальный протокол / результат | Champ App | Result + ProtocolRevision |
| Медиаправа / аккредитация СМИ | Contract System + Media Center | refs + gate flags на Event |
| Расходы / платежи | Финансовый контур | `expense_ref` после подтверждения |
| Календарь Федерации | Calendar SoT | `external_calendar_id` |

## Последствия

- Новый пакет адаптера: `services/api` → `adapters/fvls_contracts` (или `packages/` позже) + feature flag `ENABLE_FVLS_CONTRACTS`.
- Расширение consent/eligibility model (минор, guardian) — отдельным PR после каталога purposes.
- Venue ID / Discipline ID — нормализация идентификаторов (сейчас venue/disciplines как строки на Event/Category).
- Интеграционный dry-run: организатор + судья + взрослый + несовершеннолетний с представителем — после фаз A–C плана.

## Альтернативы (отклонены)

- Встроить полный Contract System в Champ App — дублирование SoT, размытие продукта.
- Делать календарь Федерации ядром Event App — нарушает ADR-0001.
- Блокировать допуск без медиа-согласия — прямо противоречит ТЗ владельца.
