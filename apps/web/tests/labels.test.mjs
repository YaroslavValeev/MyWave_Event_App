import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { CONSENT_PURPOSE_LABELS, labelOf } from "../src/lib/labels.ts";

describe("consent purpose labels", () => {
  it("maps guardian sport purpose to human Russian without exposing code in label value", () => {
    const label = labelOf(CONSENT_PURPOSE_LABELS, "guardian_sport_participation");
    assert.equal(label, "согласие представителя на участие в спорте");
    assert.equal(label.includes("guardian_sport_participation"), false);
  });
});
