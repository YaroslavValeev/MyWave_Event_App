import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  countRunFlags,
  normalizeRunFlag,
  runFlagLabel,
  runFlagTone,
  sortScoreboardEntries,
} from "../src/lib/scoreboard-flags.ts";

describe("scoreboard-flags", () => {
  it("normalizes and labels DNS/DNF", () => {
    assert.equal(normalizeRunFlag("DNS"), "dns");
    assert.equal(runFlagLabel("dns"), "Не стартовал");
    assert.equal(runFlagLabel("DNF"), "Не финишировал");
    assert.equal(runFlagTone("DNS"), "dns");
    assert.equal(runFlagTone("dnf"), "dnf");
  });

  it("sorts scored → DNF → DNS", () => {
    const sorted = sortScoreboardEntries([
      { display_name: "A", run_flag: "dns", place: null },
      { display_name: "B", run_flag: null, place: 2 },
      { display_name: "C", run_flag: "dnf", place: null },
      { display_name: "D", run_flag: null, place: 1 },
    ]);
    assert.deepEqual(
      sorted.map((e) => e.display_name),
      ["D", "B", "C", "A"],
    );
  });

  it("counts flags", () => {
    assert.deepEqual(
      countRunFlags([{ run_flag: "dns" }, { run_flag: "DNS" }, { run_flag: "dnf" }, {}]),
      { dns: 2, dnf: 1 },
    );
  });
});
