import assert from "node:assert/strict";
import test from "node:test";
import { medicalStatus, medicalSummary } from "../src/lib/medical-status.ts";

test("null and undefined are unknown, not absent", () => {
  assert.equal(medicalStatus(null), "unknown");
  assert.equal(medicalStatus(undefined), "unknown");
  assert.equal(medicalStatus(true), "present");
  assert.equal(medicalStatus(false), "absent");
});

test("summary does not count unknown as missing certificates", () => {
  assert.equal(
    medicalSummary([{ has_medical_cert: true }, { has_medical_cert: null }]),
    "Сведения о справках доступны не полностью.",
  );
  assert.equal(
    medicalSummary([{ has_medical_cert: true }, { has_medical_cert: false }]),
    "Медсправка: 1 из 2 (без ссылок в публичном списке).",
  );
});
