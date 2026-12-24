import type {
  APIErrorBody,
  AlertRecord,
  Dataset,
  DatasetUploadResponse,
  DatasetVersion,
  EvaluationRun,
  Experiment,
  FailureAnalysisItem,
  MetricInfo,
  ModelConfig,
  Page,
  Project,
  PromptRecord,
  TechVaultPreset,
  TestCase,
  TestResult,
  TokenResponse,
  User,
} from "@/lib/types";

const TOKEN_KEY = "evalforge_access_token";

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export class ApiError extends Error {
  status: number;
  code: string;
  details: unknown;

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

let onUnauthorized: (() => void) | null = null;
export function registerUnauthorizedHandler(cb: () => void): void {
  onUnauthorized = cb;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers || {});
  const token = getStoredToken();
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const resp = await fetch(path, { ...init, headers });
  if (resp.status === 204) {
    return undefined as T;
  }

  let json: unknown = null;
  const text = await resp.text();
  if (text) {
    try {
      json = JSON.parse(text);
    } catch {
      json = null;
    }
  }

  if (!resp.ok) {
    const errBody = json as APIErrorBody | null;
    const code = errBody?.error?.code || `http_${resp.status}`;
    const msg = errBody?.error?.message || text || `Request failed (${resp.status})`;
    if (resp.status === 401 && !path.includes("/api/auth/login") && !path.includes("/api/auth/register")) {
      setStoredToken(null);
      onUnauthorized?.();
    }
    throw new ApiError(resp.status, code, msg, errBody?.error?.details);
  }

  return json as T;
}

export const api = {
  // Health & Metrics
  health: () => request<{ status: string; service: string; env: string }>("/health"),
  healthDb: () => request<{ status: string; database: string }>("/health/db"),
  metrics: () => request<{ items: MetricInfo[] }>("/api/metrics"),
  techvaultPreset: () => request<TechVaultPreset>("/api/presets/techvault"),

  // Auth
  register: (body: {
    email: string;
    password: string;
    full_name?: string;
    organization_name: string;
    role?: string;
  }) =>
    request<TokenResponse>("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  login: (body: { email: string; password: string }) =>
    request<TokenResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  me: () => request<User>("/api/auth/me"),

  // Projects
  listProjects: (limit = 50, offset = 0) =>
    request<Page<Project>>(`/api/projects?limit=${limit}&offset=${offset}`),
  getProject: (id: string) => request<Project>(`/api/projects/${id}`),
  createProject: (body: { name: string; description?: string }) =>
    request<Project>("/api/projects", { method: "POST", body: JSON.stringify(body) }),
  updateProject: (id: string, body: { name?: string; description?: string }) =>
    request<Project>(`/api/projects/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteProject: (id: string) =>
    request<void>(`/api/projects/${id}`, { method: "DELETE" }),

  // Datasets
  listDatasets: (projectId?: string, limit = 50, offset = 0) => {
    const qs = new URLSearchParams({ limit: String(limit), offset: String(offset) });
    if (projectId) qs.set("project_id", projectId);
    return request<Page<Dataset>>(`/api/datasets?${qs.toString()}`);
  },
  getDataset: (id: string) => request<Dataset>(`/api/datasets/${id}`),
  listDatasetVersions: (datasetId: string) =>
    request<DatasetVersion[]>(`/api/datasets/${datasetId}/versions`),
  uploadDataset: (formData: FormData) =>
    request<DatasetUploadResponse>("/api/datasets/upload", {
      method: "POST",
      body: formData,
    }),
  listTestCases: (versionId: string, limit = 200, offset = 0) =>
    request<Page<TestCase>>(
      `/api/datasets/versions/${versionId}/test-cases?limit=${limit}&offset=${offset}`
    ),
  createTestCase: (versionId: string, body: Partial<TestCase> & { external_id: string; question: string }) =>
    request<TestCase>(`/api/datasets/versions/${versionId}/test-cases`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  updateTestCase: (versionId: string, caseId: string, body: Partial<TestCase>) =>
    request<TestCase>(`/api/datasets/versions/${versionId}/test-cases/${caseId}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  deleteTestCase: (versionId: string, caseId: string) =>
    request<void>(`/api/datasets/versions/${versionId}/test-cases/${caseId}`, {
      method: "DELETE",
    }),

  // Configs
  listModelConfigs: (projectId?: string) =>
    request<ModelConfig[]>(
      projectId ? `/api/model-configs?project_id=${projectId}` : "/api/model-configs"
    ),
  createModelConfig: (body: {
    project_id?: string | null;
    name: string;
    target_type: "imported" | "llm" | "http";
    provider?: string | null;
    model_name?: string | null;
    endpoint_url?: string | null;
    headers?: Record<string, string> | null;
    api_key?: string | null;
    config_json?: Record<string, unknown>;
  }) =>
    request<ModelConfig>("/api/model-configs", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  listPrompts: (projectId?: string) =>
    request<PromptRecord[]>(
      projectId ? `/api/prompts?project_id=${projectId}` : "/api/prompts"
    ),
  createPrompt: (body: { project_id: string; name: string; template: string }) =>
    request<PromptRecord>("/api/prompts", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  // Evaluations
  listRuns: (projectId?: string, limit = 50, offset = 0) => {
    const qs = new URLSearchParams({ limit: String(limit), offset: String(offset) });
    if (projectId) qs.set("project_id", projectId);
    return request<Page<EvaluationRun>>(`/api/evaluations?${qs.toString()}`);
  },
  getRun: (runId: string) => request<EvaluationRun>(`/api/evaluations/${runId}`),
  createRun: (body: {
    project_id: string;
    dataset_version_id: string;
    name?: string;
    model_config_id?: string | null;
    prompt_id?: string | null;
    metrics: string[];
    metric_thresholds?: Record<string, number>;
    judge: {
      judge_type: "mock" | "ollama" | "openai" | "gemini";
      judge_model?: string | null;
      judge_host?: string | null;
      judge_prompt_version?: string;
    };
    imported_outputs?: Array<Record<string, unknown>> | null;
    concurrency?: number;
    top_k?: number | null;
    use_ragas?: boolean;
    is_demo?: boolean;
  }) =>
    request<EvaluationRun>("/api/evaluations", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getRunResults: (runId: string, limit = 200, offset = 0) =>
    request<Page<TestResult>>(
      `/api/evaluations/${runId}/results?limit=${limit}&offset=${offset}`
    ),
  getRunFailures: (runId: string) =>
    request<FailureAnalysisItem[]>(`/api/evaluations/${runId}/failures`),
  cancelRun: (runId: string) =>
    request<EvaluationRun>(`/api/evaluations/${runId}/cancel`, { method: "POST" }),
  setBaseline: (runId: string) =>
    request<EvaluationRun>(`/api/evaluations/${runId}/baseline`, { method: "POST" }),

  // Experiments & Alerts
  listExperiments: (projectId?: string) =>
    request<Experiment[]>(
      projectId ? `/api/experiments?project_id=${projectId}` : "/api/experiments"
    ),
  compareRuns: (body: {
    project_id: string;
    baseline_run_id: string;
    candidate_run_id: string;
    name?: string;
    description?: string;
    tolerance?: number;
    strict?: boolean;
    create_alerts_on_regression?: boolean;
  }) =>
    request<Experiment>("/api/experiments/compare", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  listAlerts: (projectId?: string) =>
    request<AlertRecord[]>(
      projectId ? `/api/alerts?project_id=${projectId}` : "/api/alerts"
    ),
};
