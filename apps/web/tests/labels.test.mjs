import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  CONSENT_PURPOSE_LABELS,
  ROLE_ACTION_APP_HINTS,
  ROLE_ACTION_PHASE_LABELS,
  ROLE_ACTION_ROLE_LABELS,
  labelOf,
} from "../src/lib/labels.ts";

describe("consent purpose labels", () => {
  it("maps guardian sport purpose to human Russian without exposing code in label value", () => {
    const label = labelOf(CONSENT_PURPOSE_LABELS, "guardian_sport_participation");
    assert.equal(label, "согласие представителя на участие в спорте");
    assert.equal(label.includes("guardian_sport_participation"), false);
  });
});

describe("role action UI labels", () => {
  it("maps phases and roles to Russian without leaking tech codes in values", () => {
    assert.equal(labelOf(ROLE_ACTION_PHASE_LABELS, "prep"), "Подготовка");
    assert.equal(labelOf(ROLE_ACTION_PHASE_LABELS, "day"), "День старта");
    assert.equal(labelOf(ROLE_ACTION_PHASE_LABELS, "after"), "После");
    assert.equal(labelOf(ROLE_ACTION_ROLE_LABELS, "registrar"), "Регистратор");
    assert.equal(labelOf(ROLE_ACTION_ROLE_LABELS, "platform_admin"), "Администратор платформы");
    assert.equal(ROLE_ACTION_APP_HINTS.docs_desk.includes("documents upload"), false);
    assert.match(ROLE_ACTION_APP_HINTS.docs_desk, /Документы/);
  });
});
