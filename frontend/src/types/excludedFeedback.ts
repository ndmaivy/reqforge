import type { FeedbackDto, FeedbackOriginDto } from "./feedback";

export interface DecisionFeedbackSnapshot {
  id: string;
  project_id: string;
  content: string;
  status: string;
  origin: FeedbackOriginDto | null;
}
export interface ExcludedFeedbackDto {
  project_id: string;
  feedback_id: string;
  case_id: string;
  event_id: string;
  resolution: "KEEP_A_EXCLUDE_B" | "KEEP_B_EXCLUDE_A";
  reviewer_id: string;
  reviewer_name: string | null;
  decided_at: string;
  review_note: string;
  feedback: FeedbackDto;
  kept_feedback: FeedbackDto;
  feedback_snapshot: DecisionFeedbackSnapshot;
  kept_feedback_snapshot: DecisionFeedbackSnapshot;
}
export interface ExclusionFilters {
  decided_from?: string;
  decided_before?: string;
  reviewer_id?: string;
}
