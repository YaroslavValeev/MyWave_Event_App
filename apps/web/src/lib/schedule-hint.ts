import type { EventDetail, ScheduleHint } from "@/lib/api";

/** Маркеры захардкоженного seed-расписания Казани в API (до per-event hint). */
const PLACEHOLDER_MARKERS = [
  "оз. Кабан",
  "ул. Торфяная",
  "11–12.08.2026",
  "phone-login",
  "ЧП России",
];

export function isPlaceholderScheduleHint(hint: ScheduleHint): boolean {
  const blob = `${hint.summary}\n${hint.notes.join("\n")}`;
  return PLACEHOLDER_MARKERS.some((m) => blob.includes(m));
}

function eventMatchesKazanPlaceholder(detail: Pick<EventDetail, "city" | "starts_at" | "ends_at">): boolean {
  const city = (detail.city ?? "").toLowerCase();
  if (city.includes("казан")) return true;
  const start = detail.starts_at ?? "";
  const end = detail.ends_at ?? "";
  return /2026-08/.test(start) || /2026-08/.test(end);
}

export type ScheduleSection =
  | { kind: "no_dates" }
  | { kind: "not_loaded" }
  | { kind: "show"; hint: ScheduleHint };

/** Решает, можно ли показывать текст schedule-hint для карточки события. */
export function resolveScheduleSection(
  detail: Pick<EventDetail, "city" | "starts_at" | "ends_at">,
  hint: ScheduleHint | null,
): ScheduleSection {
  if (!detail.starts_at && !detail.ends_at) {
    return { kind: "no_dates" };
  }
  if (!hint?.summary?.trim()) {
    return { kind: "not_loaded" };
  }
  if (isPlaceholderScheduleHint(hint) && !eventMatchesKazanPlaceholder(detail)) {
    return { kind: "not_loaded" };
  }
  return { kind: "show", hint };
}