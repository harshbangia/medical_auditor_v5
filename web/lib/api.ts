import { authHeaders, clearSession } from "./auth";
import type {
  AdminMetrics,
  AuditJobStatus,
  AuditReport,
  CaseDocumentPackage,
  CaseStatistics,
  HistoryItem,
  LoginResponse,
  User,
} from "./types";

const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "/api";

export class ApiError extends Error {
  status: number;
  detail?: string;

  constructor(status: number, message: string, detail?: string) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

async function handle<T>(res: Response): Promise<T> {
  const contentType = res.headers.get("content-type") || "";
  const isJson = contentType.includes("application/json");
  const body = isJson ? await res.json().catch(() => ({})) : {};

  if (res.status === 401) {
    clearSession();
    if (typeof window !== "undefined") {
      window.location.href = "/login";
    }
    throw new ApiError(401, "Session expired");
  }

  if (!res.ok) {
    const detail =
      (body as { detail?: string }).detail ||
      (body as { error?: string }).error ||
      res.statusText;
    // Prefer server detail for ask-session misses (404 "Ask session…") over generic text.
    throw new ApiError(res.status, detail || "Request failed", detail);
  }

  return body as T;
}

export async function login(email: string, password: string): Promise<LoginResponse> {
  const res = await fetch(`${API_BASE}/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  return handle<LoginResponse>(res);
}

export async function getMe(): Promise<User> {
  const res = await fetch(`${API_BASE}/me`, { headers: authHeaders() });
  return handle<User>(res);
}

export async function listGuidelines(refresh = false): Promise<string[]> {
  const res = await fetch(
    `${API_BASE}/guidelines${refresh ? "?refresh=true" : ""}`,
    { headers: authHeaders() },
  );
  const data = await handle<{ guidelines: string[] }>(res);
  return data.guidelines || [];
}

export async function startAudit(
  files: File[],
  guidelines: string[],
): Promise<{ job_id: string }> {
  const form = new FormData();
  files.forEach((f) => form.append("files", f));
  guidelines.forEach((g) => form.append("guidelines", g));

  const res = await fetch(`${API_BASE}/audit`, {
    method: "POST",
    headers: authHeaders(),
    body: form,
  });
  const data = await handle<{ job_id: string }>(res);
  return data;
}

export async function getAuditStatus(jobId: string): Promise<AuditJobStatus> {
  const res = await fetch(`${API_BASE}/audit/status/${jobId}`, {
    headers: authHeaders(),
  });
  return handle<AuditJobStatus>(res);
}

export async function previewDocuments(files: File[]): Promise<{
  documents: Array<{
    original_filename: string;
    category: string;
    sheet_count: number;
    sequence: number;
  }>;
  sheet_count: number;
}> {
  const form = new FormData();
  files.forEach((file) => form.append("files", file));
  const res = await fetch(`${API_BASE}/documents/preview`, {
    method: "POST",
    headers: authHeaders(),
    body: form,
  });
  return handle(res);
}

export async function getCaseDocuments(auditId: number): Promise<CaseDocumentPackage> {
  const res = await fetch(`${API_BASE}/audits/${auditId}/documents`, {
    headers: authHeaders(),
  });
  return handle<CaseDocumentPackage>(res);
}

export async function downloadCaseFile(url: string, fallbackName: string): Promise<void> {
  const res = await fetch(url, { headers: authHeaders() });
  if (!res.ok) {
    throw new ApiError(res.status, "Download failed");
  }
  const blob = await res.blob();
  const disposition = res.headers.get("content-disposition") || "";
  const match = disposition.match(/filename="?([^"]+)"?/i);
  const name = match?.[1] || fallbackName;
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = name;
  anchor.click();
  URL.revokeObjectURL(objectUrl);
}

export async function getCaseStatistics(): Promise<CaseStatistics> {
  const res = await fetch(`${API_BASE}/statistics`, { headers: authHeaders() });
  return handle<CaseStatistics>(res);
}

export async function stopAudit(auditId: number): Promise<{ id: number; status: string }> {
  const res = await fetch(`${API_BASE}/audits/${auditId}/stop`, {
    method: "POST",
    headers: authHeaders(),
  });
  return handle<{ id: number; status: string }>(res);
}

export async function deleteAudit(auditId: number): Promise<{ id: number; deleted: boolean }> {
  const res = await fetch(`${API_BASE}/audits/${auditId}`, {
    method: "DELETE",
    headers: authHeaders(),
  });
  return handle<{ id: number; deleted: boolean }>(res);
}

export function caseDocumentDownloadUrl(auditId: number, documentId: number): string {
  return `${API_BASE}/audits/${auditId}/documents/${documentId}/download`;
}

export function caseDocumentsZipUrl(auditId: number): string {
  return `${API_BASE}/audits/${auditId}/documents.zip`;
}

export async function getHistory(): Promise<HistoryItem[]> {
  const res = await fetch(`${API_BASE}/history`, { headers: authHeaders() });
  return handle<HistoryItem[]>(res);
}

export async function getAuditReport(auditId: number): Promise<AuditReport> {
  const res = await fetch(`${API_BASE}/audits/${auditId}`, { headers: authHeaders() });
  const data = await handle<{ report?: AuditReport }>(res);
  return data.report || {};
}

export async function generatePdf(
  report: AuditReport,
  reportType: "medical" | "inspection" = "medical",
): Promise<Blob> {
  const res = await fetch(`${API_BASE}/generate-pdf?report_type=${reportType}`, {
    method: "POST",
    headers: { ...authHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify(report),
  });
  if (!res.ok) {
    throw new ApiError(res.status, "PDF generation failed");
  }
  return res.blob();
}

export async function getAdminMetrics(): Promise<AdminMetrics> {
  const res = await fetch(`${API_BASE}/admin/metrics`, { headers: authHeaders() });
  return handle<AdminMetrics>(res);
}

export async function createUser(
  email: string,
  password: string,
  role = "user",
): Promise<User> {
  const res = await fetch(`${API_BASE}/admin/users`, {
    method: "POST",
    headers: { ...authHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify({ email, password, role }),
  });
  return handle<User>(res);
}

export async function setUserActive(userId: number, isActive: boolean) {
  const res = await fetch(`${API_BASE}/admin/users/${userId}`, {
    method: "PATCH",
    headers: { ...authHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify({ is_active: isActive }),
  });
  return handle(res);
}

export async function askFollowUp(
  question: string,
  sessionId: string,
): Promise<{
  mode?: string;
  question?: string;
  answer?: string;
  justification?: string;
  evidence_used?: string[];
  qa_section?: Array<{ question?: string; answer?: string; justification?: string }>;
}> {
  const form = new FormData();
  form.append("question", question);
  form.append("session_id", sessionId);

  const res = await fetch(`${API_BASE}/audit`, {
    method: "POST",
    headers: authHeaders(),
    body: form,
  });
  return handle(res);
}

