export interface FeedbackSourceMetadata {
  schema_version: 1;
  reference_code?: string | null;
  survey_name?: string | null;
  question_code?: string | null;
  session_code?: string | null;
  product_version?: string | null;
  platform?: "WEB" | "MOBILE" | "DESKTOP" | "OTHER" | null;
  rating?: number | null;
}

export type FeedbackStatusDto = "NEW" | "ANALYZED" | "ARCHIVED";

export interface FeedbackDto {
  id: string;
  project_id: string;
  content: string;
  source: string | null;
  source_metadata?: FeedbackSourceMetadata | null;
  source_metadata_editable?: boolean | null;
  source_metadata_edit_block_reason?: string | null;
  source_document?: import("../services/sourceDocuments").SourceDocument | null;
  source_document_attachable?: boolean | null;
  user_segment: string | null;
  context: string | null;
  notes: string | null;
  feedback_date: string | null;
  category: string | null;
  is_noise: boolean;
  status: FeedbackStatusDto;
  public_form_id: string | null;
  submitted_by_id: string | null;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
  import_batch_id?: string | null;
  recorded_at?: string | null;
  origin?: FeedbackOriginDto | null;
  exclusion?: { event_id: string; created_at: string } | null;
  grouped_needs?: Array<{ need_id: string; need_title: string; linked_at: string }>;
}

export interface FeedbackCreateRequest {
  content: string;
  source?: string | null;
  source_metadata?: FeedbackSourceMetadata | null;
  source_document_id?: string | null;
  user_segment?: string | null;
  context?: string | null;
  notes?: string | null;
  feedback_date?: string | null;
  category?: string | null;
}

export interface FeedbackUpdateRequest {
  content?: string;
  source?: string | null;
  source_metadata?: FeedbackSourceMetadata | null;
  source_document_id?: string | null;
  user_segment?: string | null;
  context?: string | null;
  notes?: string | null;
  feedback_date?: string | null;
  category?: string | null;
  is_noise?: boolean;
}

export interface SimilarFeedbackDto {
  feedback: FeedbackDto;
  score: number | string;
  analysis_run_id: string | null;
}

export interface FeedbackImportResult {
  import_batch_id?: string;
  imported_count: number;
  feedback_ids: string[];
}

export interface FeedbackImportBatchDto {
  id: string;
  project_id: string;
  filename: string;
  imported_by_id: string;
  imported_count: number;
  created_at: string;
  status: "ACTIVE" | "UNDONE";
  undone_at: string | null;
  undone_by_id: string | null;
}
export interface FeedbackImportBatchDetailDto extends FeedbackImportBatchDto {
  feedback_ids: string[];
}

export interface FeedbackImportBatchMemberDto {
  feedback_id: string;
  feedback: FeedbackDto | null;
}

export interface FeedbackSourceLocation {
  format: "CSV" | "XLSX" | "DOCX" | "PDF";
  page?: number | null; paragraph?: number | null; table?: number | null;
  row?: number | null; column?: number | null; sheet?: string | null;
  line_start?: number | null; line_end?: number | null;
}
export interface FeedbackOriginDto {
  kind: "FILE_IMPORT" | "MANUAL" | "PUBLIC_FORM" | "UNKNOWN";
  import_batch?: FeedbackImportBatchDto | null;
  batch_position?: number | null;
  location?: FeedbackSourceLocation | null;
  extracted_content?: string | null;
  was_edited?: boolean | null;
}

export interface FeedbackListFilters {
  channel?: string;
  status?: string;
  source?: string;
  category?: string;
  search?: string;
  recorded_from?: string;
  recorded_before?: string;
  import_batch_id?: string;
  origin_kind?: FeedbackOriginDto["kind"];
  tab?: "ACTIVE" | "ARCHIVED";
}
export interface ImportHistoryFilters {
  recorded_from?: string;
  recorded_before?: string;
  filename?: string;
  status?: "ACTIVE" | "UNDONE";
}
