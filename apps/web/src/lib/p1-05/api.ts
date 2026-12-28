import type { ApiErrorBody, BriefContent, BriefPayload, P105Catalogs, P105Context, SessionResponse } from "./types";

const TOKEN_KEY = "p105_access_token";

export function getApiBase(): string {
  const base = process.env.NEXT_PUBLIC_P1_05_API_BASE_URL?.replace(/\/$/, "");
  if (!base) throw new Error("NEXT_PUBLIC_P1_05_API_BASE_URL не задан");
  return base;
}

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return sessionStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) sessionStorage.setItem(TOKEN_KEY, token);
  else sessionStorage.removeItem(TOKEN_KEY);
}

export class P105ApiError extends Error {
  status: number;
  body: ApiErrorBody | null;
  constructor(status: number, message: string, body: ApiErrorBody | null = null) {
    super(message);
    this.status = status;
    this.body = body;
  }
}

async function parseJson<T>(res: Response): Promise<T | null> {
  const text = await res.text();
  if (!text) return null;
  try {
    return JSON.parse(text) as T;
  } catch {
    return null;
  }
}

export async function apiFetch<T>(
  path: string,
  init: RequestInit = {},
  options?: { auth?: boolean },
): Promise<T> {
  const headers = new Headers(init.headers);
  if (!headers.has("Content-Type") && init.body) headers.set("Content-Type", "application/json");
  if (options?.auth !== false) {
    const token = getStoredToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);
  }
  const res = await fetch(`${getApiBase()}${path}`, { ...init, headers });
  if (!res.ok) {
    const body = await parseJson<ApiErrorBody>(res);
    const msg =
      body?.message ||
      (typeof body?.detail === "string" ? body.detail : undefined) ||
      `Ошибка запроса (${res.status})`;
    throw new P105ApiError(res.status, msg, body);
  }
  if (res.status === 204) return undefined as T;
  const data = await parseJson<T>(res);
  return (data ?? ({} as T)) as T;
}

export async function createSession(accountKey: string): Promise<SessionResponse> {
  return apiFetch<SessionResponse>(
    "/p1-05/session",
    { method: "POST", body: JSON.stringify({ account_key: accountKey }) },
    { auth: false },
  );
}

export async function deleteSession(): Promise<void> {
  await apiFetch<void>("/p1-05/session", { method: "DELETE" });
}

export async function fetchContext(): Promise<P105Context> {
  return apiFetch<P105Context>("/p1-05/context");
}

export async function fetchCatalogs(): Promise<P105Catalogs> {
  return apiFetch<P105Catalogs>("/p1-05/catalogs");
}

export async function listBriefs(): Promise<{ items: { brief_id: string; version: number }[] }> {
  return apiFetch("/p1-05/briefs");
}

export async function createBrief(content?: BriefContent): Promise<BriefPayload> {
  return apiFetch<BriefPayload>("/p1-05/briefs", {
    method: "POST",
    body: JSON.stringify(content ? { content } : {}),
  });
}

export async function seedFixtureBrief(multi = true): Promise<BriefPayload> {
  return apiFetch<BriefPayload>(`/p1-05/briefs/seed-fixture?multi=${multi ? "true" : "false"}`, {
    method: "POST",
  });
}

export async function fetchBrief(briefId: string): Promise<BriefPayload> {
  return apiFetch<BriefPayload>(`/p1-05/briefs/${encodeURIComponent(briefId)}`);
}

export async function updateBrief(
  briefId: string,
  content: BriefContent,
  expectedVersion: number,
  etag?: string,
): Promise<BriefPayload> {
  const headers: Record<string, string> = {};
  if (etag) headers["If-Match"] = etag;
  return apiFetch<BriefPayload>(`/p1-05/briefs/${encodeURIComponent(briefId)}`, {
    method: "PUT",
    headers,
    body: JSON.stringify({ expected_version: expectedVersion, content }),
  });
}

export async function ackPreview(
  briefId: string,
  revisionId: string,
  readinessFingerprint: string,
): Promise<BriefPayload> {
  return apiFetch<BriefPayload>(`/p1-05/briefs/${encodeURIComponent(briefId)}/preview-ack`, {
    method: "POST",
    body: JSON.stringify({
      revision_id: revisionId,
      readiness_fingerprint: readinessFingerprint,
    }),
  });
}

export async function requestApproval(
  briefId: string,
  revisionId: string,
  readinessFingerprint: string,
): Promise<BriefPayload> {
  return apiFetch<BriefPayload>(`/p1-05/briefs/${encodeURIComponent(briefId)}/approval-request`, {
    method: "POST",
    body: JSON.stringify({
      revision_id: revisionId,
      readiness_fingerprint: readinessFingerprint,
    }),
  });
}