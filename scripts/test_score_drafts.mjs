/** Node smoke test for isolated judge score queue. */
import assert from "node:assert/strict";

const store = new Map();
globalThis.window = globalThis;
globalThis.localStorage = {
  getItem(key) {
    return store.has(key) ? store.get(key) : null;
  },
  setItem(key, value) {
    store.set(key, String(value));
  },
  removeItem(key) {
    store.delete(key);
  },
};

const {
  listScoreDrafts,
  saveScoreDraft,
  markScoreDraftConflict,
  markScoreDraftBlocked,
} = await import("../apps/web/src/lib/scoreDrafts.ts");

saveScoreDraft("judge-a", 10, {
  participant_id: 1,
  heat_id: 5,
  attempt_no: 1,
  criteria: { execution: 80 },
  expected_version: null,
  idempotency_key: "k1",
  status: "queued",
});
saveScoreDraft("judge-b", 10, {
  participant_id: 1,
  heat_id: 5,
  attempt_no: 1,
  criteria: { execution: 70 },
  expected_version: null,
  idempotency_key: "k2",
  status: "queued",
});

assert.equal(listScoreDrafts("judge-a", 10).length, 1);
assert.equal(listScoreDrafts("judge-b", 10).length, 1);
assert.equal(listScoreDrafts("judge-a", 10)[0].criteria.execution, 80);

const first = saveScoreDraft("judge-a", 10, {
  participant_id: 1,
  heat_id: 5,
  attempt_no: 1,
  criteria: { execution: 81 },
  expected_version: 1,
  idempotency_key: "k1-new",
  status: "queued",
});
assert.equal(listScoreDrafts("judge-a", 10).length, 1);
assert.equal(first.idempotency_key, "k1");
assert.equal(listScoreDrafts("judge-a", 10)[0].criteria.execution, 81);

markScoreDraftConflict("judge-a", 10, first.id, "409");
assert.equal(listScoreDrafts("judge-a", 10)[0].status, "conflict");
markScoreDraftBlocked("judge-b", 10, listScoreDrafts("judge-b", 10)[0].id, "403");
assert.equal(listScoreDrafts("judge-b", 10)[0].status, "blocked");

console.log("scoreDrafts isolation PASS");
