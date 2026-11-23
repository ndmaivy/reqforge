import type { ListResponse } from "../services/api";

export interface ContradictionEvidenceDto {
  normalized_content: string;
  object_concepts: string[];
  action_family: string;
  action_quote: string;
  polarity: "REQUESTED" | "OPPOSED";
  directive_quote: string;
  context_concepts: string[];
  goal_concepts: string[];
  feedback_context: string;
  user_segment: string;
}

export interface FeedbackContradictionDto {
  feedback_a: { id: string; content: string; status: "NEW" | "ANALYZED"; excluded?: boolean };
  feedback_b: FeedbackContradictionDto["feedback_a"];
  reason_code: "OPPOSITE_REQUEST" | "ENABLE_DISABLE";
  evidence_a: ContradictionEvidenceDto;
  evidence_b: ContradictionEvidenceDto;
  assessment: "HEURISTIC_NEEDS_BA_REVIEW";
  review?: { case_id: string | null; revision: number; status: string } | null;
}

export interface FeedbackContradictionsResponse extends ListResponse<FeedbackContradictionDto> {
  pending_pair_count?: number;
  ordering?: "PENDING_THEN_RESOLVED_UUID";
  algorithm_version: string;
  scope: "NON_ARCHIVED_PROJECT_FEEDBACK";
  scanned_feedback_count: number;
  recognized_feedback_count: number;
}
