import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  fmtDateFull,
  fmtRange,
  isoToRu,
  normTime,
  ruToIso,
  validIsoDate,
} from "../src/lib/p1-05/dates.ts";

describe("p1-05 dates", () => {
  it("formats ISO to RU and back", () => {
    assert.equal(isoToRu("2027-06-26"), "26.06.2027");
    assert.equal(ruToIso("26.06.2027"), "2027-06-26");
    assert.equal(validIsoDate("2027-06-26"), true);
    assert.equal(validIsoDate("26.06.2027"), false);
  });

  it("prints full date with year once", () => {
    assert.equal(fmtDateFull("2027-06-01"), "1 июня 2027 года");
    const once = (fmtDateFull("2027-06-01").match(/2027/g) || []).length;
    assert.equal(once, 1);
  });

  it("formats ranges within same month without repeating year twice", () => {
    const r = fmtRange("2027-06-26", "2027-06-27");
    assert.match(r, /26–27 июня 2027 года/);
    assert.equal((r.match(/2027/g) || []).length, 1);
  });

  it("normalizes time", () => {
    assert.equal(normTime("9:05"), "09:05");
    assert.equal(normTime("23:59"), "23:59");
  });
});