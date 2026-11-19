import { apiRequest, type DataResponse, type ListResponse } from "./api";
import type { ExcludedFeedbackDto, ExclusionFilters } from "../types/excludedFeedback";
const path = (project: string) => `/api/v1/projects/${encodeURIComponent(project)}/feedback/exclusions`;
export function listExcludedFeedback(project: string, page: number, filters: ExclusionFilters) {
  const query = new URLSearchParams({ page: String(page), page_size: "20" });
  for (const [key, value] of Object.entries(filters)) if (value) query.set(key, value);
  return apiRequest<ListResponse<ExcludedFeedbackDto>>(`${path(project)}?${query}`);
}
export async function getExcludedFeedback(project: string, feedbackId: string) {
  return (await apiRequest<DataResponse<ExcludedFeedbackDto>>(`${path(project)}/${encodeURIComponent(feedbackId)}`)).data;
}
