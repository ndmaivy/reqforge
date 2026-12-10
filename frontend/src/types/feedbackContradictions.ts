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
  reason_code: "OPPOSITE_REQUEST" | "ENABLE_DISABLE" | "SEMANTIC_OPPOSITION";
  evidence_a: ContradictionEvidenceDto | null;
  evidence_b: ContradictionEvidenceDto | null;
  assessment: "HEURISTIC_NEEDS_BA_REVIEW" | "LLM_SUGGESTION_NEEDS_BA_REVIEW";
  detection_source?: "RULE" | "LLM";
  llm_result?: { model: string; prompt_version: string; detection_version: string; run_id: string;
    judgment: { explanation: string; opposition: string; evidence_a: string[]; evidence_b: string[]; assumptions: string[] } } | null;
  review?: { case_id: string | null; revision: number; status: string } | null;
}

export interface FeedbackContradictionsResponse extends ListResponse<FeedbackContradictionDto> {
  llm_detection_enabled?: boolean;
  external_processing_required?: boolean;
  pending_pair_count?: number;
  ordering?: "PENDING_THEN_RESOLVED_UUID";
  algorithm_version: string;
  scope: "NON_ARCHIVED_PROJECT_FEEDBACK";
  scanned_feedback_count: number;
  recognized_feedback_count: number;
}
