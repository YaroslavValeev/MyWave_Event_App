/** Local offline queue for judge score sheets (SCORE-13C / CHAMP-01).
 * Never auto-publishes results. Queue is isolated by judge user + event.
 */

export type LocalScoreDraft = {
  id: string;
  userId: string;
  eventId: string;
  participant_id: number;
  heat_id: number | null;
  attempt_no: number;
  criteria: Record<string, number>;
  judge_placement?: number | null;
  notes?: string;
  expected_version: number | null;
  idempotency_key: string;
  status: "queued" | "conflict" | "blocked";
  lastError?: string;
  updatedAt: string;
};

export type WorkingScoreSheet = {
  userId: string;
  eventId: string;
  participant_id: number;
  heat_id: number | null;
  attempt_no: number;
  criteria: Record<string, string>;
  judge_placement?: string;
  notes?: string;
  expected_version: number | null;
  idempotency_key: string;
  updatedAt: string;
};

const STORAGE_PREFIX = "mywave_score_drafts:";
const WORKING_PREFIX = "mywave_score_working:";

export function scoreIdentityKey(input: {
  heat_id: number | null;
  participant_id: number;
  attempt_no: number;
}): string {
  return `${input.heat_id ?? "none"}:${input.participant_id}:${input.attempt_no}`;
}

function storageKey(userId: string, eventId: number | string): string {
  return `${STORAGE_PREFIX}${userId}:${eventId}`;
}

function legacyStorageKey(eventId: number | string): string {
  return `${STORAGE_PREFIX}${eventId}`;
}

function workingStorageKey(userId: string, eventId: number | string): string {
  return `${WORKING_PREFIX}${userId}:${eventId}`;
}

function readJsonArray(key: string): unknown[] {
  try {
    const value = JSON.parse(localStorage.getItem(key) ?? "[]");
    return Array.isArray(value) ? value : [];
  } catch {
    return [];
  }
}

function migrateLegacyDrafts(userId: string, eventId: number | string): void {
  if (typeof window === "undefined") return;
  const legacyKey = legacyStorageKey(eventId);
  const raw = localStorage.getItem(legacyKey);
  if (!raw) return;
  const current = readJsonArray(storageKey(userId, eventId)) as LocalScoreDraft[];
  const legacy = readJsonArray(legacyKey) as Array<Partial<LocalScoreDraft>>;
  const migrated = legacy.map((item) => ({
    ...(item as LocalScoreDraft),
    userId,
    eventId: String(eventId),
    status: item.status === "conflict" ? "conflict" : "queued",
  })) as LocalScoreDraft[];
  const merged = [...migrated, ...current];
  const unique = new Map<string, LocalScoreDraft>();
  for (const item of merged) {
    unique.set(item.id || scoreIdentityKey(item), item);
  }
  localStorage.setItem(storageKey(userId, eventId), JSON.stringify([...unique.values()]));
  localStorage.removeItem(legacyKey);
}

export function listScoreDrafts(userId: string, eventId: number | string): LocalScoreDraft[] {
  if (typeof window === "undefined" || !userId) return [];
  migrateLegacyDrafts(userId, eventId);
  return readJsonArray(storageKey(userId, eventId)) as LocalScoreDraft[];
}

export function saveScoreDraft(
  userId: string,
  eventId: number | string,
  draft: Omit<LocalScoreDraft, "id" | "userId" | "eventId" | "updatedAt"> & { id?: string },
): LocalScoreDraft {
  const current = listScoreDrafts(userId, eventId);
  const identity = scoreIdentityKey(draft);
  const existing = current.find((item) => scoreIdentityKey(item) === identity);
  const saved: LocalScoreDraft = {
    ...draft,
    id: draft.id ?? existing?.id ?? crypto.randomUUID(),
    userId,
    eventId: String(eventId),
    idempotency_key: existing?.idempotency_key || draft.idempotency_key,
    updatedAt: new Date().toISOString(),
  };
  const next = [
    saved,
    ...current.filter(
      (item) => item.id !== saved.id && scoreIdentityKey(item) !== identity,
    ),
  ];
  localStorage.setItem(storageKey(userId, eventId), JSON.stringify(next));
  return saved;
}

export function removeScoreDraft(userId: string, eventId: number | string, draftId: string): void {
  if (typeof window === "undefined") return;
  const next = listScoreDrafts(userId, eventId).filter((item) => item.id !== draftId);
  localStorage.setItem(storageKey(userId, eventId), JSON.stringify(next));
}

export function markScoreDraftConflict(
  userId: string,
  eventId: number | string,
  draftId: string,
  lastError: string,
): void {
  updateDraftStatus(userId, eventId, draftId, "conflict", lastError);
}

export function markScoreDraftBlocked(
  userId: string,
  eventId: number | string,
  draftId: string,
  lastError: string,
): void {
  updateDraftStatus(userId, eventId, draftId, "blocked", lastError);
}

function updateDraftStatus(
  userId: string,
  eventId: number | string,
  draftId: string,
  status: LocalScoreDraft["status"],
  lastError: string,
): void {
  const current = listScoreDrafts(userId, eventId);
  const next = current.map((item) =>
    item.id === draftId
      ? { ...item, status, lastError, updatedAt: new Date().toISOString() }
      : item,
  );
  localStorage.setItem(storageKey(userId, eventId), JSON.stringify(next));
}

function readWorkingMap(userId: string, eventId: number | string): Record<string, WorkingScoreSheet> {
  try {
    const value = JSON.parse(localStorage.getItem(workingStorageKey(userId, eventId)) ?? "{}");
    return value && typeof value === "object" ? (value as Record<string, WorkingScoreSheet>) : {};
  } catch {
    return {};
  }
}

export function loadWorkingSheet(
  userId: string,
  eventId: number | string,
  identity: { heat_id: number | null; participant_id: number; attempt_no: number },
): WorkingScoreSheet | null {
  if (typeof window === "undefined" || !userId) return null;
  return readWorkingMap(userId, eventId)[scoreIdentityKey(identity)] ?? null;
}

export function saveWorkingSheet(
  userId: string,
  eventId: number | string,
  sheet: Omit<WorkingScoreSheet, "userId" | "eventId" | "updatedAt">,
): WorkingScoreSheet {
  const saved: WorkingScoreSheet = {
    ...sheet,
    userId,
    eventId: String(eventId),
    updatedAt: new Date().toISOString(),
  };
  const current = readWorkingMap(userId, eventId);
  current[scoreIdentityKey(sheet)] = saved;
  localStorage.setItem(workingStorageKey(userId, eventId), JSON.stringify(current));
  return saved;
}

export function clearWorkingSheet(
  userId: string,
  eventId: number | string,
  identity: { heat_id: number | null; participant_id: number; attempt_no: number },
): void {
  if (typeof window === "undefined") return;
  const current = readWorkingMap(userId, eventId);
  delete current[scoreIdentityKey(identity)];
  localStorage.setItem(workingStorageKey(userId, eventId), JSON.stringify(current));
}
