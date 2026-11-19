export type MatchingStatus = "PENDING_REVIEW" | "APPLIED" | "NO_NEED";
export type MatchingResolution = "LINK_EXISTING" | "CREATE_NEW" | "NO_NEED";
export interface MatchingTarget { proposalId?: string; analysisRunId?: string; feedbackId?: string }
export type BackendScore = string | number | null;

export interface SemanticFrameDto {
  source?: string;
  normalized_source?: string;
  objects?: Array<{ concept: string; quote: string }>;
  actions?: Array<{ concept: string; quote: string }>;
  goals?: Array<{ concept: string; quote: string }>;
  contexts?: Array<{ concept: string; quote: string }>;
  polarity?: string;
  uncertainties?: string[];
  extractor_version?: string;
}
export interface MatchingCandidateDto {
  need_id: string;
  score?: BackendScore;
  weighted_score?: BackendScore;
  components?: Record<string, BackendScore>;
  exclusions?: string[];
  review_reasons?: string[];
  candidate_frame?: SemanticFrameDto;
}
export interface MatchingProposalDto {
  id: string;
  project_id: string;
  analysis_run_id: string;
  feedback_id: string;
  signal_index: number;
  llm_proposed_need_id: string | null;
  proposed_need_id: string | null;
  match_decision: string;
  matching_score: BackendScore;
  reason: string;
  matching_snapshot: {
    feedback?: { id?: string; content?: string; source?: string | null; feedback_date?: string | null };
    evaluation?: {
      decision?: string; reason?: string; algorithm_version?: string; input_fingerprint?: string;
      query_frame?: SemanticFrameDto;
      policy?: { version?: string; calibration_id?: string; match_threshold?: string;
        review_threshold?: string; minimum_margin?: string; candidate_limit?: number };
    };
    candidate_scores?: MatchingCandidateDto[];
    llm_candidate?: { title?: string; description?: string; confidence?: BackendScore } | null;
    classification?: { is_noise?: boolean; category?: string };
  };
  status: MatchingStatus;
  resolution: MatchingResolution | null;
  final_need_id: string | null;
  reviewed_by_id: string | null;
  resolved_at: string | null;
  review_note: string | null;
  resolution_snapshot: Record<string, unknown> | null;
  created_at: string;
}
export type MatchingResolveRequest =
  | { resolution: "LINK_EXISTING"; need_id: string; review_note?: string | null }
  | { resolution: "CREATE_NEW"; title: string; description: string; review_note?: string | null }
  | { resolution: "NO_NEED"; review_note: string };

export interface MatchingSummary {
  processed_feedback_count: number | null;
  pending_proposal_count: number | null;
  pending_feedback_count: number | null;
  linked_existing_feedback_count: number | null;
  created_need_count: number | null;
  no_need_feedback_count: number | null;
}
