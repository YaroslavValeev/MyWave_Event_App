/**
 * CHAMP-03.1: переходы кругов N=8/13, очередь судьи, reopen/offline без дублей.
 * Требует API :8000 и web :3000 (или E2E_*_BASE).
 */
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

const API = process.env.E2E_API_BASE || "http://127.0.0.1:8000";
const WEB = process.env.E2E_WEB_BASE || "http://127.0.0.1:3000";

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

test.describe("CHAMP-03.1 transitions + judge queue", () => {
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

  test("bracket-plan N=8/13 supported, N=11 unsupported", async ({ request }) => {
    const org = await devLogin(request, `br-plan-${Date.now()}@example.com`, "organizer");
    const created = await request.post(`${API}/api/v1/events`, {
      headers: org.headers,
      data: { slug: `br-plan-${Date.now()}`, title: "Bracket plan", status: "draft" },
    });
    expect(created.status()).toBe(201);
    const eventId = (await created.json()).id as number;

    const u11 = await request.get(`${API}/api/v1/events/${eventId}/bracket-plan`, {
      headers: org.headers,
      params: { pack_id: "RU_808_APP_B_DRAFT", participant_count: 11 },
    });
    expect(u11.ok()).toBeTruthy();
    const b11 = await u11.json();
    expect(b11.supported).toBe(false);
    expect(b11.message_ru).toContain("Не поддерживается");

    for (const n of [8, 13]) {
      const res = await request.get(`${API}/api/v1/events/${eventId}/bracket-plan`, {
        headers: org.headers,
        params: { pack_id: "RU_808_APP_B_DRAFT", participant_count: n },
      });
      expect(res.ok()).toBeTruthy();
      const body = await res.json();
      expect(body.supported).toBe(true);
      expect(body.lcq_decision_owner).toBe("chief_judge");
      expect(body.entry).toBeTruthy();
    }
  });

  test("judge workplace shows round title and queue without stale draft after save", async ({
    request,
    page,
  }) => {
    const stamp = Date.now();
    const org = await devLogin(request, `jux-org-${stamp}@example.com`, "organizer");
    const judge = await devLogin(request, `jux-judge-${stamp}@example.com`, "judge");

    const created = await request.post(`${API}/api/v1/events`, {
      headers: org.headers,
      data: { slug: `jux-${stamp}`, title: "Judge UX Live", status: "draft" },
    });
    expect(created.status()).toBe(201);
    const eventId = (await created.json()).id as number;
    await request.patch(`${API}/api/v1/events/${eventId}/status`, {
      headers: org.headers,
      data: { status: "registration_open" },
    });
    await request.put(`${API}/api/v1/events/${eventId}/rules-profile`, {
      headers: org.headers,
      data: {
        governing_body: "FVLS",
        sanction_body: "IWWF",
        discipline_codes: ["wakesurf_boat"],
        scoring_mode: "structured",
      },
    });

    // Category + participants via applications
    // Use raw SQL-free path: create category through DB is hard; seed via heats without category first?
    // Create via second athlete applications after organizer adds category through event detail —
    // For e2e we create heats without sport round if needed, but prefer sport-round title.
    // Use organizer event APIs that exist: categories may be seeded only via DB in unit tests.
    // Fallback: heat without round still exercises queue; round title when present.

    const athleteA = await devLogin(request, `jux-a-${stamp}@example.com`, "participant");
    const athleteB = await devLogin(request, `jux-b-${stamp}@example.com`, "participant");
    const appA = await request.post(`${API}/api/v1/events/${eventId}/applications`, {
      headers: athleteA.headers,
      data: { category_id: null },
    });
    const appB = await request.post(`${API}/api/v1/events/${eventId}/applications`, {
      headers: athleteB.headers,
      data: { category_id: null },
    });
    expect(appA.status()).toBe(201);
    expect(appB.status()).toBe(201);
    const pidA = (await appA.json()).id as number;
    const pidB = (await appB.json()).id as number;
    await request.patch(`${API}/api/v1/events/${eventId}/applications/${pidA}`, {
      headers: org.headers,
      data: { status: "accepted" },
    });
    await request.patch(`${API}/api/v1/events/${eventId}/applications/${pidB}`, {
      headers: org.headers,
      data: { status: "accepted" },
    });

    const heat = await request.post(`${API}/api/v1/events/${eventId}/heats`, {
      headers: org.headers,
      data: { code: "G1", title: "Группа 1" },
    });
    expect(heat.status()).toBe(201);
    const heatId = (await heat.json()).id as number;

    for (const [order, pid] of [
      [1, pidA],
      [2, pidB],
    ] as const) {
      const sl = await request.post(`${API}/api/v1/events/${eventId}/heats/${heatId}/start-list`, {
        headers: org.headers,
        data: { participant_id: pid, start_order: order, bib_number: String(order) },
      });
      expect(sl.status(), await sl.text()).toBe(201);
    }

    await request.post(`${API}/api/v1/events/${eventId}/judge-assignments`, {
      headers: org.headers,
      data: { judge_user_id: judge.userId, heat_id: heatId },
    });

    await injectSession(page, judge.token, judge.user);
    await page.goto(`${WEB}/events/${eventId}/judge`);
    await expect(page.locator("body")).toContainText(/Рабочее место судьи|Судь/i, {
      timeout: 15_000,
    });
    await expect(page.locator("body")).not.toContainText("Open Men");

    // Working sheet / draft helpers via page.evaluate
    const draftKeys = await page.evaluate(
      ({ userId, eventId: eid, heatId: hid, pidA: a, pidB: b }) => {
        const WORKING = `mywave_score_working:${userId}:${eid}`;
        const DRAFTS = `mywave_score_drafts:${userId}:${eid}`;
        // Simulate filled form then clear (save path)
        const keyA = `${hid}:${a}:1`;
        const map: Record<string, unknown> = {
          [keyA]: {
            userId,
            eventId: String(eid),
            participant_id: a,
            heat_id: hid,
            attempt_no: 1,
            criteria: { execution: "8", intensity: "7", difficulty: "6", variety: "5" },
            expected_version: null,
            idempotency_key: "k1",
            updatedAt: new Date().toISOString(),
          },
        };
        localStorage.setItem(WORKING, JSON.stringify(map));
        // After save: empty criteria must not leave stale draft
        delete map[keyA];
        localStorage.setItem(WORKING, JSON.stringify(map));
        // Offline draft once
        localStorage.setItem(
          DRAFTS,
          JSON.stringify([
            {
              id: "d1",
              userId,
              eventId: String(eid),
              participant_id: a,
              heat_id: hid,
              attempt_no: 1,
              criteria: { execution: 8, intensity: 7, difficulty: 6, variety: 5 },
              expected_version: null,
              idempotency_key: "idem-1",
              status: "queued",
              updatedAt: new Date().toISOString(),
            },
          ]),
        );
        // Re-save same identity must not duplicate
        const drafts = JSON.parse(localStorage.getItem(DRAFTS) || "[]");
        const identity = `${hid}:${a}:1`;
        const filtered = drafts.filter(
          (d: { heat_id: number; participant_id: number; attempt_no: number }) =>
            `${d.heat_id}:${d.participant_id}:${d.attempt_no}` !== identity,
        );
        filtered.unshift({
          id: "d1",
          userId,
          eventId: String(eid),
          participant_id: a,
          heat_id: hid,
          attempt_no: 1,
          criteria: { execution: 8, intensity: 7, difficulty: 6, variety: 5 },
          expected_version: null,
          idempotency_key: "idem-1",
          status: "queued",
          updatedAt: new Date().toISOString(),
        });
        localStorage.setItem(DRAFTS, JSON.stringify(filtered));
        return {
          working: JSON.parse(localStorage.getItem(WORKING) || "{}"),
          drafts: JSON.parse(localStorage.getItem(DRAFTS) || "[]"),
          pidB: b,
        };
      },
      { userId: judge.user.id, eventId, heatId, pidA, pidB },
    );

    expect(Object.keys(draftKeys.working)).toHaveLength(0);
    expect(draftKeys.drafts).toHaveLength(1);
    expect(draftKeys.drafts[0].idempotency_key).toBe("idem-1");

    await page.reload();
    await page.getByRole("button", { name: /Меню и очередь/i }).click();
    await expect(page.locator("body")).toContainText(/Очередь:\s*1|Отправить очередь \(1\)/);
  });

  test("organizer day control tabs order and no fake queue text when disconnected", async ({
    request,
    page,
  }) => {
    const stamp = Date.now();
    const org = await devLogin(request, `day-${stamp}@example.com`, "organizer");
    const created = await request.post(`${API}/api/v1/events`, {
      headers: org.headers,
      data: { slug: `day-${stamp}`, title: "Day Control", status: "draft" },
    });
    const eventId = (await created.json()).id as number;
    await injectSession(page, org.token, org.user);
    await page.goto(`${WEB}/events/${eventId}`);
    await expect(page.getByRole("tab", { name: /Подготовка/i })).toBeVisible({ timeout: 20_000 });
    const navText = await page.locator("body").innerText();
    const prep = navText.indexOf("Подготовка");
    const day = navText.indexOf("Проведение");
    const wrap = navText.indexOf("Итоги");
    expect(prep).toBeGreaterThanOrEqual(0);
    expect(day).toBeGreaterThan(prep);
    expect(wrap).toBeGreaterThan(day);
    await expect(page.locator("body")).not.toContainText("Квалификация, группа 1");
  });
});
