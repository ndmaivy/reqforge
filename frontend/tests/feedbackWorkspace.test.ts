import assert from "node:assert/strict";
import { test } from "node:test";
import { feedbackViewParams, readFeedbackView } from "../src/utils/feedbackWorkspace.ts";

test("Feedback workspace supports canonical tabs and legacy exclusion deep links", () => {
  for (const view of ["inbox", "imports", "contradictions", "excluded"] as const) {
    assert.equal(readFeedbackView(new URLSearchParams({ fb_view: view })), view);
  }
  assert.equal(readFeedbackView(new URLSearchParams("fb_exclusions=1&fb_exclusion_id=record")), "excluded");
  assert.equal(readFeedbackView(new URLSearchParams("fb_exclusion_id=record")), "excluded");
  assert.equal(readFeedbackView(new URLSearchParams("fb_import_id=batch")), "imports");
  assert.equal(readFeedbackView(new URLSearchParams("fb_view=unknown")), "inbox");
});

test("Tab URLs preserve independent filters, archive state and detail identities", () => {
  const original = new URLSearchParams("fb_tab=archived&fb_search=Google&fb_exclusions=1&fb_exclusion_id=record&ex_page=2&con_a=a&con_b=b");
  const inbox = feedbackViewParams(original, "inbox");
  assert.equal(readFeedbackView(inbox), "inbox");
  assert.equal(inbox.get("fb_tab"), "archived");
  assert.equal(inbox.get("fb_search"), "Google");
  assert.equal(inbox.get("fb_exclusion_id"), "record");
  assert.equal(inbox.get("ex_page"), "2");
  assert.equal(inbox.get("con_a"), "a");
  assert.equal(inbox.has("fb_exclusions"), false);
  assert.equal(original.get("fb_exclusions"), "1", "does not mutate the source URL");
});
