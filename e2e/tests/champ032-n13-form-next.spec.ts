/**
 * CHAMP-03.2: N=13 от выставления оценок/мест до финала.
 * Только клики UI (Результаты → Проверить → Сформировать следующий круг).
 * Без записи черновиков оценок в localStorage.
 */
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

const API = process.env.E2E_API_BASE || "http://127.0.0.1:8000";
const WEB = process.env.E2E_WEB_BASE || "http://127.0.0.1:3000";
const DB = process.env.E2E_SQLITE_PATH || "/tmp/champ032.db";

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

async function insertCategory(eventId: number, code: string) {
  const { execFileSync } = await import("child_process");
  const out = execFileSync(
    "sqlite3",
    [
      DB,
      "PRAGMA busy_timeout=8000;",
      `INSERT INTO categories (event_id, code, title, discipline) VALUES (${eventId}, '${code}', 'M', 'wakeboard_boat');`,
      "SELECT last_insert_rowid();",
    ],
    { encoding: "utf8" },
  ).trim();
  return Number(out.split("\n").pop());
}

async function openPhaseTab(page: Page, phase: RegExp, sub?: RegExp) {
  const phaseTab = page.getByRole("tab", { name: phase }).first();
  if (await phaseTab.isVisible().catch(() => false)) {
    await phaseTab.click();
  }
  if (sub) {
    const subTab = page.getByRole("tab", { name: sub }).first();
    if (await subTab.isVisible().catch(() => false)) {
      await subTab.click();
    }
  }
}

async function openHeatsTab(page: Page, eventId: number) {
  await page.goto(`${WEB}/events/${eventId}#heats`);
  await page.waitForTimeout(500);
  if (!(await page.getByRole("button", { name: /Сформировать следующий круг/i }).isVisible().catch(() => false))) {
    await openPhaseTab(page, /Проведение/i, /Заезды/i);
  }
  await expect(page.getByRole("button", { name: /Сформировать следующий круг/i })).toBeVisible({
    timeout: 15_000,
  });
}

async function enterPlacesForHeat(
  page: Page,
  eventId: number,
  heatCode: string,
  athletes: Array<{ id: number; name: string; place: number; score: number }>,
) {
  await openHeatsTab(page, eventId);
  const heatRow = page.locator("li", { hasText: heatCode }).first();
  await expect(heatRow).toBeVisible({ timeout: 15_000 });
  const openBtn = heatRow.getByRole("button", { name: /Открыть|Открыт/i });
  await openBtn.click();
  await expect(heatRow.getByRole("button", { name: /^Открыт$/i })).toBeVisible({ timeout: 5_000 });
  await openPhaseTab(page, /Итоги/i, /Результаты/i);
  await expect(page.getByRole("button", { name: /Сохранить черновик/i })).toBeVisible({
    timeout: 15_000,
  });

  for (const a of athletes) {
    await page.locator("select").filter({ has: page.locator(`option[value="${a.id}"]`) }).first().selectOption(String(a.id));
    await page.getByPlaceholder("Балл").fill(String(a.score));
    await page.getByPlaceholder("Место").fill(String(a.place));
    await page.getByRole("button", { name: /Сохранить черновик/i }).click();
    const draftRow = page
      .locator("ul li")
      .filter({ hasText: a.name })
      .filter({ has: page.getByRole("button", { name: /^Проверить$/i }) })
      .first();
    await expect(draftRow).toBeVisible({ timeout: 15_000 });
  }

  // Verify every draft (skip already-verified rows from previous rounds)
  for (const a of athletes) {
    const draftRow = page
      .locator("ul li")
      .filter({ hasText: a.name })
      .filter({ has: page.getByRole("button", { name: /^Проверить$/i }) })
      .first();
    if (await draftRow.isVisible().catch(() => false)) {
      await draftRow.getByRole("button", { name: /^Проверить$/i }).click();
      await expect(draftRow.getByRole("button", { name: /^Проверить$/i })).toHaveCount(0, {
        timeout: 10_000,
      });
    }
  }
}

async function formNext(
  page: Page,
  eventId: number,
  target: "semifinal" | "final",
  sourceTitle: RegExp,
) {
  await openHeatsTab(page, eventId);
  await expect(page.getByRole("button", { name: /Сформировать следующий круг/i })).toBeVisible({
    timeout: 15_000,
  });
  const source = page.locator("#form-next-source");
  const options = source.locator("option");
  const count = await options.count();
  let selected = false;
  for (let i = 0; i < count; i++) {
    const text = (await options.nth(i).textContent()) || "";
    if (sourceTitle.test(text)) {
      await source.selectOption({ index: i });
      selected = true;
      break;
    }
  }
  expect(selected, `source round matching ${sourceTitle}`).toBeTruthy();
  await page.locator("#form-next-target").selectOption(target);
  await page.getByRole("button", { name: /Сформировать следующий круг/i }).click();
  const title = target === "semifinal" ? "Полуфинал" : "Финал";
  const success = page.getByText(new RegExp(`Сформирован круг «${title}»`));
  try {
    await expect(success).toBeVisible({ timeout: 25_000 });
  } catch (e) {
    const alertText = await page.locator('[role="alert"], .error, p').allTextContents();
    throw new Error(`form-next to ${title} failed. Alerts/text: ${alertText.join(" | ").slice(0, 500)}`);
  }
}

test.describe("CHAMP-03.2 N=13 form-next UI", () => {
  test.setTimeout(240_000);

  test.beforeAll(async ({ request }) => {
    const health = await request.get(`${API}/health`);
    test.skip(!health.ok(), "API down");
  });

  test("N=13: оценки UI → полуфинал → финал кнопками", async ({ browser, request }) => {
    const stamp = Date.now();
    const org = await devLogin(request, `n13-org-${stamp}@example.com`, "organizer");
    const created = await request.post(`${API}/api/v1/events`, {
      headers: org.headers,
      data: { slug: `n13-${stamp}`, title: "N13 form-next", status: "registration_open" },
    });
    expect(created.ok(), await created.text()).toBeTruthy();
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
    const categoryId = await insertCategory(eventId, `m-${stamp}`);

    const athletes: Array<{ id: number; name: string }> = [];
    for (let i = 0; i < 13; i++) {
      const athlete = await devLogin(request, `n13-a-${stamp}-${i}@example.com`, "participant");
      const app = await request.post(`${API}/api/v1/events/${eventId}/applications`, {
        headers: athlete.headers,
        data: { category_id: categoryId },
      });
      const pid = (await app.json()).id as number;
      await request.patch(`${API}/api/v1/events/${eventId}/applications/${pid}`, {
        headers: org.headers,
        data: { status: "accepted" },
      });
      const name = `N13-A${i}`;
      const { execFileSync } = await import("child_process");
      execFileSync("sqlite3", [DB, `UPDATE participants SET full_name='${name}' WHERE id=${pid};`]);
      athletes.push({ id: pid, name });
    }
    await request.patch(`${API}/api/v1/events/${eventId}/status`, {
      headers: org.headers,
      data: { status: "live" },
    });

    const packs = {
      rules_pack_id: "IWWF_BOAT_EIC_2025",
      bracket_pack_id: "RU_808_APP_B_DRAFT",
    };
    const qual = await request.post(`${API}/api/v1/events/${eventId}/sport-rounds`, {
      headers: org.headers,
      data: {
        category_id: categoryId,
        round_kind: "qualification",
        code: "q13",
        title_ru: "Квалификация",
        ...packs,
      },
    });
    expect(qual.ok(), await qual.text()).toBeTruthy();
    const qualId = (await qual.json()).id as number;

    const chunks = [athletes.slice(0, 4), athletes.slice(4, 8), athletes.slice(8)];
    const heatCodes: string[] = [];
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
      expect(heat.ok(), await heat.text()).toBeTruthy();
      const heatId = (await heat.json()).id as number;
      heatCodes.push(`Q${gi + 1}`);
      for (let order = 0; order < chunks[gi].length; order++) {
        await request.post(`${API}/api/v1/events/${eventId}/heats/${heatId}/start-list`, {
          headers: org.headers,
          data: { participant_id: chunks[gi][order].id, start_order: order + 1 },
        });
      }
    }

    const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
    const page = await context.newPage();
    // Session for auth only — never plant score drafts in localStorage.
    await page.goto(`${WEB}/`);
    await page.evaluate(
      ([tok, u]) => {
        localStorage.setItem("mywave_event_access_token", tok as string);
        localStorage.setItem("mywave_event_user", JSON.stringify(u));
      },
      [org.token, org.user],
    );

    // 1) Выставление оценок/мест через UI «Сохранить черновик» + «Проверить»
    for (let gi = 0; gi < chunks.length; gi++) {
      const rows = chunks[gi].map((a, idx) => ({
        id: a.id,
        name: a.name,
        place: idx + 1,
        score: 100 - idx,
      }));
      await enterPlacesForHeat(page, eventId, heatCodes[gi], rows);
    }

    // 2) Квалификация → полуфинал
    await formNext(page, eventId, "semifinal", /Квалификация/i);
    const roundsAfterSemi = await request.get(`${API}/api/v1/events/${eventId}/sport-rounds`, {
      headers: org.headers,
    });
    const roundItems = (await roundsAfterSemi.json()).items as Array<{
      id: number;
      round_kind: string;
    }>;
    const semi = roundItems.find((r) => r.round_kind === "semifinal");
    expect(semi).toBeTruthy();

    const heatsRes = await request.get(`${API}/api/v1/events/${eventId}/heats`, {
      headers: org.headers,
    });
    const allHeats = (await heatsRes.json()).items as Array<{
      id: number;
      code: string;
      sport_round_id: number | null;
    }>;
    const semiHeats = allHeats.filter((h) => h.sport_round_id === semi!.id);
    expect(semiHeats.length).toBe(2);

    // 3) Места полуфинала через UI
    for (const heat of semiHeats) {
      const sl = await request.get(`${API}/api/v1/events/${eventId}/heats/${heat.id}/start-list`, {
        headers: org.headers,
      });
      const entries = (await sl.json()).items as Array<{ participant_id: number }>;
      const rows = entries.map((e, idx) => {
        const a = athletes.find((x) => x.id === e.participant_id)!;
        return { id: a.id, name: a.name, place: idx + 1, score: 50 - idx };
      });
      await enterPlacesForHeat(page, eventId, heat.code, rows);
    }

    // 4) Полуфинал → финал
    await formNext(page, eventId, "final", /Полуфинал/i);
    const roundsFinal = await request.get(`${API}/api/v1/events/${eventId}/sport-rounds`, {
      headers: org.headers,
    });
    const finals = ((await roundsFinal.json()).items as Array<{ round_kind: string }>).filter(
      (r) => r.round_kind === "final",
    );
    expect(finals.length).toBeGreaterThanOrEqual(1);

    const finalRound = ((await roundsFinal.json()).items as Array<{ id: number; round_kind: string }>).find(
      (r) => r.round_kind === "final",
    )!;
    const finalHeats = (
      (await (
        await request.get(`${API}/api/v1/events/${eventId}/heats`, { headers: org.headers })
      ).json()) as { items: Array<{ sport_round_id: number | null; id: number }> }
    ).items.filter((h) => h.sport_round_id === finalRound.id);
    expect(finalHeats.length).toBeGreaterThanOrEqual(1);
    const finalSl = await request.get(
      `${API}/api/v1/events/${eventId}/heats/${finalHeats[0].id}/start-list`,
      { headers: org.headers },
    );
    const finalEntries = (await finalSl.json()).items as unknown[];
    expect(finalEntries.length).toBe(6);

    await context.close();
  });
});
