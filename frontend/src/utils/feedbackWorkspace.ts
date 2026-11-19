export type FeedbackView = "inbox" | "imports" | "contradictions" | "excluded";
export const feedbackViews: FeedbackView[] = ["inbox", "imports", "contradictions", "excluded"];

export function readFeedbackView(params: URLSearchParams): FeedbackView {
  const value = params.get("fb_view");
  if (feedbackViews.includes(value as FeedbackView)) return value as FeedbackView;
  // Retain legacy exclusion URLs, including the selected record.
  if (params.get("fb_exclusions") === "1" || params.has("fb_exclusion_id")) return "excluded";
  if (params.has("fb_import_id")) return "imports";
  return "inbox";
}

export function feedbackViewParams(params: URLSearchParams, view: FeedbackView): URLSearchParams {
  const next = new URLSearchParams(params);
  next.set("fb_view", view);
  next.delete("fb_exclusions");
  return next;
}
