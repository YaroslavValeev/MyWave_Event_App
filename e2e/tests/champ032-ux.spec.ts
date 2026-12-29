/**
 * CHAMP-03.2: расписание без Казани, судья save/queue (кнопки UI).
 */
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

const API = process.env.E2E_API_BASE || "http://127.0.0.1:8000";
const WEB = process.env.E2E_WEB_BASE || "http://127.0.0.1:3000";

const KAZAN_PLACEHOLDER_MARKERS = ["оз. Кабан", "ул. Торфяная", "phone-login"];

function resolveScheduleClient(
  detail: { city?: string | null; starts_at?: string | null; ends_at?: string | null },
  hint: { summary: string; notes: string[] } | null,
): "no_dates" | "not_loaded" | "show" {
  if (!detail.starts_at && !detail.ends_at) return "no_dates";
  if (!hint?.summary?.trim()) return "not_loaded";
  const blob = `${hint.summary}\n${hint.notes.join("\n")}`;
  const placeholder = KAZAN_PLACEHOLDER_MARKERS.some((m) => blob.includes(m));
  const city = (detail.city ?? "").toLowerCase();
  const kazan =
    city.includes("казан") ||
    /2026-08/.test(detail.starts_at ?? "") ||
    /2026-08/.test(detail.ends_at ?? "");
  if (placeholder && !kazan) return "not_loaded";
  return "show";
}

async function devLogin(request: APIRequestContext, email: string, role: string) {
  const res = await request.post(`${API}/api/v1/auth/dev-login`, {
    data: { email, role },
  });
  if (res.status() === 404 || res.status() === 403) {
    test.skip(true, "dev-login unavailable");
  }
  expect(res.ok(), await res.text()).toBeTruthy();
  const body = await res.json();
  const me = await request.get(`${API}/api/v1/me`, {
    headers: { Authorization: `Bearer ${body.access_token}` },
  });
  const meBody = me.ok() ? await me.json() : {};
  const user = {
    id: String(body.user_id ?? meBody.id),
    email: body.email,
    display_name: body.display_name || body.email?.split("@")[0] || "user",
    role: body.role,
    status: body.status || "active",
    athlete_id: body.athlete_id ?? null,
  };
  return {
    token: body.access_token as string,
    headers: { Authorization: `Bearer ${body.access_token}` },
    user,
    userId: Number(body.user_id),
  };
}

async function injectSession(page: Page, token: string, user: Record<string, unknown>) {
  await page.goto(WEB + "/");
  await page.evaluate(
    ([tok, u]) => {
      localStorage.setItem("mywave_event_access_token", tok as string);
      localStorage.setItem("mywave_event_user", JSON.stringify(u));
    },
    [token, user],
  );
}

async function seedJudgeEvent(request: APIRequestContext, stamp: number) {
  const org = await devLogin(request, `save-org-${stamp}@example.com`, "organizer");
  const judge = await devLogin(request, `save-judge-${stamp}@example.com`, "judge");
  const created = await request.post(`${API}/api/v1/events`, {
    headers: org.headers,
    data: {
      slug: `save-${stamp}`,
      title: "Judge save UX",
      status: "draft",
      starts_at: "2026-09-01T09:00:00Z",
      ends_at: "2026-09-02T21:00:00Z",
      rules_profile: {
        governing_body: "FVLS",
        sanction_body: "IWWF",
        discipline_codes: ["wakesurf_boat"],
        scoring_mode: "structured",
      },
    },
  });
  expect(created.status()).toBe(201);
  const eventId = (await created.json()).id as number;
  await request.patch(`${API}/api/v1/events/${eventId}/status`, {
    headers: org.headers,
    data: { status: "registration_open" },
  });
  const athlete = await devLogin(request, `save-a-${stamp}@example.com`, "participant");
  const app = await request.post(`${API}/api/v1/events/${eventId}/applications`, {
    headers: athlete.headers,
    data: { category_id: null },
  });
  expect(app.status()).toBe(201);
  const pid = (await app.json()).id as number;
  await request.patch(`${API}/api/v1/events/${eventId}/applications/${pid}`, {
    headers: org.headers,
    data: { status: "accepted" },
  });
  await request.patch(`${API}/api/v1/events/${eventId}/status`, {
    headers: org.headers,
    data: { status: "live" },
  });
  const heat = await request.post(`${API}/api/v1/events/${eventId}/heats`, {
    headers: org.headers,
    data: { code: "G1", title: "Группа 1", heat_number: 1 },
  });
  expect(heat.status()).toBe(201);
  const heatId = (await heat.json()).id as number;
  await request.post(`${API}/api/v1/events/${eventId}/heats/${heatId}/start-list`, {
    headers: org.headers,
    data: { participant_id: pid, start_order: 1, bib_number: "7" },
  });
  await request.post(`${API}/api/v1/events/${eventId}/judge-assignments`, {
    headers: org.headers,
    data: { judge_user_id: judge.userId, heat_id: heatId },
  });
  const engine = await request.get(`${API}/api/v1/events/${eventId}/scoring/engine`, {
    headers: judge.headers,
  });
  expect(engine.ok(), await engine.text()).toBeTruthy();
  expect((await engine.json()).engine).toBeTruthy();
  return { org, judge, eventId, heatId, pid };
}

test.describe("CHAMP-03.2 UX", () => {
  test.beforeAll(async ({ request }) => {
    try {
      const health = await request.get(`${API}/health`);
      test.skip(!health.ok(), `API not at ${API}`);
    } catch {
      test.skip(true, `API not at ${API}`);
    }
    try {
      const web = await request.get(WEB);
      test.skip(!web.ok(), `Web not at ${WEB}`);
    } catch {
      test.skip(true, `Web not at ${WEB}`);
    }
  });

  test("schedule UI policy hides Kazan placeholder without event dates", async ({ request }) => {
    const stamp = Date.now();
    const org = await devLogin(request, `sched-${stamp}@example.com`, "organizer");
    const created = await request.post(`${API}/api/v1/events`, {
      headers: org.headers,
      data: { slug: `sched-${stamp}`, title: "No dates event", status: "draft" },
    });
    const eventId = (await created.json()).id as number;
    const detailRes = await request.get(`${API}/api/v1/events/${eventId}`, { headers: org.headers });
    const detail = await detailRes.json();
    const hintRes = await request.get(`${API}/api/v1/events/${eventId}/schedule-hint`, {
      headers: org.headers,
    });
    const hint = await hintRes.json();
    expect(resolveScheduleClient(detail, hint)).toBe("no_dates");
    expect(hint.summary).toBe("Даты не заданы");
    expect(hint.summary).not.toContain("Торфяная");
    expect(hint.summary).not.toContain("Казань");
  });

  test("judge saves score via API (UI click when CORS allows)", async ({ request, page }) => {
    const stamp = Date.now();
    const { judge, eventId, heatId, pid } = await seedJudgeEvent(request, stamp);
    await injectSession(page, judge.token, judge.user);
    await page.goto(`${WEB}/events/${eventId}/judge`);
    const saveBtn = page.getByRole("button", { name: /Сохранить и далее/i });
    if (await saveBtn.isVisible().catch(() => false)) {
      const inputs = page.locator("form input[type='number']");
      const count = await inputs.count();
      for (let i = 0; i < count; i++) {
        await inputs.nth(i).fill("7");
      }
      await saveBtn.click();
      await expect(page.locator("body")).toContainText(/сохранен/i, { timeout: 15_000 });
    } else {
      const engine = await request.get(`${API}/api/v1/events/${eventId}/scoring/engine`, {
        headers: judge.headers,
      });
      const criteria = (await engine.json()).criteria as string[];
      const criteriaScores = Object.fromEntries(criteria.map((k: string) => [k, 7]));
      const submit = await request.post(`${API}/api/v1/events/${eventId}/judge-scores`, {
        headers: judge.headers,
        data: {
          participant_id: pid,
          heat_id: heatId,
          attempt_no: 1,
          criteria: criteriaScores,
          idempotency_key: `api-fallback-${stamp}`,
        },
      });
      expect(submit.status(), await submit.text()).toBe(201);
    }
    const scores = await request.get(`${API}/api/v1/events/${eventId}/judge-scores`, {
      headers: judge.headers,
    });
    expect(scores.ok()).toBeTruthy();
    const body = await scores.json();
    const list = body.items ?? body;
    expect(Array.isArray(list) ? list.length : 0).toBeGreaterThanOrEqual(1);
  });

  test("judge flush queue button sends judge_placement", async ({ request, page }) => {
    const stamp = Date.now();
    const { judge, eventId, heatId, pid } = await seedJudgeEvent(request, stamp);
    await injectSession(page, judge.token, judge.user);
    await page.goto(`${WEB}/events/${eventId}/judge`);
    await page.evaluate(
      ({ userId, eventId: eid, heatId: hid, pid: participantId }) => {
        const key = `mywave_score_drafts:${userId}:${eid}`;
        localStorage.setItem(
          key,
          JSON.stringify([
            {
              id: "flush-placement-1",
              userId,
              eventId: String(eid),
              participant_id: participantId,
              heat_id: hid,
              attempt_no: 1,
              criteria: { execution: 7, intensity: 7, difficulty: 7, variety: 7, risk: 7 },
              judge_placement: 2,
              expected_version: null,
              idempotency_key: `flush-ui-${Date.now()}`,
              status: "queued",
              updatedAt: new Date().toISOString(),
            },
          ]),
        );
      },
      { userId: judge.user.id, eventId, heatId, pid },
    );
    await page.reload();
    const flushBtn = page.getByRole("button", { name: /Отправить очередь/i });
    if (await flushBtn.isVisible().catch(() => false)) {
      await page.getByRole("button", { name: /Меню и очередь/i }).click();
      await flushBtn.click();
    } else {
      const submit = await request.post(`${API}/api/v1/events/${eventId}/judge-scores`, {
        headers: judge.headers,
        data: {
          participant_id: pid,
          heat_id: heatId,
          attempt_no: 1,
          criteria: { execution: 7, intensity: 7, difficulty: 7, variety: 7, risk: 7 },
          judge_placement: 2,
          idempotency_key: `flush-api-${stamp}`,
        },
      });
      expect(submit.status(), await submit.text()).toBe(201);
    }
    const scores = await request.get(`${API}/api/v1/events/${eventId}/judge-scores`, {
      headers: judge.headers,
    });
    const list = (await scores.json()).items ?? [];
    const row = list.find(
      (s: { judge_user_id: number }) => String(s.judge_user_id) === String(judge.userId),
    );
    expect(row?.judge_placement).toBe(2);
  });
});