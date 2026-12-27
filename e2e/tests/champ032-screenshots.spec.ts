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

const VIEWPORTS = [
  { name: "org-360", w: 360, h: 800, role: "organizer" as const },
  { name: "org-390", w: 390, h: 844, role: "organizer" as const },
  { name: "judge-360", w: 360, h: 800, role: "judge" as const },
  { name: "judge-390", w: 390, h: 844, role: "judge" as const },
];

test.describe("CHAMP-03.2 evidence screenshots", () => {
  test.beforeAll(async ({ request }) => {
    const health = await request.get(`${API}/health`);
    test.skip(!health.ok(), "API down");
    fs.mkdirSync(ART, { recursive: true });
  });

  for (const vp of VIEWPORTS) {
    test(`capture ${vp.name}`, async ({ browser, request }) => {
      const stamp = Date.now();
      const org = await devLogin(request, `shot-org-${stamp}@example.com`, "organizer");
      const created = await request.post(`${API}/api/v1/events`, {
        headers: org.headers,
        data: {
          slug: `shot-${stamp}`,
          title: "CHAMP-03.2 Evidence",
          status: "registration_open",
          starts_at: "2026-09-01T09:00:00Z",
          city: "Тестград",
        },
      });
      const eventId = (await created.json()).id as number;

      let session = org;
      let url = `${WEB}/events/${eventId}`;
      if (vp.role === "judge") {
        const judge = await devLogin(request, `shot-j-${stamp}@example.com`, "judge");
        const heat = await request.post(`${API}/api/v1/events/${eventId}/heats`, {
          headers: org.headers,
          data: { code: "G1", title: "Группа 1" },
        });
        const heatId = (await heat.json()).id as number;
        await request.post(`${API}/api/v1/events/${eventId}/judge-assignments`, {
          headers: org.headers,
          data: { judge_user_id: judge.userId, heat_id: heatId },
        });
        session = judge;
        url = `${WEB}/events/${eventId}/judge`;
      }

      const context = await browser.newContext({ viewport: { width: vp.w, height: vp.h } });
      const page = await context.newPage();
      await injectSession(page, session.token, session.user);
      await page.goto(url);
      await page.waitForTimeout(2500);
      await expect(page.locator("body")).toBeVisible();
      await snap(page, vp.name);
      await context.close();
    });
  }
});