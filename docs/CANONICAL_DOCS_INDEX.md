# Canonical Docs Index — MyWave Event App

Дата: 2026-10-27  
Статус: активный  
Факт продукта: см. `docs/STATUS/CURRENT_STATE.md` (версия **0.5.10**, DoD v1 ~80%).

| Документ | Путь | Назначение | Когда обновлять |
|----------|------|------------|-----------------|
| README | `/README.md` | Точка входа | структура, команды |
| AGENTS | `/AGENTS.md` | правила агентов | ownership, DoD |
| PRD | `docs/PRODUCT/PRD.md` | продукт | функции/сценарии |
| Roles | `docs/PRODUCT/USER_ROLES_AND_JOURNEYS.md` | роли | RBAC/UX |
| Roadmap | `docs/PRODUCT/ROADMAP.md` | этапы | приоритеты |
| Kazan dry-run | `docs/PRODUCT/KAZAN_VIRTUAL_DRY_RUN.md` | виртуальный E2E Казань P/N | пилот / seed gaps |
| Event reporting | `docs/PRODUCT/EVENT_REPORTING_MODEL.md` | Dual-track отчётность | слой отчёта / AI flags |
| CHECKLIST-01 | `docs/PRODUCT/CHECKLIST-01_SPEC.md` | чек-лист организатора → кабинет события | каталог / импорт / экземпляр |
| Role physical actions | `docs/PRODUCT/ROLE_PHYSICAL_ACTIONS.md` | физ. шаги ↔ роли ↔ App | handoff на площадке |
| Architecture | `docs/ARCHITECTURE/ARCHITECTURE.md` | фактическая архитектура | модули |
| Data model | `docs/ARCHITECTURE/DATA_MODEL.md` | сущности | schema |
| Offline | `docs/ARCHITECTURE/OFFLINE_SYNC.md` | offline (этап 3+) | sync |
| Integrations | `docs/ARCHITECTURE/INTEGRATIONS.md` | адаптеры | Telegram/MAX и др. |
| ADR | `docs/ARCHITECTURE/decisions/` | решения | любое существенное |
| Publications ADR | `docs/ARCHITECTURE/decisions/ADR-0013-event-publications.md` | лента post/news | контент |
| Android delivery ADR | `docs/ARCHITECTURE/decisions/ADR-0014-android-delivery.md` | PWA → Capacitor | mobile |
| Champ program | `docs/STATUS/CHAMP_MODERNIZATION_PROGRAM.md` | оркестрация модернизации | релизы Champ |
| CHAMP-01 report | `docs/STATUS/CHAMP-01_REPORT.md` | судейское место + приёмка | CHAMP-01 |
| CHAMP-01 owner | `docs/OPERATIONS/CHAMP-01_OWNER_CHECKLIST.md` | ручной пилот владельца | CHAMP-01 |
| Integration stand | `docs/OPERATIONS/INTEGRATION_CHECKLIST_CHAMP.md` | временная интеграция #21+#22, do not merge | draft #23 |
| Xiaomi 14 checklist | `docs/OPERATIONS/XIAOMI14_TEST_CHECKLIST.md` | полевой тест Mi 14 | device QA |
| Workflow diagrams | `docs/PRODUCT/WORKFLOW_DIAGRAMS.md` | Mermaid A–I + матрица | journeys |
| Guidance ADR | `docs/ARCHITECTURE/decisions/ADR-0015-journey-guidance.md` | ролевые подсказки | UX |
| Scoreboard ADR | `docs/ARCHITECTURE/decisions/ADR-0016-live-scoreboard.md` | SSE табло | live |
| Protocol revisions ADR | `docs/ARCHITECTURE/decisions/ADR-0017-protocol-revisions.md` | снимки протоколов | docs |
| FVLS Contracts ADR | `docs/ARCHITECTURE/decisions/ADR-0018-fvls-contract-system-adapter.md` | договорной адаптер | интеграции |
| FVLS Contract plan | `docs/PRODUCT/FVLS_CONTRACT_INTEGRATION.md` | 12 задач + dry-run | Contract System |
| Android build | `docs/OPERATIONS/ANDROID_BUILD.md` | Capacitor / APK blockers | mobile |
| Playwright E2E | `e2e/README.md` | SC01–SC10 | QA |
| API | `docs/API/API_CONTRACT.md` | контракт | endpoint |
| Analytics | `docs/API/ANALYTICS_EVENTS.md` | события аналитики | новые сценарии |
| Security | `docs/SECURITY/SECURITY.md` | безопасность | auth/uploads |
| Privacy | `docs/SECURITY/PRIVACY_AND_CONSENT.md` | согласия | consent |
| Legal texts | `docs/LEGAL/` | рабочие тексты документов | смена версии consent |
| Legal basis codes | `docs/LEGAL/legal_basis_codes_v0.1.md` | основания допуска/отказа | eligibility |
| Threat model | `docs/SECURITY/THREAT_MODEL.md` | угрозы | новые поверхности |
| Runbook | `docs/OPERATIONS/RUNBOOK.md` | запуск | ops |
| **How to use** | `docs/OPERATIONS/HOW_TO_USE.md` | состав + сценарии UI | первый вход владельца |
| Owner cmds | `docs/OPERATIONS/OWNER_COMMANDS.md` | команды владельца | ops |
| Owner-only checklist | `docs/OPERATIONS/OWNER_ONLY_CHECKLIST.md` | SMTP/HTTPS/pilot/Xiaomi — только владелец | ops |
| Auth phone | `docs/OPERATIONS/AUTH_PHONE.md` | phone OTP | auth |
| Server cmds | `docs/OPERATIONS/SERVER_COMMANDS.md` | сервер | деплой |
| Backup | `docs/OPERATIONS/BACKUP_RESTORE.md` | backup | storage |
| Release | `docs/OPERATIONS/RELEASE.md` | релиз | versioning |
| Staging | `docs/OPERATIONS/STAGING.md` | staging env | deploy staging |
| Staging harden plan | `docs/OPERATIONS/NEXT_HARDENING_PLAN.md` | хвост до DoD v1 | owner + ops |
| Event report cmds | `docs/OPERATIONS/EVENT_REPORT_COMMANDS.md` | AI/Excel/smoke/server | отчётность 0.5.9 |
| Testing | `docs/QUALITY/TESTING.md` | тесты | coverage |
| A11y | `docs/QUALITY/ACCESSIBILITY.md` | доступность | UI |
| Current state | `docs/STATUS/CURRENT_STATE.md` | факт | каждый цикл |
| Changelog | `docs/STATUS/CHANGELOG.md` | изменения | каждый цикл |
| Tech debt | `docs/STATUS/TECH_DEBT.md` | долг | ограничения |
| AI ops | `docs/AI_AGENT_OPERATING_MODEL.md` | оркестрация агентов | процесс |

Архив Download Center: `releases/download-center-2026-08-02/` — не канон ядра приложения.
