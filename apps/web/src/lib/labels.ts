/** Русские лейблы статусов и типов — SoT для UI, коды API не меняем. */

export const RESULT_STATUS_LABELS: Record<string, string> = {
  draft: "Черновик",
  verified: "Проверен",
  published: "Опубликован",
  void: "Аннулирован",
};

export const APPLICATION_STATUS_LABELS: Record<string, string> = {
  draft: "Черновик",
  submitted: "На рассмотрении",
  pending: "На рассмотрении",
  accepted: "В составе",
  rejected: "Отклонена",
  registered: "В составе",
};

export const HEAT_STATUS_LABELS: Record<string, string> = {
  planned: "Запланирован",
  ready: "Готов",
  on_water: "На воде",
  completed: "Завершён",
  cancelled: "Отменён",
};

export const ENTRY_STATUS_LABELS: Record<string, string> = {
  scheduled: "В списке",
  checked_in: "Явка подтверждена",
  ready: "Готов",
  on_water: "На воде",
  completed: "Финиш",
  dns: "Не стартовал",
  dnf: "Не финишировал",
};

/** CHAMP-03: спортивные круги — UI only; API codes unchanged. */
export const ROUND_KIND_LABELS: Record<string, string> = {
  qualification: "Квалификация",
  lcq: "Последний шанс",
  quarterfinal: "Четвертьфинал",
  semifinal: "Полуфинал",
  final: "Финал",
};

export const ROLE_LABELS_UI: Record<string, string> = {
  organizer: "Организатор",
  judge: "Судья",
  support: "Помощник",
  participant: "Участник",
  spectator: "Зритель",
  admin: "Администратор",
};

export const PHASE_LABELS_UI: Record<string, string> = {
  prep: "Подготовка",
  day: "Проведение",
  wrap: "Итоги",
  after: "Итоги",
};

export const PROTOCOL_STATUS_LABELS: Record<string, string> = {
  draft: "Черновик",
  verified: "Проверен",
  published: "Опубликован",
  rejected: "Отклонён",
};

export const PROTOCOL_KIND_LABELS: Record<string, string> = {
  judge_sheet: "Лист судьи",
  chief_protocol: "Протокол главного судьи",
  photo_result: "Фото табло",
  other: "Другое",
};

export const DOCUMENT_KIND_LABELS: Record<string, string> = {
  bulletin: "Бюллетень",
  protocol: "Протокол",
  schedule: "Расписание",
  rules: "Правила",
  start_list: "Стартовый список",
  other: "Другое",
};

export function labelOf(map: Record<string, string>, value: string | null | undefined): string {
  if (!value) return "—";
  return map[value] ?? value;
}

const OPEN_CATEGORY_LABELS: Record<string, string> = {
  open_men: "Мужчины, открытая категория",
  open_women: "Женщины, открытая категория",
  open: "Открытая категория",
};

/** Человекочитаемое название категории без технических кодов API. */
export const DISCIPLINE_LABELS: Record<string, string> = {
  wakesurf_boat: "Вейксерф",
  wakeboard_boat: "Вейкборд",
  wakeskate: "Вейкскейт",
  cable: "Канат",
};

export function disciplineDisplayLabel(code: string | null | undefined): string {
  if (!code) return "—";
  const key = code.toLowerCase().replace(/[\s-]+/g, "_");
  return DISCIPLINE_LABELS[key] ?? code.replace(/_/g, " ");
}

export function categoryDisplayLabel(category: {
  code?: string | null;
  title?: string | null;
  discipline?: string | null;
}): string {
  const code = (category.code ?? "").toLowerCase().replace(/[\s-]+/g, "_");
  if (OPEN_CATEGORY_LABELS[code]) return OPEN_CATEGORY_LABELS[code];
  if (/^open[_-]?m(en)?$/.test(code)) return OPEN_CATEGORY_LABELS.open_men;
  if (/^open[_-]?w(omen)?$/.test(code)) return OPEN_CATEGORY_LABELS.open_women;
  if (/^open[\s_-]?men$/i.test(category.title ?? "") || /^open men$/i.test(category.title ?? "")) {
    return OPEN_CATEGORY_LABELS.open_men;
  }
  if (/^open[\s_-]?women$/i.test(category.title ?? "") || /^open women$/i.test(category.title ?? "")) {
    return OPEN_CATEGORY_LABELS.open_women;
  }
  const title = category.title?.trim();
  if (title) return title;
  return "—";
}
