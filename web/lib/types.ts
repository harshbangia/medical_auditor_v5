export type User = {
  id: number;
  email: string;
  role: string;
  is_active: boolean;
};

export type LoginResponse = {
  access_token: string;
  token_type: string;
  user: User;
};

export type AuditJobStatus = {
  job_id: string;
  status: "queued" | "running" | "completed" | "failed" | "stopped";
  phase?: string;
  progress?: number;
  message?: string;
  result?: AuditReport;
  error?: string;
  audit_id?: number;
};

export type CaseDocumentItem = {
  id?: number;
  sequence?: number;
  original_filename: string;
  category: string;
  category_folder?: string;
  sheet_count: number;
  download_filename?: string;
};

export type CaseDocumentPackage = {
  audit_id: number;
  patient_name?: string;
  sheet_count?: number;
  duration_seconds?: number | null;
  available: boolean;
  documents: CaseDocumentItem[];
};

export type CaseStatistic = {
  id: number;
  audit_ref?: string;
  patient_name?: string;
  user_email?: string;
  status?: string;
  file_count?: number;
  sheet_count?: number | null;
  duration_seconds?: number | null;
  created_at?: string;
  completed_at?: string;
};

export type CaseStatistics = {
  scope: string;
  case_count: number;
  completed_count: number;
  total_sheets: number;
  average_duration_seconds: number | null;
  cases: CaseStatistic[];
};

export type AuditReport = Record<string, unknown>;

export type HistoryItem = {
  id: number;
  audit_ref?: string;
  patient_name?: string;
  created_at?: string;
  file_count?: number;
  report?: AuditReport;
};

export type AdminMetrics = {
  total_users: number;
  total_logins: number;
  total_cases: number;
  completed_cases: number;
  per_user: Array<{
    id: number;
    email: string;
    role: string;
    is_active: boolean;
    login_count: number;
    cases_started: number;
    cases_completed: number;
  }>;
};
