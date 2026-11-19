import assert from "node:assert/strict";
import test from "node:test";
import { candidateTitle, formatMatchingScore, matchingReason, readMatchingSummary } from "../src/utils/matching.ts";
import { getConfidenceDisplay } from "../src/utils/confidence.ts";
import { matchingVI, matchingEN } from "../src/app/i18n/matchingTranslations.ts";
import { matchingFixture } from "./matchingFixtures.ts";

test("backend matching score is only formatted, never substituted for AI confidence", () => {
  assert.equal(formatMatchingScore("0.7857143", "EN"), "78.6%");
  assert.equal(getConfidenceDisplay(0.1).percentage, 10);
  assert.equal(getConfidenceDisplay(0.1).level, "Low");
  assert.equal(formatMatchingScore("0E-7", "EN"), "0%");
});
test("missing or invalid matching scores stay N/A rather than zero or a fabricated match", () => {
  for (const value of [null, undefined, "", " ", "NaN", "invalid", -0.1, 1.1]) {
    assert.equal(formatMatchingScore(value, "VI"), "N/A");
  }
});
test("matching summary reads persistence counts and never raw candidate_needs length", () => {
  assert.equal(readMatchingSummary({ candidate_needs: Array(99).fill({}) }), null);
  const result = readMatchingSummary({ matching_summary: { processed_feedback_count: 3, created_need_count: 0, pending_feedback_count: 2 } });
  assert.equal(result?.created_need_count, 0);
  assert.equal(result?.pending_feedback_count, 2);
  assert.equal(result?.linked_existing_feedback_count, null);
});
test("veto, UNKNOWN and near-tie reason codes are localized without printing raw enums", () => {
  assert.equal(matchingReason("top_candidates_too_close", matchingVI.reasons, "unknown"), "Các ứng viên đầu có điểm bằng nhau hoặc gần nhau");
  assert.equal(matchingReason("conflicting_context:timing", matchingVI.reasons, "unknown", matchingVI.dimensions), "Ngữ cảnh mâu thuẫn: Thời điểm");
  assert.equal(matchingReason("unknown_action", matchingVI.reasons, "unknown"), "Chưa xác định hành động");
  assert.equal(matchingReason("FUTURE_ENUM", matchingVI.reasons, "Chưa rõ"), "Chưa rõ");
});
test("candidate names come from immutable snapshot and VI/EN matching keys stay aligned", () => {
  const row = matchingFixture("p", "n", "r");
  assert.equal(candidateTitle(row, "n", "Missing"), "Đăng nhập Google");
  assert.equal(candidateTitle(row, "missing", "Missing"), "Missing");
  assert.deepEqual(Object.keys(matchingVI), Object.keys(matchingEN));
  assert.deepEqual(Object.keys(matchingVI.reasons), Object.keys(matchingEN.reasons));
});
