import { apiBlob, apiRequest, type DataResponse, type ListResponse } from "./api";

export interface SourceGeometry {
  trusted: boolean; rects: number[][]; reason?: string; method?: string;
  width?: number; height?: number; rotation?: number;
}
export interface SourceCitation {
  document_id: string; anchor_id?: string; filename: string; sha256: string;
  mime_type: string; page: number | null; quote: string | null;
  geometry: SourceGeometry; binding: string; feedback_id?: string;
}
export interface SourceDocument {
  id: string; filename: string; sha256: string; mime_type: string; byte_size: number;
  status: string; expires_at: string | null;
  project_id?: string; uploaded_by_id?: string; created_at?: string;
}
export function documentPath(projectId: string, id = "") {
  return `/api/v1/projects/${encodeURIComponent(projectId)}/documents${id ? `/${encodeURIComponent(id)}` : ""}`;
}
export async function sourceCitations(projectId: string, subject: Record<string, string>) {
  return (await apiRequest<DataResponse<SourceCitation[]>>(`/api/v1/projects/${encodeURIComponent(projectId)}/source-citations?${new URLSearchParams(subject)}`)).data;
}
export async function listSourceDocuments(projectId: string, page = 1) {
  return apiRequest<ListResponse<SourceDocument>>(`${documentPath(projectId)}?page=${page}&page_size=20`);
}
export async function getSourceDocument(projectId: string, id: string) {
  return (await apiRequest<DataResponse<SourceDocument>>(documentPath(projectId, id))).data;
}
export async function uploadSourceDocument(projectId: string, file: File) {
  const body = new FormData(); body.append("file", file);
  return (await apiRequest<DataResponse<SourceDocument>>(documentPath(projectId), { method: "POST", body })).data;
}
export async function cancelSourcePreview(projectId: string, id: string) {
  await apiRequest(`${documentPath(projectId, id)}/staging`, { method: "DELETE" });
}
export function sourcePage(projectId: string, citation: SourceCitation, signal?: AbortSignal) {
  return apiBlob(`${documentPath(projectId, citation.document_id)}/pages/${citation.page ?? 1}`, signal);
}
export function sourceOriginal(projectId: string, id: string) {
  return apiBlob(`${documentPath(projectId, id)}/content`);
}
