import type { FeedbackSourceLocation } from "./feedback";
export interface ImportPreviewRow {
  id: string;
  fields: { content: string; source: string | null; user_segment: string | null; context: string | null; notes: string | null; feedback_date: string | null };
  location: FeedbackSourceLocation;
  warnings: string[];
  selected: boolean;
}
export interface ImportPreviewDto {
  document_id?: string | null;
  preview_token: string; filename: string; format: "CSV" | "XLSX" | "DOCX" | "PDF";
  expires_at: string; rows: ImportPreviewRow[]; warnings: string[]; extraction_version: string;
}
export interface ImportConfirmationRequest {
  preview_token: string; original_rows: ImportPreviewRow[];
  edits: Array<{ row_id: string; content: string }>;
}
