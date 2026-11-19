import assert from "node:assert/strict";
import { test } from "node:test";
import { ingestionWindow } from "../src/utils/feedbackFilters.ts";

for (const [zone, day, start, before] of [
  ["Asia/Ho_Chi_Minh", "2026-11-17", "2026-11-16T17:00:00.000Z", "2026-11-17T17:00:00.000Z"],
  ["America/New_York", "2026-03-08", "2026-03-08T05:00:00.000Z", "2026-03-09T04:00:00.000Z"],
  ["America/New_York", "2026-11-01", "2026-11-01T04:00:00.000Z", "2026-11-02T05:00:00.000Z"],
  ["America/Sao_Paulo", "2018-11-04", "2018-11-04T03:00:00.000Z", "2018-11-05T02:00:00.000Z"],
  ["UTC", "2026-11-17", "2026-11-17T00:00:00.000Z", "2026-11-18T00:00:00.000Z"],
]) test(`inclusive calendar day ${day} in ${zone} has correct UTC boundaries`, () => {
  const original = process.env.TZ;
  process.env.TZ = zone;
  try { assert.deepEqual(ingestionWindow(day, day), { recorded_from: start, recorded_before: before }); }
  finally { if (original === undefined) delete process.env.TZ; else process.env.TZ = original; }
});

test("empty and open-ended filters stay optional; invalid/reversed calendar days fail", () => {
  assert.deepEqual(ingestionWindow("", ""), { recorded_from: undefined, recorded_before: undefined });
  assert.equal(ingestionWindow("2026-11-17", "").recorded_before, undefined);
  assert.equal(ingestionWindow("", "2026-11-17").recorded_from, undefined);
  for (const [from, to] of [["2026-02-29", ""], ["2026-13-01", ""], ["17/11/2026", ""], ["2026-11-18", "2026-11-17"]]) {
    assert.throws(() => ingestionWindow(from, to));
  }
});
