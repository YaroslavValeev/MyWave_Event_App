/** Evidence screenshots CHAMP-03.2 (viewport only). */
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import * as fs from "fs";
import * as path from "path";

const API = process.env.E2E_API_BASE || "http://127.0.0.1:8000";
const WEB = process.env.E2E_WEB_BASE || "http://127.0.0.1:3000";
const ART = "/opt/cursor/artifacts";
const DOC = path.resolve(__dirname, "../../docs/STATUS/champ-03");

async function devLogin(request: APIRequestContext, email: string, role: string) {
  const res = await request.post(`${API}/api/v1/auth/dev-login`, { data: { email, role } });
  if (!res.ok()) test.skip(true, "dev-login unavailable");
  const body = await res.json();
  return {
    token: body.access_token as string,
    headers: { Authorization: `Bearer ${body.access_token}` },
    user: {
      id: String(body.user_id),
      email: body.email,
      display_name: body.email?.split("@")[0] || "user",
      role: body.role,
      status: "active",
      athlete_id: null,
    },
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

async function snap(page: Page, name: string) {
  const file = `champ032-${name}.png`;
  await page.screenshot({ path: path.join(ART, file), fullPage: false });
  fs.mkdirSync(DOC, { recursive: true });
  await page.screenshot({ path: path.join(DOC, file), fullPage: false });
}

async function seedLiveEvent(request: APIRequestContext, stamp: number) {
  const org = await devLogin(request, `shot-org-${stamp}@example.com`, "organizer");
  const created = await request.post(`${API}/api/v1/events`, {
    headers: org.headers,
    data: {
      slug: `shot-${stamp}`,
      title: "CHAMP-03.2 Live",
      status: "registration_open",
      city: null,
    },
  });
  expect(created.ok(), await created.text()).toBeTruthy();
  const eventId = (await created.json()).id as number;

  await request.put(`${API}/api/v1/events/${eventId}/rules-profile`, {
    headers: org.headers,
    data: {
      governing_body: "FVLS",
      sanction_body: "IWWF",
      discipline_codes: ["wakesurf_boat"],
      scoring_mode: "structured",
    },
  });

  // SETUP: категория через POST API (без SQLite).
  const catRes = await request.post(`${API}/api/v1/events/${eventId}/categories`, {
    headers: org.headers,
    data: { code: `ws-${stamp}`, title: "Открытая", discipline: "wakesurf_boat" },
  });
  expect(catRes.ok(), await catRes.text()).toBeTruthy();
  const categoryId = (await catRes.json()).id as number;

  const roundRes = await request.post(`${API}/api/v1/events/${eventId}/sport-rounds`, {
    headers: org.headers,
    data: {
      category_id: categoryId,
      round_kind: "qualification",
      code: "q1",
      title_ru: "Квалификация",
      rules_pack_id: "IWWF_WAKESURF_2026_DRAFT",
      bracket_pack_id: "RU_808_APP_C_DRAFT",
    },
  });
  expect(roundRes.ok(), await roundRes.text()).toBeTruthy();
  const sportRoundId = (await roundRes.json()).id as number;

  const names = ["Артём Волков", "Илья Орлов", "Максим Белов"];
  const pids: number[] = [];
  for (let i = 0; i < names.length; i++) {
    const athlete = await devLogin(request, `shot-a-${stamp}-${i}@example.com`, "participant");
    await request.patch(`${API}/api/v1/me`, {
      headers: athlete.headers,
      data: { display_name: names[i] },
    });
    const app = await request.post(`${API}/api/v1/events/${eventId}/applications`, {
      headers: athlete.headers,
      data: { category_id: categoryId },
    });
    const pid = (await app.json()).id as number;
    await request.patch(`${API}/api/v1/events/${eventId}/applications/${pid}`, {
      headers: org.headers,
      data: { status: "accepted" },
    });
    pids.push(pid);
  }
  await request.patch(`${API}/api/v1/events/${eventId}/status`, {
    headers: org.headers,
    data: { status: "live" },
  });

  const heat = await request.post(`${API}/api/v1/events/${eventId}/heats`, {
    headers: org.headers,
    data: {
      code: "G1",
      title: "Группа 1",
      heat_number: 1,
      category_id: categoryId,
      sport_round_id: sportRoundId,
    },
  });
  expect(heat.ok(), await heat.text()).toBeTruthy();
  const heatId = (await heat.json()).id as number;
  for (let i = 0; i < pids.length; i++) {
    await request.post(`${API}/api/v1/events/${eventId}/heats/${heatId}/start-list`, {
      headers: org.headers,
      data: { participant_id: pids[i], start_order: i + 1, bib_number: String(10 + i) },
    });
  }

  const judge = await devLogin(request, `shot-j-${stamp}@example.com`, "judge");
  await request.post(`${API}/api/v1/events/${eventId}/judge-assignments`, {
    headers: org.headers,
    data: { judge_user_id: judge.userId, heat_id: heatId },
  });

  // SETUP: листы судьи на всю группу, чтобы открыть рейтинг на снимке.
  for (let i = 0; i < pids.length; i++) {
    await request.post(`${API}/api/v1/events/${eventId}/judge-scores`, {
      headers: judge.headers,
      data: {
        participant_id: pids[i],
        heat_id: heatId,
        attempt_no: 1,
        criteria: { execution: 8, intensity: 7.5, difficulty: 8, variety: 7 },
        idempotency_key: `shot-${stamp}-${i}`,
      },
    });
  }

  return { org, judge, eventId, heatId, athleteName: names[0] };
}

const VIEWPORTS = [
  { name: "org-360", w: 360, h: 800, role: "organizer" as const },
  { name: "org-390", w: 390, h: 844, role: "organizer" as const },
  { name: "judge-360", w: 360, h: 800, role: "judge" as const },
  { name: "judge-390", w: 390, h: 844, role: "judge" as const },
  { name: "rank-360", w: 360, h: 800, role: "ranking" as const },
  { name: "rank-390", w: 390, h: 844, role: "ranking" as const },
];

test.describe("CHAMP-03.2 evidence screenshots", () => {
  test.beforeAll(async ({ request }) => {
    const health = await request.get(`${API}/health`);
    test.skip(!health.ok(), "API down");
    fs.mkdirSync(ART, { recursive: true });
  });

  for (const vp of VIEWPORTS) {
    test(`capture ${vp.name}`, async ({ browser, request }) => {
      const stamp = Date.now() + Math.floor(Math.random() * 1000);
      const seeded = await seedLiveEvent(request, stamp);
      const session =
        vp.role === "organizer" ? seeded.org : seeded.judge;
      const url =
        vp.role === "judge"
          ? `${WEB}/events/${seeded.eventId}/judge`
          : vp.role === "ranking"
            ? `${WEB}/events/${seeded.eventId}/judge/ranking`
            : `${WEB}/events/${seeded.eventId}`;

      const context = await browser.newContext({ viewport: { width: vp.w, height: vp.h } });
      const page = await context.newPage();
      await injectSession(page, session.token, session.user);
      await page.goto(url, { waitUntil: "domcontentloaded" });
      if (vp.role === "judge") {
        await expect(page.getByText(seeded.athleteName).first()).toBeVisible({ timeout: 20_000 });
        await expect(page.getByText("Разнообразие").first()).toBeVisible({ timeout: 20_000 });
        await expect(page.locator('[title*="Разнообразие"], [aria-label*="Разнообразие"]').first()).toBeVisible();
        await expect(page.getByRole("button", { name: /Итог .*\/40 · Сохранить и далее/i })).toBeVisible();
        const variety = page.getByText("Разнообразие").first();
        const save = page.getByRole("button", { name: /Сохранить и далее/i });
        const vb = await variety.boundingBox();
        const sb = await save.boundingBox();
        expect(vb, "Разнообразие in viewport").toBeTruthy();
        expect(sb, "save in viewport").toBeTruthy();
        expect(vb!.y + vb!.height <= vp.h).toBeTruthy();
        expect(sb!.y + sb!.height <= vp.h).toBeTruthy();
        expect(vb!.y + vb!.height).toBeLessThanOrEqual(sb!.y + 2);
        await expect(page.locator("form .placementRow")).toHaveCount(0);

        // Soft-keyboard simulation: shrink viewport; save must stay reachable.
        await page.setViewportSize({ width: vp.w, height: Math.min(480, vp.h) });
        await expect(page.getByRole("button", { name: /Сохранить и далее/i })).toBeVisible();
        const sb2 = await save.boundingBox();
        expect(sb2).toBeTruthy();
        expect(sb2!.y + sb2!.height).toBeLessThanOrEqual(Math.min(480, vp.h) + 1);
        await page.setViewportSize({ width: vp.w, height: vp.h });
      } else if (vp.role === "ranking") {
        await expect(page.getByText(/Рейтинг стартовой группы/i)).toBeVisible({ timeout: 20_000 });
        await expect(page.getByText("Артём Волков").first()).toBeVisible();
        await expect(page.getByRole("button", { name: /Сохранить рейтинг группы/i })).toBeVisible();
        const save = page.getByRole("button", { name: /Сохранить рейтинг группы/i });
        const box = await save.boundingBox();
        expect(box).toBeTruthy();
        expect(box!.y + box!.height).toBeLessThanOrEqual(vp.h);
      } else {
        await expect(page.getByText(/Пульт проведения/i).first()).toBeVisible({ timeout: 20_000 });
        for (const label of ["Подготовка", "Проведение", "Итоги"]) {
          const tab = page.getByRole("tab", { name: label });
          await expect(tab).toBeVisible();
          const box = await tab.boundingBox();
          expect(box, `${label} in first viewport`).toBeTruthy();
          expect(box!.y + box!.height).toBeLessThanOrEqual(vp.h);
        }
      }
      await snap(page, vp.name);
      await context.close();
    });
  }
});
