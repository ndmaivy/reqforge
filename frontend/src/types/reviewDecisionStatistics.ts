export type ReviewSubjectType = "USER_NEED" | "REQUIREMENT";
export type ConfidenceBand = "LOW" | "MEDIUM" | "HIGH" | "NULL";

export interface EventConfidenceBucket {
  band: ConfidenceBand;
  event_count: number;
  accepted_events: number;
  rejected_events: number;
  reopened_events: number;
}

export interface ProposalConfidenceBucket {
  band: ConfidenceBand;
  proposal_count: number;
  accepted_proposals: number;
  rejected_proposals: number;
  awaiting_review_proposals: number;
}

export interface ReviewDecisionStatistics {
  project_id: string;
  subject_type: ReviewSubjectType | null;
  confidence_thresholds: { low_below: number; high_from: number };
  event_period: { from: string | null; to: string | null };
  proposal_scope: "ALL_TIME";
  proposal_identity: "SUBJECT_TYPE_AND_SUBJECT_ID";
  event_level: {
    total_events: number;
    accepted_events: number;
    rejected_events: number;
    reopened_events: number;
    confidence_null_events: number;
    acceptance_rate: number | null;
    by_confidence: EventConfidenceBucket[];
  };
  proposal_level: {
    total_ai_proposals: number;
    non_ai_or_unattributed_current_entities: number;
    reviewed_proposals: number;
    proposals_without_recorded_review: number;
    review_coverage: number | null;
    accepted_proposals: number;
    rejected_proposals: number;
    awaiting_review_proposals: number;
    reviewed_confidence_null_proposals: number;
    acceptance_rate: number | null;
    by_first_review_confidence: ProposalConfidenceBucket[];
  };
  limitations: string[];
}
