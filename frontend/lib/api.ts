import type {
  ComplianceResponse,
  DocumentListResponse,
  HealthResponse,
  IngestResponse,
  PageResponse,
} from "./types";

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000").replace(
  /\/$/,
  "",
);

const API_PREFIX = "/api/v1";

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

function url(path: string): string {
  return `${API_BASE}${API_PREFIX}${path}`;
}

async function readError(response: Response): Promise<string> {
  try {
    const payload = (await response.json()) as { detail?: unknown; message?: unknown };
    const detail = payload.detail ?? payload.message;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((item) => {
          if (typeof item === "string") return item;
          if (item && typeof item === "object" && "msg" in item) {
            return String((item as { msg: unknown }).msg);
          }
          return JSON.stringify(item);
        })
        .join("; ");
    }
    if (detail) return JSON.stringify(detail);
  } catch {
    // Fall through to status text.
  }
  return response.statusText || `Request failed with status ${response.status}`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url(path), {
    ...init,
    cache: "no-store",
    headers: {
      Accept: "application/json",
      ...(init?.headers ?? {}),
    },
  });
  if (!response.ok) {
    throw new ApiError(response.status, await readError(response));
  }
  return (await response.json()) as T;
}

export async function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  // Health is mounted at the service root, outside /api/v1.
  const response = await fetch(`${API_BASE}/health`, {
    signal,
    cache: "no-store",
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    throw new ApiError(response.status, await readError(response));
  }
  return (await response.json()) as HealthResponse;
}

export async function listDocuments(signal?: AbortSignal): Promise<DocumentListResponse> {
  return request<DocumentListResponse>("/documents?limit=100&offset=0", { signal });
}

export async function ingestDocument(file: File, signal?: AbortSignal): Promise<IngestResponse> {
  const body = new FormData();
  body.append("file", file);
  return request<IngestResponse>("/documents/ingest", {
    method: "POST",
    body,
    signal,
  });
}

export interface EvaluateInput {
  query: string;
  docIds: string[];
  threadId?: string | null;
}

export async function evaluateCompliance(
  input: EvaluateInput,
  signal?: AbortSignal,
): Promise<ComplianceResponse> {
  return request<ComplianceResponse>("/compliance/evaluate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      query: input.query,
      doc_ids: input.docIds.length ? input.docIds : null,
      thread_id: input.threadId || null,
      include_trace: true,
    }),
    signal,
  });
}

export async function getPage(
  docId: string,
  page: number,
  signal?: AbortSignal,
): Promise<PageResponse> {
  return request<PageResponse>(`/documents/${encodeURIComponent(docId)}/pages/${page}`, {
    signal,
  });
}

export function pageImageUrl(docId: string, page: number, dpi = 144): string {
  return url(`/documents/${encodeURIComponent(docId)}/pages/${page}/image?dpi=${dpi}`);
}

export function sourceFileUrl(docId: string): string {
  return url(`/documents/${encodeURIComponent(docId)}/file`);
}

export function documentPreviewUrl(docId: string): string {
  return url(`/documents/${encodeURIComponent(docId)}/preview`);
}

export function apiBaseUrl(): string {
  return API_BASE;
}
