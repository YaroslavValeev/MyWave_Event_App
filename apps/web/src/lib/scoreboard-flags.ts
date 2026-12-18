/** DNS/DNF helpers for live scoreboard polish. */

const RUN_FLAG_LABELS: Record<string, string> = {
  dns: "Не стартовал",
  dnf: "Не финишировал",
};

export type ScoreboardFlagEntry = {
  run_flag?: string | null;
  place?: number | null;
  score?: number | string | null;
  display_name?: string;
  result_id?: number | string;
  official?: boolean;
};

export function normalizeRunFlag(flag: string | null | undefined): string | null {
  if (!flag) return null;
  return flag.trim().toLowerCase();
}

export function runFlagLabel(flag: string | null | undefined): string {
  const key = normalizeRunFlag(flag);
  if (!key) return "";
  return RUN_FLAG_LABELS[key] ?? flag!.toUpperCase();
}

export function runFlagTone(flag: string | null | undefined): "dns" | "dnf" | "other" | null {
  const key = normalizeRunFlag(flag);
  if (key === "dns") return "dns";
  if (key === "dnf") return "dnf";
  if (key) return "other";
  return null;
}

/** Scored rows first, then DNF, then DNS, then other flags. */
export function sortScoreboardEntries<T extends ScoreboardFlagEntry>(entries: T[]): T[] {
  const rank = (flag: string | null | undefined): number => {
    const key = normalizeRunFlag(flag);
    if (!key) return 0;
    if (key === "dnf") return 1;
    if (key === "dns") return 2;
    return 3;
  };
  return [...entries].sort((a, b) => {
    const ra = rank(a.run_flag);
    const rb = rank(b.run_flag);
    if (ra !== rb) return ra - rb;
    const pa = a.place ?? Number.POSITIVE_INFINITY;
    const pb = b.place ?? Number.POSITIVE_INFINITY;
    if (pa !== pb) return pa - pb;
    return String(a.display_name ?? "").localeCompare(String(b.display_name ?? ""), "ru");
  });
}

export function countRunFlags(entries: ScoreboardFlagEntry[]): { dns: number; dnf: number } {
  let dns = 0;
  let dnf = 0;
  for (const entry of entries) {
    const tone = runFlagTone(entry.run_flag);
    if (tone === "dns") dns += 1;
    if (tone === "dnf") dnf += 1;
  }
  return { dns, dnf };
}
