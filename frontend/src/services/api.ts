/// <reference types="vite/client" />

const configuredApiBaseUrl = import.meta.env.VITE_API_BASE_URL?.trim();

if (!configuredApiBaseUrl) {
  throw new Error(
    "VITE_API_BASE_URL is required. Set it to the public ReqForge API origin before starting the frontend.",
  );
}

const API_BASE_URL = configuredApiBaseUrl.replace(/\/+$/, "");
const ACCESS_TOKEN_STORAGE_KEY = "reqforge.access_token";

export const UNAUTHORIZED_EVENT = "reqforge:unauthorized";

export function getAccessToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(ACCESS_TOKEN_STORAGE_KEY);
}

export function setAccessToken(accessToken: string): void {
  window.localStorage.setItem(ACCESS_TOKEN_STORAGE_KEY, accessToken);
}

export function clearAccessToken(): void {
  if (typeof window !== "undefined") {
    window.localStorage.removeItem(ACCESS_TOKEN_STORAGE_KEY);
  }
}

export interface DataResponse<T> {
  data: T;
}

export interface PageMeta {
  page: number;
  page_size: number;
  total: number;
}

export interface ListResponse<T> {
  data: T[];
  meta: PageMeta;
}

interface ErrorResponse {
  error?: {
    code?: string;
    message?: string;
    details?: unknown;
  };
}

export class ApiError extends Error {
  readonly code: string;
  readonly status: number | null;
  readonly details: unknown;

  constructor(message: string, code: string, status: number | null, details: unknown = null) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

async function readResponseBody(response: Response): Promise<unknown> {
  const text = await response.text();
  if (!text) return null;

  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

export async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  const accessToken = getAccessToken();
  if (accessToken && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }
  if (init.body && !(init.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { ...init, headers });
  } catch (error) {
    throw new ApiError(
      "Cannot connect to the ReqForge API. Check that the backend is running.",
      "NETWORK_ERROR",
      null,
      error,
    );
  }

  const body = await readResponseBody(response);
  if (!response.ok) {
    if (response.status === 401) {
      clearAccessToken();
      window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
    }
    const apiError = typeof body === "object" && body !== null ? (body as ErrorResponse).error : undefined;
    throw new ApiError(
      apiError?.message || `Request failed with status ${response.status}`,
      apiError?.code || "HTTP_ERROR",
      response.status,
      apiError?.details,
    );
  }

  return body as T;
}

export async function apiDownload(path: string): Promise<void> {
  const headers = new Headers({ Accept: "text/csv" });
  const accessToken = getAccessToken();
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { headers });
  } catch (error) {
    throw new ApiError(
      "Cannot connect to the ReqForge API. Check that the backend is running.",
      "NETWORK_ERROR",
      null,
      error,
    );
  }

  if (!response.ok) {
    const body = await readResponseBody(response);
    if (response.status === 401) {
      clearAccessToken();
      window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
    }
    const apiError = typeof body === "object" && body !== null ? (body as ErrorResponse).error : undefined;
    throw new ApiError(
      apiError?.message || `Request failed with status ${response.status}`,
      apiError?.code || "HTTP_ERROR",
      response.status,
      apiError?.details,
    );
  }

  const contentDisposition = response.headers.get("Content-Disposition") || "";
  const filename = /filename="?([^";]+)"?/.exec(contentDisposition)?.[1] || "requirements.csv";
  const objectUrl = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(objectUrl);
}

export function getErrorMessage(error: unknown, fallback: string): string {
  const message = error instanceof Error ? error.message : "";
  const normalized = message.toLowerCase();
  if (normalized.includes("aiprovider") || normalized.includes("ai provider") || normalized.includes("invalid response")) {
    return "Dịch vụ AI trả về kết quả không hợp lệ. Vui lòng thử lại.";
  }
  if (normalized.includes("timeout") || normalized.includes("timed out")) {
    return "Tác vụ mất quá nhiều thời gian. Vui lòng kiểm tra lại sau.";
  }
  if (normalized.includes("network") || normalized.includes("cannot connect")) {
    return "Không thể kết nối đến máy chủ. Vui lòng thử lại.";
  }
  return message || fallback;
}

// Binary source routes remain JWT-authenticated; no token is put into a URL.
export async function apiBlob(path: string, signal?: AbortSignal): Promise<Blob> {
  const headers = new Headers();
  const token = getAccessToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  let response: Response;
  try { response = await fetch(`${API_BASE_URL}${path}`, { headers, signal, cache: "no-store" }); }
  catch (error) {
    if (signal?.aborted) throw error;
    throw new ApiError("Không thể tải tài liệu nguồn.", "NETWORK_ERROR", null);
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null) as ErrorResponse | null;
    if (response.status === 401) {
      clearAccessToken(); window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
    }
    throw new ApiError(body?.error?.message ?? "Không thể mở tài liệu nguồn.", body?.error?.code ?? "HTTP_ERROR", response.status, body?.error?.details);
  }
  return response.blob();
}
