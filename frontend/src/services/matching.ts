import { apiRequest } from "./api";
import type { DataResponse, ListResponse } from "./api";
import type { MatchingProposalDto, MatchingResolveRequest, MatchingStatus } from "../types/matching";

function path(projectId: string) {
  return `/api/v1/projects/${encodeURIComponent(projectId)}/matching-proposals`;
}
export async function listMatchingProposals(projectId: string, filters: {
  page?: number; pageSize?: number; status?: MatchingStatus; analysisRunId?: string; feedbackId?: string;
} = {}, signal?: AbortSignal): Promise<ListResponse<MatchingProposalDto>> {
  const params = new URLSearchParams({ page: String(filters.page ?? 1), page_size: String(filters.pageSize ?? 20) });
  if (filters.status) params.set("status", filters.status);
  if (filters.analysisRunId) params.set("analysis_run_id", filters.analysisRunId);
  if (filters.feedbackId) params.set("feedback_id", filters.feedbackId);
  return apiRequest(`${path(projectId)}?${params}`, { signal });
}
export async function getMatchingProposal(projectId: string, id: string, signal?: AbortSignal): Promise<MatchingProposalDto> {
  const response = await apiRequest<DataResponse<MatchingProposalDto>>(`${path(projectId)}/${encodeURIComponent(id)}`, { signal });
  return response.data;
}
export async function resolveMatchingProposal(projectId: string, id: string, payload: MatchingResolveRequest): Promise<MatchingProposalDto> {
  const response = await apiRequest<DataResponse<MatchingProposalDto>>(`${path(projectId)}/${encodeURIComponent(id)}/resolve`, {
    method: "POST", body: JSON.stringify(payload),
  });
  return response.data;
}
