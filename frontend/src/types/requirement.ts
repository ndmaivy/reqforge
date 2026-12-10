import type { Requirement } from "../app/data/mockData";

export type RequirementStatusDto = "DRAFT" | "NEEDS_REVIEW" | "APPROVED" | "REJECTED" | "ARCHIVED";
export type RequirementTypeDto = "FUNCTIONAL" | "USABILITY" | "INTERACTION" | "ACCESSIBILITY" | "NON_FUNCTIONAL";
export type RequirementGeneratedByDto = "AI" | "HUMAN";
export type RequirementSourceTypeDto =
  | "AI_FROM_USER_NEED"
  | "MANUAL"
  | "STAKEHOLDER"
  | "POLICY"
  | "COMPLIANCE"
  | "EXISTING_SPECIFICATION"
  | "TECHNICAL_CONSTRAINT"
  | "OTHER";

export interface RequirementDto {
  id: string;
  project_id: string;
  title: string;
  description: string;
  type: RequirementTypeDto;
  status: RequirementStatusDto;
  generated_by: RequirementGeneratedByDto;
  source_type: RequirementSourceTypeDto;
  source_reference: string | null;
  additional_context: string | null;
  source_analysis_run_id: string | null;
  reviewed_by_id: string | null;
  review_note: string | null;
  acknowledged_outdated_validation: boolean;
  acknowledged_open_high_issues: boolean;
  reviewed_at: string | null;
  confidence: number | string | null;
  created_at: string;
  updated_at: string;
  current_version_id?: string | null;
  current_version_number?: number | null;
  recorded_edit_count?: number | null;
  version_history_status?: string;
  content_etag?: string;
}

export interface RequirementNeedEvidenceDto {
  id: string;
  title: string;
  description: string;
  status: "CANDIDATE" | "CONFIRMED" | "REJECTED";
}

export interface RequirementIssueDto {
  id: string;
  requirement_id: string;
  issue_type: string;
  severity: "LOW" | "MEDIUM" | "HIGH";
  description: string;
  evidence: string | null;
  suggestion: string | null;
  suggested_change: string | null;
  suggested_requirement: string | null;
  confidence: number | string | null;
  status: "OPEN" | "RESOLVED" | "DISMISSED";
  source_analysis_run_id: string | null;
  resolved_at: string | null;
  resolved_by_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface RequirementRevisionSuggestionDto {
  current_requirement: string;
  suggested_requirement: string;
  addressed_issues: string[];
  conflict: string | null;
}

export interface RequirementDetailDto extends RequirementDto {
  needs: RequirementNeedEvidenceDto[];
  issues: RequirementIssueDto[];
  validation_outdated: boolean;
  latest_validation_run_id: string | null;
  validation_evidence: RequirementValidationEvidenceDto[];
}

export interface RequirementCreateRequest {
  source_document_id?: string | null;
  title: string;
  description: string;
  type: RequirementTypeDto;
  need_ids: string[];
  source_type?: RequirementSourceTypeDto;
  source_reference?: string | null;
  additional_context?: string | null;
}

export interface RequirementUpdateRequest {
  title?: string;
  description?: string;
  type?: RequirementTypeDto;
  source_type?: RequirementSourceTypeDto;
  source_reference?: string | null;
  additional_context?: string | null;
}

export interface RequirementApprovalRequest {
  acknowledge_outdated_validation: boolean;
  acknowledge_open_high_issues: boolean;
  review_note?: string | null;
}

export interface RequirementFeedbackEvidenceDto {
  id: string;
  content: string;
  source: string | null;
  feedback_date: string | null;
}

export interface RequirementEvidenceDto {
  requirement_id: string;
  needs: RequirementNeedEvidenceDto[];
  feedback: RequirementFeedbackEvidenceDto[];
}

export type ValidationEvidenceOriginDto = "GROUPING_EVIDENCE" | "VALIDATION_EVIDENCE";
export type ValidationEvidenceRelationDto = "SUPPORTS" | "CONTRADICTS" | "IRRELEVANT";

export interface RequirementValidationEvidenceDto {
  feedback_id: string;
  evidence_origin: ValidationEvidenceOriginDto;
  retrieval_rank: number | null;
  retrieval_score: number | string | null;
  validation_relation: ValidationEvidenceRelationDto | null;
  validation_rationale: string | null;
  feedback_status: "NEW" | "ANALYZED" | "ARCHIVED" | null;
  feedback_content: string | null;
  snapshot_available: boolean;
}

export interface RequirementViewModel extends Requirement {
  confidenceScore: number | null;
  contentETag: string | null;
  currentVersionNumber: number | null;
  versionHistoryStatus: string;
  sourceNeedIds: string[];
  createdAt: string;
  updatedAt: string;
  validationOutdated: boolean;
  latestValidationRunId: string | null;
  validationEvidence: RequirementValidationEvidenceDto[];
}

export interface RequirementVersionDto {
  id: string;
  project_id: string;
  requirement_id: string;
  version_number: number;
  snapshot_schema_version: string;
  content_snapshot: Record<string, unknown>;
  content_hash: string;
  validation_fingerprint: string;
  validation_fingerprint_version: string;
  change_kind: string;
  actor_type: string;
  actor_user_id: string | null;
  initiated_by_user_id: string | null;
  change_analysis_run_id: string | null;
  proposal_source_analysis_run_id: string | null;
  changed_fields: string[];
  change_note: string | null;
  recorded_at: string;
}

export interface RequirementVersionComparisonDto {
  requirement_id: string;
  from_version: number;
  to_version: number;
  differences: Array<{ field: string; before: unknown; after: unknown }>;
}
