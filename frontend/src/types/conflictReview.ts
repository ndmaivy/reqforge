import type { FeedbackContradictionDto } from "./feedbackContradictions";
export type ConflictResolution = "KEEP_A_EXCLUDE_B" | "KEEP_B_EXCLUDE_A" | "NEEDS_CLARIFICATION";
export interface ConflictEvent {
  id: string; sequence: number; resolution: ConflictResolution; reviewer_id: string;
  decided_at: string; review_note: string | null; excluded_feedback_id: string | null;
  snapshot: { feedback: Array<{ id: string; content: string; excluded: boolean }>; pair: FeedbackContradictionDto };
}
export interface ConflictState {
  case_id: string | null; revision: number;
  status: "UNREVIEWED" | "CLARIFICATION_REQUIRED" | "RESOLVED";
  latest_event: ConflictEvent | null;
  token: string; pair: FeedbackContradictionDto | null; pair_available: boolean;
  feedback: Array<{ id: string; content: string; status: string; excluded: boolean }>;
}
