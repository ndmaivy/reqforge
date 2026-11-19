import { apiRequest, type DataResponse, type ListResponse } from "./api";
import type { ConflictEvent, ConflictResolution, ConflictState } from "../types/conflictReview";
const path = (project: string) => `/api/v1/projects/${encodeURIComponent(project)}/feedback/contradiction-reviews`;
export async function previewConflict(project: string, a: string, b: string): Promise<ConflictState> {
  const query = new URLSearchParams({ feedback_a_id: a, feedback_b_id: b });
  return (await apiRequest<DataResponse<ConflictState>>(`${path(project)}/preview?${query}`)).data;
}
export async function resolveConflict(project: string, a: string, b: string, token: string, resolution: ConflictResolution, note: string): Promise<ConflictState> {
  return (await apiRequest<DataResponse<ConflictState>>(`${path(project)}/resolve`, { method: "POST", body: JSON.stringify({
    feedback_a_id: a, feedback_b_id: b, expected_token: token, resolution, review_note: note.trim() || null,
  }) })).data;
}
export function listConflictCases(project: string, page = 1) {
  return apiRequest<ListResponse<Pick<ConflictState, "case_id" | "revision" | "status" | "latest_event">>>(`${path(project)}?page=${page}&page_size=20`);
}
export function conflictHistory(project: string, id: string, page = 1) {
  return apiRequest<ListResponse<ConflictEvent>>(`${path(project)}/${encodeURIComponent(id)}?page=${page}&page_size=20`);
}
