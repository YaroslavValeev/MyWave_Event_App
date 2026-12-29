/**
 * CHAMP-03.2: кнопка «Сформировать следующий круг» (N=8 qual→final).
 * Места готовятся через API; переход — кликом реальной кнопки UI.
 */
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

const API = process.env.E2E_API_BASE || "http://127.0.0.1:8000";
const WEB = process.env.E2E_WEB_BASE || "http://127.0.0.1:3000";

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

test.describe("CHAMP-03.2 form-next button", () => {
  test.beforeAll(async ({ request }) => {
    const health = await request.get(`${API}/health`);
    test.skip(!health.ok(), "API down");
  });

  test("N=8: клик «Сформировать следующий круг» создаёт финал", async ({ browser, request }) => {
    const stamp = Date.now();
    const org = await devLogin(request, `fn-org-${stamp}@example.com`, "organizer");
    const created = await request.post(`${API}/api/v1/events`, {
      headers: org.headers,
      data: { slug: `fn-${stamp}`, title: "Form next N8", status: "registration_open" },
    });
    const eventId = (await created.json()).id as number;
    await request.put(`${API}/api/v1/events/${eventId}/rules-profile`, {
      headers: org.headers,
      data: {
        governing_body: "FVLS",
        sanction_body: "IWWF",
        discipline_codes: ["wakeboard_boat"],
        scoring_mode: "structured",
      },
    });
    const catRes = await request.post(`${API}/api/v1/events/${eventId}/categories`, {
      headers: org.headers,
      data: { code: "m", title: "M", discipline: "wakeboard_boat" },
    });
    expect(catRes.ok(), await catRes.text()).toBeTruthy();
    const categoryId = (await catRes.json()).id as number;
    const pids: number[] = [];
    const names = [
      "Алексей Смирнов",
      "Борис Козлов",
      "Виктор Попов",
      "Глеб Васильев",
      "Денис Михайлов",
      "Егор Федоров",
      "Жан Петров",
      "Захар Алексеев",
    ];
    for (let i = 0; i < 8; i++) {
      const athlete = await devLogin(request, `fn-a-${stamp}-${i}@example.com`, "participant");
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

    const qual = await request.post(`${API}/api/v1/events/${eventId}/sport-rounds`, {
      headers: org.headers,
      data: {
        category_id: categoryId,
        round_kind: "qualification",
        code: "q",
        title_ru: "Квалификация",
        rules_pack_id: "IWWF_BOAT_EIC_2025",
        bracket_pack_id: "RU_808_APP_B_DRAFT",
      },
    });
    expect(qual.ok(), await qual.text()).toBeTruthy();
    const qualId = (await qual.json()).id as number;

    const chunks = [pids.slice(0, 4), pids.slice(4)];
    for (let gi = 0; gi < chunks.length; gi++) {
      const heat = await request.post(`${API}/api/v1/events/${eventId}/heats`, {
        headers: org.headers,
        data: {
          code: `Q${gi + 1}`,
          title: `G${gi + 1}`,
          heat_number: gi + 1,
          category_id: categoryId,
          sport_round_id: qualId,
        },
      });
      const heatId = (await heat.json()).id as number;
      for (let order = 0; order < chunks[gi].length; order++) {
        await request.post(`${API}/api/v1/events/${eventId}/heats/${heatId}/start-list`, {
          headers: org.headers,
          data: { participant_id: chunks[gi][order], start_order: order + 1 },
        });
        const draft = await request.post(`${API}/api/v1/events/${eventId}/results`, {
          headers: org.headers,
          data: {
            participant_id: chunks[gi][order],
            heat_id: heatId,
            category_id: categoryId,
            attempt_no: 1,
            score: 100 - order,
            place: order + 1,
          },
        });
        expect(draft.ok() || draft.status() === 201 || draft.status() === 200, await draft.text()).toBeTruthy();
        const resultId = (await draft.json()).id as number;
        const verified = await request.patch(
          `${API}/api/v1/events/${eventId}/results/${resultId}/status`,
          {
            headers: org.headers,
            data: { status: "verified" },
          },
        );
        expect(verified.ok(), await verified.text()).toBeTruthy();
      }
    }

    const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
    const page = await context.newPage();
    await injectSession(page, org.token, org.user);
    await page.goto(`${WEB}/events/${eventId}#heats`);
    // hash tab apply may need a moment after hydration
    await page.waitForTimeout(1500);
    if (!(await page.getByRole("button", { name: /Сформировать следующий круг/i }).isVisible().catch(() => false))) {
      await page.getByRole("button", { name: /Заезды/i }).first().click();
    }
    await expect(page.getByRole("button", { name: /Сформировать следующий круг/i })).toBeVisible({
      timeout: 20_000,
    });
    await page.getByLabel(/Целевой круг/i).selectOption("final");
    await page.getByRole("button", { name: /Сформировать следующий круг/i }).click();
    await expect(page.getByText(/Сформирован круг «Финал»/i)).toBeVisible({ timeout: 15_000 });
    const rounds = await request.get(`${API}/api/v1/events/${eventId}/sport-rounds`, {
      headers: org.headers,
    });
    const items = (await rounds.json()).items as Array<{ round_kind: string }>;
    expect(items.some((r) => r.round_kind === "final")).toBeTruthy();
    await context.close();
  });
});
