/**
 * CHAMP-03.2: N=13 судейский путь до финала (с LCQ).
 *
 * SETUP (API): событие, POST /categories, спортсмены (русские имена),
 * круги/группы, 3 судьи; листы критериев — POST /judge-scores (тот же контракт,
 * что экран судьи), кроме одного явного UI-сейва.
 *
 * UI: 1) судья сохраняет оценку кнопкой на /judge; 2) 3 судьи сохраняют
 * «Рейтинг группы»; 3) form-next квалификация→LCQ→полуфинал→финал.
 */
import { expect, test, type APIRequestContext, type Page, type Browser } from "@playwright/test";

const API = process.env.E2E_API_BASE || "http://127.0.0.1:8000";
const WEB = process.env.E2E_WEB_BASE || "http://127.0.0.1:3000";

const RU_NAMES = [
  "Артём Волков",
  "Илья Орлов",
  "Максим Белов",
  "Никита Соколов",
  "Даниил Лебедев",
  "Кирилл Морозов",
  "Павел Ершов",
  "Роман Кузнецов",
  "Сергей Новиков",
  "Тимур Фролов",
  "Фёдор Зайцев",
  "Юрий Медведев",
  "Ярослав Котов",
];

type Session = {
  token: string;
  headers: { Authorization: string };
  user: Record<string, unknown>;
  userId: number;
};

async function devLogin(request: APIRequestContext, email: string, role: string): Promise<Session> {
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

async function openPhaseTab(page: Page, phase: RegExp, sub?: RegExp) {
  const phaseTab = page.getByRole("tab", { name: phase }).first();
  if (await phaseTab.isVisible().catch(() => false)) await phaseTab.click();
  if (sub) {
    const subTab = page.getByRole("tab", { name: sub }).first();
    if (await subTab.isVisible().catch(() => false)) await subTab.click();
  }
}

async function openHeatsTab(page: Page, eventId: number) {
  await page.goto(`${WEB}/events/${eventId}#heats`);
  await page.waitForTimeout(400);
  if (!(await page.getByRole("button", { name: /Сформировать следующий круг/i }).isVisible().catch(() => false))) {
    await openPhaseTab(page, /Проведение/i, /Заезды/i);
  }
  await expect(page.getByRole("button", { name: /Сформировать следующий круг/i })).toBeVisible({
    timeout: 15_000,
  });
}

async function formNext(
  page: Page,
  eventId: number,
  target: "lcq" | "semifinal" | "final",
  sourceTitle: RegExp,
) {
  await openHeatsTab(page, eventId);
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
  const titles: Record<typeof target, string> = {
    lcq: "Последний шанс",
    semifinal: "Полуфинал",
    final: "Финал",
  };
  await expect(page.getByText(new RegExp(`Сформирован круг «${titles[target]}»`))).toBeVisible({
    timeout: 25_000,
  });
}

async function assignJudgesToHeats(
  request: APIRequestContext,
  org: Session,
  eventId: number,
  judges: Session[],
  heatIds: number[],
) {
  for (const heatId of heatIds) {
    for (const j of judges) {
      const res = await request.post(`${API}/api/v1/events/${eventId}/judge-assignments`, {
        headers: org.headers,
        data: { judge_user_id: j.userId, heat_id: heatId },
      });
      expect(res.ok() || res.status() === 409, await res.text()).toBeTruthy();
    }
  }
}

/** UI: один сейв оценки на экране судьи (без меню). */
async function judgeSaveOneScoreUi(browser: Browser, judge: Session, eventId: number) {
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const page = await context.newPage();
  await injectSession(page, judge.token, judge.user);
  await page.goto(`${WEB}/events/${eventId}/judge`, { waitUntil: "domcontentloaded" });
  await expect(page.getByText("Разнообразие").first()).toBeVisible({ timeout: 20_000 });
  const inputs = page.locator("form input[type='number']");
  await expect(inputs).toHaveCount(4, { timeout: 10_000 });
  for (let c = 0; c < 4; c++) await inputs.nth(c).fill("8");
  const saveResp = page.waitForResponse(
    (r) => r.url().includes("/judge-scores") && r.request().method() === "POST",
    { timeout: 15_000 },
  );
  await page.getByRole("button", { name: /Сохранить и далее/i }).click();
  const resp = await saveResp;
  expect(resp.ok(), await resp.text()).toBeTruthy();
  await expect(page.getByText(/Оценка сохранена на сервере/i).first()).toBeVisible({
    timeout: 10_000,
  });
  await expect(page.getByRole("button", { name: /Итог 32,0\/40/i })).toBeVisible();
  await context.close();
}

/** UI: рейтинг группы — уникальные места 1…N. */
async function judgeRankHeatUi(
  browser: Browser,
  judge: Session,
  eventId: number,
  heatId: number,
  athleteCount: number,
) {
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const page = await context.newPage();
  await injectSession(page, judge.token, judge.user);
  await page.goto(`${WEB}/events/${eventId}/judge/ranking`, { waitUntil: "domcontentloaded" });
  await expect(page.getByText(/Рейтинг стартовой группы/i)).toBeVisible({ timeout: 15_000 });
  await page.locator("select").first().selectOption(String(heatId));
  await expect(page.getByRole("button", { name: /Сохранить рейтинг группы/i })).toBeVisible({
    timeout: 20_000,
  });
  const inputs = page.locator("ul input[type='number']");
  await expect(inputs).toHaveCount(athleteCount, { timeout: 10_000 });
  for (let i = 0; i < athleteCount; i++) {
    await inputs.nth(i).fill(String(i + 1));
  }
  await page.getByRole("button", { name: /Сохранить рейтинг группы/i }).click();
  await expect(page.getByText(/Рейтинг группы сохранён/i)).toBeVisible({ timeout: 30_000 });
  await context.close();
}

/** SETUP: POST /judge-scores как экран судьи (критерии + опционально место). */
async function setupJudgeSheetsForHeat(
  request: APIRequestContext,
  judges: Session[],
  eventId: number,
  heatId: number,
  scoreBase: number,
  withPlacement: boolean,
) {
  const sl = await request.get(`${API}/api/v1/events/${eventId}/heats/${heatId}/start-list`, {
    headers: judges[0].headers,
  });
  const entries = (await sl.json()).items as Array<{ participant_id: number }>;
  for (let ji = 0; ji < judges.length; ji++) {
    const judge = judges[ji];
    for (let i = 0; i < entries.length; i++) {
      const e = entries[i];
      const base = scoreBase - ji - i * 0.1;
      const criteria = {
        execution: Math.max(1, Math.round(base * 10) / 10),
        intensity: Math.max(1, Math.round((base - 0.2) * 10) / 10),
        difficulty: Math.max(1, Math.round((base - 0.3) * 10) / 10),
        variety: Math.max(1, Math.round((base - 0.4) * 10) / 10),
      };
      // Если лист уже есть (UI-сейв) — обновляем с expected_version.
      const existing = await request.get(`${API}/api/v1/events/${eventId}/judge-scores`, {
        headers: judge.headers,
      });
      const sheets = (await existing.json()).items as Array<{
        participant_id: number;
        heat_id: number | null;
        version: number;
      }>;
      const prev = sheets.find((s) => s.participant_id === e.participant_id && s.heat_id === heatId);
      const key = `setup-${eventId}-${heatId}-${judge.userId}-${e.participant_id}-${prev?.version ?? 0}-${withPlacement ? "p" : "c"}`;
      const res = await request.post(`${API}/api/v1/events/${eventId}/judge-scores`, {
        headers: { ...judge.headers, "Idempotency-Key": key },
        data: {
          participant_id: e.participant_id,
          heat_id: heatId,
          attempt_no: 1,
          criteria,
          judge_placement: withPlacement ? i + 1 : undefined,
          expected_version: prev ? prev.version : null,
          idempotency_key: key,
        },
      });
      expect(res.ok(), await res.text()).toBeTruthy();
    }
  }
}

async function aggregateAndVerifyHeat(
  request: APIRequestContext,
  org: Session,
  eventId: number,
  heatId: number,
) {
  const sl = await request.get(`${API}/api/v1/events/${eventId}/heats/${heatId}/start-list`, {
    headers: org.headers,
  });
  const entries = (await sl.json()).items as Array<{ participant_id: number }>;
  for (const e of entries) {
    const agg = await request.post(`${API}/api/v1/events/${eventId}/judge-scores/aggregate`, {
      headers: org.headers,
      data: {
        participant_id: e.participant_id,
        heat_id: heatId,
        attempt_no: 1,
        write_result_draft: true,
      },
    });
    expect(agg.ok(), await agg.text()).toBeTruthy();
  }
  const results = await request.get(`${API}/api/v1/events/${eventId}/results`, {
    headers: org.headers,
  });
  const items = (await results.json()).items as Array<{
    id: number;
    heat_id: number | null;
    status: string;
    place: number | null;
  }>;
  for (const r of items.filter((x) => x.heat_id === heatId && x.status === "draft")) {
    expect(r.place).not.toBeNull();
    const ver = await request.patch(`${API}/api/v1/events/${eventId}/results/${r.id}/status`, {
      headers: org.headers,
      data: { status: "verified" },
    });
    expect(ver.ok(), await ver.text()).toBeTruthy();
  }
}

test.describe("CHAMP-03.2 N=13 judge path + LCQ", () => {
  test.setTimeout(300_000);

  test.beforeAll(async ({ request }) => {
    const health = await request.get(`${API}/health`);
    test.skip(!health.ok(), "API down");
  });

  test("N=13: 3 судьи → LCQ → полуфинал 10 → финал", async ({ browser, request }) => {
    const stamp = Date.now();

    // --- SETUP (API) ---
    const org = await devLogin(request, `n13j-org-${stamp}@example.com`, "organizer");
    const judges = await Promise.all([
      devLogin(request, `n13j-j1-${stamp}@example.com`, "judge"),
      devLogin(request, `n13j-j2-${stamp}@example.com`, "judge"),
      devLogin(request, `n13j-j3-${stamp}@example.com`, "judge"),
    ]);

    const created = await request.post(`${API}/api/v1/events`, {
      headers: org.headers,
      data: { slug: `n13j-${stamp}`, title: "N13 судьи LCQ", status: "registration_open" },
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

    const catRes = await request.post(`${API}/api/v1/events/${eventId}/categories`, {
      headers: org.headers,
      data: { code: `m-${stamp}`, title: "Мужчины", discipline: "wakeboard_boat" },
    });
    expect(catRes.ok(), await catRes.text()).toBeTruthy();
    const categoryId = (await catRes.json()).id as number;

    const athletes: Array<{ id: number; name: string }> = [];
    for (let i = 0; i < 13; i++) {
      const name = RU_NAMES[i];
      const athlete = await devLogin(request, `n13j-a-${stamp}-${i}@example.com`, "participant");
      await request.patch(`${API}/api/v1/me`, {
        headers: athlete.headers,
        data: { display_name: name },
      });
      const app = await request.post(`${API}/api/v1/events/${eventId}/applications`, {
        headers: athlete.headers,
        data: { category_id: categoryId },
      });
      expect(app.ok(), await app.text()).toBeTruthy();
      const pid = (await app.json()).id as number;
      await request.patch(`${API}/api/v1/events/${eventId}/applications/${pid}`, {
        headers: org.headers,
        data: { status: "accepted" },
      });
      athletes.push({ id: pid, name });
    }

    await request.patch(`${API}/api/v1/events/${eventId}/status`, {
      headers: org.headers,
      data: { status: "live" },
    });

    const packs = {
      rules_pack_id: "IWWF_WAKESURF_2026_DRAFT",
      bracket_pack_id: "RU_808_APP_B_DRAFT",
    };
    const qual = await request.post(`${API}/api/v1/events/${eventId}/sport-rounds`, {
      headers: org.headers,
      data: {
        category_id: categoryId,
        round_kind: "qualification",
        code: "q13",
        title_ru: "Квалификация",
        lcq_enabled: true,
        ...packs,
      },
    });
    expect(qual.ok(), await qual.text()).toBeTruthy();
    const qualId = (await qual.json()).id as number;

    const chunks = [athletes.slice(0, 4), athletes.slice(4, 8), athletes.slice(8)];
    const qualHeats: Array<{ id: number; size: number }> = [];
    for (let gi = 0; gi < chunks.length; gi++) {
      const heat = await request.post(`${API}/api/v1/events/${eventId}/heats`, {
        headers: org.headers,
        data: {
          code: `Q${gi + 1}`,
          title: `Группа ${gi + 1}`,
          heat_number: gi + 1,
          category_id: categoryId,
          sport_round_id: qualId,
        },
      });
      expect(heat.ok(), await heat.text()).toBeTruthy();
      const heatId = (await heat.json()).id as number;
      for (let order = 0; order < chunks[gi].length; order++) {
        await request.post(`${API}/api/v1/events/${eventId}/heats/${heatId}/start-list`, {
          headers: org.headers,
          data: { participant_id: chunks[gi][order].id, start_order: order + 1 },
        });
      }
      qualHeats.push({ id: heatId, size: chunks[gi].length });
    }
    await assignJudgesToHeats(request, org, eventId, judges, [qualHeats[0].id]);
    // --- end SETUP ---

    // UI: один сейв оценки на экране судьи
    await judgeSaveOneScoreUi(browser, judges[0], eventId);

    // SETUP: дописать листы Q1 без мест, затем UI-рейтинг 3 судей
    await setupJudgeSheetsForHeat(request, judges, eventId, qualHeats[0].id, 9, false);
    for (const j of judges) {
      await judgeRankHeatUi(browser, j, eventId, qualHeats[0].id, qualHeats[0].size);
    }
    await aggregateAndVerifyHeat(request, org, eventId, qualHeats[0].id);

    // SETUP: Q2/Q3 с местами
    await assignJudgesToHeats(request, org, eventId, judges, [qualHeats[1].id, qualHeats[2].id]);
    await setupJudgeSheetsForHeat(request, judges, eventId, qualHeats[1].id, 8, true);
    await setupJudgeSheetsForHeat(request, judges, eventId, qualHeats[2].id, 7, true);
    await aggregateAndVerifyHeat(request, org, eventId, qualHeats[1].id);
    await aggregateAndVerifyHeat(request, org, eventId, qualHeats[2].id);

    const orgCtx = await browser.newContext({ viewport: { width: 390, height: 844 } });
    const orgPage = await orgCtx.newPage();
    await injectSession(orgPage, org.token, org.user);

    // UI: квалификация → LCQ
    await formNext(orgPage, eventId, "lcq", /Квалификация/i);
    const rounds1 = await request.get(`${API}/api/v1/events/${eventId}/sport-rounds`, {
      headers: org.headers,
    });
    const lcqRound = ((await rounds1.json()).items as Array<{ id: number; round_kind: string }>).find(
      (r) => r.round_kind === "lcq",
    );
    expect(lcqRound).toBeTruthy();
    const lcqHeats = (
      (await (await request.get(`${API}/api/v1/events/${eventId}/heats`, { headers: org.headers })).json())
        .items as Array<{ id: number; sport_round_id: number | null }>
    ).filter((h) => h.sport_round_id === lcqRound!.id);
    expect(lcqHeats.length).toBe(1);
    const lcqSl = await request.get(
      `${API}/api/v1/events/${eventId}/heats/${lcqHeats[0].id}/start-list`,
      { headers: org.headers },
    );
    expect(((await lcqSl.json()).items as unknown[]).length).toBe(4);

    await assignJudgesToHeats(request, org, eventId, judges, [lcqHeats[0].id]);
    await setupJudgeSheetsForHeat(request, judges, eventId, lcqHeats[0].id, 8, false);
    for (const j of judges) {
      await judgeRankHeatUi(browser, j, eventId, lcqHeats[0].id, 4);
    }
    await aggregateAndVerifyHeat(request, org, eventId, lcqHeats[0].id);

    // UI: LCQ → полуфинал (9+1=10)
    await formNext(orgPage, eventId, "semifinal", /Последний шанс|шанс/i);
    const rounds2 = await request.get(`${API}/api/v1/events/${eventId}/sport-rounds`, {
      headers: org.headers,
    });
    const semi = ((await rounds2.json()).items as Array<{ id: number; round_kind: string }>).find(
      (r) => r.round_kind === "semifinal",
    );
    expect(semi).toBeTruthy();
    const semiHeats = (
      (await (await request.get(`${API}/api/v1/events/${eventId}/heats`, { headers: org.headers })).json())
        .items as Array<{ id: number; sport_round_id: number | null; heat_number: number }>
    )
      .filter((h) => h.sport_round_id === semi!.id)
      .sort((a, b) => a.heat_number - b.heat_number);
    expect(semiHeats.length).toBe(2);
    const semiPids: number[] = [];
    for (const h of semiHeats) {
      const sl = await request.get(`${API}/api/v1/events/${eventId}/heats/${h.id}/start-list`, {
        headers: org.headers,
      });
      for (const e of (await sl.json()).items as Array<{ participant_id: number }>) {
        semiPids.push(e.participant_id);
      }
    }
    expect(semiPids.length).toBe(10);
    expect(new Set(semiPids).size).toBe(10);

    await assignJudgesToHeats(
      request,
      org,
      eventId,
      judges,
      semiHeats.map((h) => h.id),
    );
    await setupJudgeSheetsForHeat(request, judges, eventId, semiHeats[0].id, 6, true);
    await setupJudgeSheetsForHeat(request, judges, eventId, semiHeats[1].id, 5, true);
    await aggregateAndVerifyHeat(request, org, eventId, semiHeats[0].id);
    await aggregateAndVerifyHeat(request, org, eventId, semiHeats[1].id);

    // UI: полуфинал → финал
    await formNext(orgPage, eventId, "final", /Полуфинал/i);
    const rounds3 = await request.get(`${API}/api/v1/events/${eventId}/sport-rounds`, {
      headers: org.headers,
    });
    const finalRound = (
      (await rounds3.json()).items as Array<{ id: number; round_kind: string }>
    ).find((r) => r.round_kind === "final");
    expect(finalRound).toBeTruthy();
    const finalHeats = (
      (await (await request.get(`${API}/api/v1/events/${eventId}/heats`, { headers: org.headers })).json())
        .items as Array<{ id: number; sport_round_id: number | null }>
    ).filter((h) => h.sport_round_id === finalRound!.id);
    const finalSl = await request.get(
      `${API}/api/v1/events/${eventId}/heats/${finalHeats[0].id}/start-list`,
      { headers: org.headers },
    );
    const finalEntries = (await finalSl.json()).items as Array<{ participant_id: number }>;
    expect(finalEntries.length).toBe(6);
    expect(new Set(finalEntries.map((e) => e.participant_id)).size).toBe(6);

    await orgCtx.close();
  });
});
