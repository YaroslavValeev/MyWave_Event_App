/**
 * Client-side mirror of P1-05 compatibility checks (no browser).
 * Keep aligned with server rules: boat disciplines + boat towing + boat installation.
 */
import assert from "node:assert/strict";
import { describe, it } from "node:test";

const BOAT = new Set(["wakeboard_boat", "wakesurf", "wakeskate", "kneeboard"]);
const CABLE = new Set(["wakeboard_cable", "waterski_cable"]);

function checkCompatibility({ disciplineCodes, towingMethod, installationId }) {
  const errors = [];
  const codes = disciplineCodes || [];
  if (!codes.length) return errors;
  const hasBoat = codes.some((c) => BOAT.has(c));
  const hasCable = codes.some((c) => CABLE.has(c));
  if (hasBoat && hasCable) {
    errors.push("Нельзя смешивать катерные и канатные дисциплины в одном брифе");
  }
  if (towingMethod === "boat" && hasCable) {
    errors.push("Буксировка «катер» несовместима с канатными дисциплинами");
  }
  if (towingMethod === "cable" && hasBoat) {
    errors.push("Буксировка «канат» несовместима с катерными дисциплинами");
  }
  if (installationId?.includes("boat") && towingMethod === "cable") {
    errors.push("Установка катера несовместима со способом буксировки «канат»");
  }
  if (installationId?.includes("cable") && towingMethod === "boat") {
    errors.push("Канатная установка несовместима со способом буксировки «катер»");
  }
  return errors;
}

describe("p1-05 compatibility (client mirror)", () => {
  it("allows boat disciplines with boat towing and boat installation", () => {
    assert.deepEqual(
      checkCompatibility({
        disciplineCodes: ["wakeboard_boat", "wakesurf"],
        towingMethod: "boat",
        installationId: "m02-test-inst-boat-0001",
      }),
      [],
    );
  });

  it("rejects cable discipline with boat towing", () => {
    const errs = checkCompatibility({
      disciplineCodes: ["wakeboard_cable"],
      towingMethod: "boat",
      installationId: "m02-test-inst-boat-0001",
    });
    assert.ok(errs.length >= 1);
  });

  it("rejects mixing boat and cable disciplines", () => {
    const errs = checkCompatibility({
      disciplineCodes: ["wakeboard_boat", "wakeboard_cable"],
      towingMethod: "boat",
      installationId: "m02-test-inst-boat-0001",
    });
    assert.ok(errs.some((e) => /смешивать/i.test(e)));
  });
});
