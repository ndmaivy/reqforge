import type { ImportPreviewDto, ImportConfirmationRequest } from "../types/importPreview";
import { ApiError, apiRequest } from "./api";
import type { FeedbackContradictionsResponse } from "../types/feedbackContradictions";
import type { DataResponse, ListResponse } from "./api";
import type {
  FeedbackCreateRequest,
  FeedbackListFilters,
  ImportHistoryFilters,
  FeedbackDto,
  FeedbackImportResult,
  FeedbackImportBatchDto,
  FeedbackImportBatchMemberDto,
  FeedbackImportBatchDetailDto,
  SimilarFeedbackDto,
  FeedbackUpdateRequest,
} from "../types/feedback";

function projectFeedbackPath(projectId: string): string {
  return `/api/v1/projects/${encodeURIComponent(projectId)}/feedback`;
}

export async function listFeedbackContradictions(projectId: string, page = 1): Promise<FeedbackContradictionsResponse> {
  return apiRequest<FeedbackContradictionsResponse>(
    `${projectFeedbackPath(projectId)}/potential-contradictions?page=${page}&page_size=20`,
  );
}

export async function listFeedback(
  projectId: string,
  page = 1,
  pageSize = 100,
  filters: FeedbackListFilters = {},
): Promise<ListResponse<FeedbackDto> & { filter_version?: string }> {
  const params = new URLSearchParams({ page: String(page), page_size: String(pageSize) });
  Object.entries(filters).forEach(([key, value]) => {
    if (value) params.set(key, value);
  });
  return apiRequest<ListResponse<FeedbackDto> & { filter_version?: string }>(
    `${projectFeedbackPath(projectId)}?${params.toString()}`,
  );
}

export async function listSimilarFeedback(
  projectId: string,
  feedbackId: string,
): Promise<SimilarFeedbackDto[]> {
  const response = await apiRequest<DataResponse<SimilarFeedbackDto[]>>(
    `${projectFeedbackPath(projectId)}/${encodeURIComponent(feedbackId)}/similar`,
  );
  return response.data;
}

export async function createFeedback(
  projectId: string,
  payload: FeedbackCreateRequest,
): Promise<FeedbackDto> {
  const response = await apiRequest<DataResponse<FeedbackDto>>(
    projectFeedbackPath(projectId),
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
  );
  return response.data;
}

export async function previewFeedbackImport(projectId: string, file: File, pdfOcr = false) {
  const body = new FormData(); body.append("file", file);
  return (await apiRequest<DataResponse<ImportPreviewDto>>(`${projectFeedbackPath(projectId)}/import/preview${pdfOcr ? "?pdf_ocr=true" : ""}`, { method: "POST", body })).data;
}
export async function confirmFeedbackImport(projectId: string, payload: ImportConfirmationRequest) {
  return (await apiRequest<DataResponse<FeedbackImportResult>>(`${projectFeedbackPath(projectId)}/import/confirm`, { method: "POST", body: JSON.stringify(payload) })).data;
}

export async function getFeedback(projectId: string, feedbackId: string): Promise<FeedbackDto> {
  const response = await apiRequest<DataResponse<FeedbackDto>>(
    `${projectFeedbackPath(projectId)}/${encodeURIComponent(feedbackId)}`,
  );
  return response.data;
}

export async function updateFeedback(
  projectId: string,
  feedbackId: string,
  payload: FeedbackUpdateRequest,
): Promise<FeedbackDto> {
  const response = await apiRequest<DataResponse<FeedbackDto>>(
    `${projectFeedbackPath(projectId)}/${encodeURIComponent(feedbackId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
  );
  return response.data;
}

export async function archiveFeedback(
  projectId: string,
  feedbackId: string,
): Promise<FeedbackDto> {
  const response = await apiRequest<DataResponse<FeedbackDto>>(
    `${projectFeedbackPath(projectId)}/${encodeURIComponent(feedbackId)}/archive`,
    { method: "POST" },
  );
  return response.data;
}

export async function deleteFeedback(projectId: string, feedbackId: string): Promise<void> {
  await apiRequest<void>(`${projectFeedbackPath(projectId)}/${encodeURIComponent(feedbackId)}`, { method: "DELETE" });
}

export async function listFeedbackImportBatches(projectId: string, page = 1, filters: ImportHistoryFilters = {}) {
  const params = new URLSearchParams({ page: String(page), page_size: "20" });
  Object.entries(filters).forEach(([key, value]) => { if (value) params.set(key, value); });
  const response = await apiRequest<ListResponse<FeedbackImportBatchDto> & { filter_version?: string }>(
    `${projectFeedbackPath(projectId)}/import-batches?${params}`,
  );
  if (Object.values(filters).some(Boolean) && response.filter_version !== "ingestion_v1") throw new ApiError("Filter contract unavailable", "FILTER_CONTRACT_UNAVAILABLE", null);
  return response;
}
export async function getFeedbackImportBatch(projectId: string, batchId: string) {
  const response = await apiRequest<DataResponse<FeedbackImportBatchDetailDto>>(
    `${projectFeedbackPath(projectId)}/import-batches/${encodeURIComponent(batchId)}`,
  );
  return response.data;
}
export async function undoFeedbackImportBatch(projectId: string, batchId: string) {
  const response = await apiRequest<DataResponse<FeedbackImportBatchDetailDto>>(
    `${projectFeedbackPath(projectId)}/import-batches/${encodeURIComponent(batchId)}/undo`,
    { method: "POST" },
  );
  return response.data;
}

export async function listFeedbackImportBatchMembers(projectId: string, batchId: string, page = 1) {
  return apiRequest<ListResponse<FeedbackImportBatchMemberDto>>(
    `${projectFeedbackPath(projectId)}/import-batches/${encodeURIComponent(batchId)}/feedback?page=${page}&page_size=20`,
  );
}
