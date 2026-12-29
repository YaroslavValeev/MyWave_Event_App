import { validateCompatibility } from "./compatibility";
import type { BriefContent, FieldError, KnowledgeOption, P105Catalogs, SpotCatalogItem } from "./types";

export const WIZARD_STEPS = [
  { n: 1, short: "Организатор", title: "Организатор и вид мероприятия" },
  { n: 2, short: "Программа", title: "Спортивная программа и правила" },
  { n: 3, short: "Дата и место", title: "Дата и площадка" },
  { n: 4, short: "Допуск", title: "Допуск, безопасность и судейство" },
  { n: 5, short: "Условия", title: "Ресурсы и условия" },
  { n: 6, short: "Предпросмотр", title: "Три предпросмотра и готовность" },
] as const;

export function isTraining(content: BriefContent): boolean {
  return content.event_type === "training";
}

function optsCount(items: { label_ru?: string }[]): number {
  return items.filter((i) => (i.label_ru || "").trim()).length;
}

function badIso(value: string): boolean {
  if (!value) return true;
  try {
    const d = new Date(value.replace("Z", "+00:00"));
    return Number.isNaN(d.getTime());
  } catch {
    return true;
  }
}

export function validateBrief(
  content: BriefContent,
  catalogs: P105Catalogs | null,
  spots: SpotCatalogItem[],
): FieldError[] {
  const E: FieldError[] = [];
  const add = (step: number, field: string, msg: string, blocks = true) => {
    E.push({ step, field, msg, blocks });
  };

  const title = content.event_title.trim();
  if (!title) add(1, "event_title", "Укажите название мероприятия.");
  else if (title.length < 5)
    add(1, "event_title", "Название слишком короткое: нужно не меньше 5 символов.");
  if (!content.event_type) add(1, "event_type", "Выберите тип мероприятия.");
  if (!content.competition_format)
    add(
      1,
      "competition_format",
      isTraining(content)
        ? "Выберите соревновательный формат или «Без соревновательного зачёта»."
        : "Выберите соревновательный формат.",
    );
  if (!content.conduct_method)
    add(1, "conduct_method", "Выберите способ проведения: открытая вода или бассейн.");
  if (!content.towing_method)
    add(1, "towing_method", "Выберите способ буксировки: электротяга или катер.");
  if (!content.event_level) add(1, "event_level", "Выберите уровень мероприятия.");
  if (!content.official_status)
    add(1, "official_status", "Укажите, есть ли у мероприятия официальный статус.");
  if (!content.region) add(1, "region", "Выберите регион.");
  if (content.org_contact_email && !content.org_contact_email.includes("@"))
    add(
      1,
      "org_contact_email",
      "Проверьте адрес почты: нужен вид «имя@пример.рф» или тестовая заглушка.",
      false,
    );

  if (!content.program_items.length)
    add(2, "program_items", "Выберите дисциплину — от неё зависят категории и правила.");
  content.program_items.forEach((p, i) => {
    const nm =
      catalogs?.disciplines.find((d) => d.code === p.discipline)?.label_ru || `элемент ${i + 1}`;
    if (!optsCount(p.categories))
      add(2, `cat-${i}`, `Укажите категории для дисциплины «${nm}».`);
    if (!p.rules_id) add(2, `rules-${i}`, `Выберите версию правил для дисциплины «${nm}».`);
    if (!p.knowledge_template)
      add(2, `tpl-${i}`, `Выберите требования из базы знаний для дисциплины «${nm}».`);
  });

  if (!content.starts_at) add(3, "starts_at", "Укажите дату и время начала.");
  else if (badIso(content.starts_at))
    add(3, "starts_at", "Дата начала: проверьте формат даты и времени.");
  if (!content.ends_at) add(3, "ends_at", "Укажите дату и время окончания.");
  else if (badIso(content.ends_at))
    add(3, "ends_at", "Дата окончания: проверьте формат даты и времени.");
  if (content.starts_at && content.ends_at && !badIso(content.starts_at) && !badIso(content.ends_at)) {
    if (content.ends_at <= content.starts_at)
      add(3, "ends_at", "Окончание должно быть позже начала.");
  }
  if (!isTraining(content)) {
    if (!content.registration_deadline) add(3, "registration_deadline", "Укажите срок окончания регистрации.");
    else if (content.starts_at && content.registration_deadline >= content.starts_at)
      add(3, "registration_deadline", "Регистрация должна заканчиваться до начала мероприятия.");
  }

  if (content.venue_source === "spotmap") {
    if (!content.spot_id)
      add(3, "spot_id", "Укажите площадку — документы безопасности не подтверждены.");
    else if (!content.installation_id) add(3, "installation_id", "Выберите установку на площадке.");
  } else {
    if (!content.venue_manual_name.trim()) add(3, "venue_manual_name", "Укажите название площадки.");
    if (!content.venue_manual_address.trim())
      add(3, "venue_manual_address", "Укажите адрес или ориентир площадки.");
  }

  if (!optsCount(content.eligibility_docs))
    add(
      4,
      "eligibility_docs",
      isTraining(content) ? "Укажите применимый допуск для тренировки." : "Перечислите, что нужно для допуска.",
    );
  if (content.minors_allowed && !content.guardian_consent_note.trim())
    add(4, "guardian_consent_note", "Опишите согласие представителя для несовершеннолетних.");
  if (!optsCount(content.safety_measures)) add(4, "safety_measures", "Перечислите меры безопасности.");
  if (!content.responsible_person.trim())
    add(4, "responsible_person", "Укажите ответственного за проведение.");

  if (!isTraining(content)) {
    if (!content.judging_panel) add(4, "judging_panel", "Выберите состав судейской коллегии.");
    else if (content.judging_panel === "custom") {
      const n = content.judges_count;
      if (n == null) add(4, "judges_count", "Укажите число судей.");
      else if (!(n >= 1 && n <= 20)) add(4, "judges_count", "Число судей — от 1 до 20.");
    }
  }

  if (!content.athlete_fee) add(5, "athlete_fee", "Укажите, платное ли участие спортсменов.");
  else if (content.athlete_fee === "paid") {
    if (content.athlete_fee_amount == null || !(content.athlete_fee_amount > 0))
      add(5, "athlete_fee_amount", "Спортивный взнос должен быть больше нуля.");
  }
  if (!content.spectator_entry) add(5, "spectator_entry", "Укажите условия входа для зрителей.");
  else if (content.spectator_entry === "paid") {
    if (content.spectator_ticket_price == null || !(content.spectator_ticket_price > 0))
      add(5, "spectator_ticket_price", "Цена билета должна быть больше нуля.");
  }
  if (content.spectator_entry && content.spectator_entry !== "none" && !content.spectator_zones.trim())
    add(5, "spectator_zones", "Опишите, где размещаются зрители.");
  if (!content.how_to_get.trim()) add(5, "how_to_get", "Опишите, как добраться до площадки.");

  E.push(...validateCompatibility(content, catalogs, spots));
  return E;
}

export function stepErrors(
  content: BriefContent,
  step: number,
  catalogs: P105Catalogs | null,
  spots: SpotCatalogItem[],
  onlyBlocking = true,
): FieldError[] {
  return validateBrief(content, catalogs, spots).filter(
    (e) => e.step === step && (!onlyBlocking || e.blocks !== false),
  );
}

export function itemGate(
  templateKey: string | null,
  templates: KnowledgeOption[],
  rulesConfirms: boolean,
): { ok: boolean; text: string } {
  if (!templateKey) return { ok: false, text: "требования не выбраны" };
  const t = templates.find((x) => x.key === templateKey);
  if (!t) return { ok: false, text: "требования не выбраны" };
  if (t.verification_status === "UNKNOWN") return { ok: false, text: "источник не проверен" };
  if (t.verification_status === "DEPRECATED") return { ok: false, text: "шаблон устарел" };
  if (t.currency_status !== "CURRENT") return { ok: false, text: "версия заменена новой" };
  if (!t.confirms_sport_rules && !rulesConfirms)
    return { ok: false, text: "источник не подтверждает спортивные правила" };
  return { ok: true, text: "источник проверен, версия действующая" };
}