const MONTHS = [
  "января",
  "февраля",
  "марта",
  "апреля",
  "мая",
  "июня",
  "июля",
  "августа",
  "сентября",
  "октября",
  "ноября",
  "декабря",
] as const;

const WEEKDAYS = [
  "воскресенье",
  "понедельник",
  "вторник",
  "среда",
  "четверг",
  "пятница",
  "суббота",
] as const;

export function isoToRu(iso: string): string {
  if (!iso) return "";
  if (!/^\d{4}-\d{2}-\d{2}$/.test(iso)) return iso;
  const [y, m, d] = iso.split("-");
  return `${d}.${m}.${y}`;
}

/** ДД.ММ.ГГГГ → ISO date or original if invalid */
export function ruToIso(value: string): string {
  const v = String(value || "").trim();
  if (!v) return "";
  const m = v.match(/^(\d{1,2})[./](\d{1,2})[./](\d{4})$/);
  if (!m) return v;
  const d = +m[1];
  const mo = +m[2];
  const y = +m[3];
  const dt = new Date(y, mo - 1, d);
  if (dt.getFullYear() !== y || dt.getMonth() !== mo - 1 || dt.getDate() !== d) return v;
  return `${y}-${String(mo).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
}

export function normTime(value: string): string {
  const v = String(value || "").trim();
  const m = v.match(/^(\d{1,2})[:.](\d{2})$/);
  if (!m) return v;
  if (+m[1] > 23 || +m[2] > 59) return v;
  return `${String(+m[1]).padStart(2, "0")}:${m[2]}`;
}

export function validIsoDate(iso: string): boolean {
  return /^\d{4}-\d{2}-\d{2}$/.test(iso || "");
}

/** Год в тексте ровно один раз: «1 июня 2027 года» */
export function fmtDateFull(iso: string): string {
  if (!validIsoDate(iso)) return "";
  const [y, m, d] = iso.split("-").map((x) => +x);
  return `${d} ${MONTHS[m - 1]} ${y} года`;
}

export function fmtDateWeekday(iso: string): string {
  if (!validIsoDate(iso)) return "";
  const p = iso.split("-").map((x) => +x);
  const dt = new Date(p[0], p[1] - 1, p[2]);
  return `${fmtDateFull(iso)}, ${WEEKDAYS[dt.getDay()]}`;
}

export function fmtDateTime(iso: string, time: string): string {
  const d = fmtDateFull(iso);
  return d ? `${d}${time ? `, ${time}` : ""}` : "";
}

export function fmtRange(startDate: string, endDate: string): string {
  if (!validIsoDate(startDate) || !validIsoDate(endDate)) return "";
  if (startDate === endDate) return fmtDateFull(startDate);
  const a = startDate.split("-");
  const b = endDate.split("-");
  if (a[0] === b[0] && a[1] === b[1]) {
    return `${+a[2]}–${+b[2]} ${MONTHS[+a[1] - 1]} ${a[0]} года`;
  }
  if (a[0] === b[0]) {
    return `${+a[2]} ${MONTHS[+a[1] - 1]} — ${+b[2]} ${MONTHS[+b[1] - 1]} ${a[0]} года`;
  }
  return `${fmtDateFull(startDate)} — ${fmtDateFull(endDate)}`;
}

export function splitIsoDateTime(iso: string | null | undefined): { date: string; time: string } {
  if (!iso) return { date: "", time: "" };
  const date = iso.slice(0, 10);
  const time = iso.length >= 16 ? iso.slice(11, 16) : "";
  return { date: validIsoDate(date) ? date : "", time };
}

export function combineIsoDateTime(date: string, time: string): string {
  if (!validIsoDate(date)) return "";
  const t = normTime(time);
  if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(t)) return `${date}T00:00:00`;
  return `${date}T${t}:00`;
}