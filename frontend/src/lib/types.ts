// Typed contracts mirroring the real EvalForge backend OpenAPI schema.

export interface APIErrorBody {
  error?: {
    code?: string;
    message?: string;
    details?: unknown;
    request_id?: string;
  };
}

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface User {
  id: string;
  organization_id: string;
  email: string;
  full_name: string;
  role: "admin" | "member" | "viewer" | string;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface Project {
  id: string;
  organization_id: string;
  name: string;
  description: string;
  created_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface Dataset {
  id: string;
  organization_id: string;
  project_id: string;
  name: string;
  description: string;
  latest_version_number: number;
  created_at: string;
  updated_at: string;
}

export interface RowError {
  row_number: number;
  reason: string;
  raw?: unknown;
}

export interface DatasetVersion {
  id: string;
  dataset_id: string;
  version_number: number;
  version_hash: string;
  raw_file_hash: string | null;
  source_filename: string | null;
  row_count: number;
  validation_errors: RowError[];
  is_draft: boolean;
  created_at: string;
}

export interface DatasetUploadResponse {
  dataset: Dataset;
  version: DatasetVersion;
  accepted_rows: number;
  rejected_rows: number;
  errors: RowError[];
}

export interface TestCase {
  id: string;
  dataset_version_id: string;
  external_id: string;
  question: string;
  context: string[];
  reference: string | null;
  expected_sources: string[];
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface MetricInfo {
  name: string;
  version: string;
  description: string;
  default_threshold: number;
  higher_is_better: boolean;
  requires_judge: boolean;
  required_inputs: string[];
}

export interface ModelConfig {
  id: string;
  organization_id: string;
  project_id: string | null;
  name: string;
  target_type: "imported" | "llm" | "http" | string;
  provider: string | null;
  model_name: string | null;
  endpoint_url: string | null;
  has_api_key: boolean;
  has_headers: boolean;
  config_json: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface PromptRecord {
  id: string;
  organization_id: string;
  project_id: string;
  name: string;
  version: number;
  template: string;
  created_at: string;
}

export interface TechVaultPreset {
  name: string;
  target_type: string;
  provider: string;
  endpoint_url: string;
  description: string;
  static_payload: Record<string, unknown>;
  field_mapping: Record<string, string>;
  sample_request: Record<string, unknown>;
  sample_response: Record<string, unknown>;
}

export interface MetricAggregate {
  metric: string;
  version: string;
  count: number;
  evaluated_count: number;
  skipped_count: number;
  errored_count: number;
  mean: number | null;
  min: number | null;
  max: number | null;
  pass_rate: number | null;
  distribution: Record<string, number>;
}

export interface FailureGroup {
  failure_type: string;
  count: number;
  case_ids: string[];
  suggested_improvement: string;
  examples: Array<{
    case_id: string;
    question: string;
    failed_metrics: string[];
  }>;
}

export interface EvaluationRun {
  id: string;
  organization_id: string;
  project_id: string;
  dataset_version_id: string;
  evaluation_config_id: string | null;
  model_config_id: string | null;
  prompt_id: string | null;
  name: string;
  status: "queued" | "running" | "completed" | "failed" | "cancelled" | string;
  cancel_requested: boolean;
  config_hash: string;
  config_snapshot: Record<string, unknown>;
  judge_type: string;
  judge_model: string;
  warning: string | null;
  total_cases: number;
  completed_cases: number;
  overall_score: number | null;
  pass_rate: number | null;
  aggregates: Record<string, MetricAggregate>;
  failure_groups: FailureGroup[];
  error_message: string | null;
  is_baseline: boolean;
  celery_task_id: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface EvidenceItem {
  claim: string;
  verdict: string;
  source: string | null;
  detail: string;
}

export interface MetricResult {
  metric: string;
  version: string;
  score: number | null;
  threshold: number;
  passed: boolean;
  skipped: boolean;
  explanation: string;
  evidence: EvidenceItem[];
  error: string | null;
  judge_model: string | null;
  judge_prompt_version: string | null;
}

export interface TestResult {
  id: string;
  run_id: string;
  case_external_id: string;
  question: string;
  context: string[];
  reference: string | null;
  expected_sources: string[];
  answer: string;
  retrieved_sources: string[];
  retrieved_context: string[];
  latency_ms: number | null;
  tokens: number | null;
  cost_usd: number | null;
  trace_id: string | null;
  target_error: string | null;
  overall_passed: boolean;
  failure_types: string[];
  metrics: MetricResult[];
}

export interface FailureAnalysisItem {
  case_external_id: string;
  question: string;
  context: string[];
  answer: string;
  reference: string | null;
  failed_metric: string;
  expected: string;
  actual: string;
  score: number | null;
  threshold: number;
  evidence: EvidenceItem[];
  failure_types: string[];
  suggestion: string;
  judge_type: string;
  warning: string | null;
}

export interface MetricDelta {
  metric: string;
  baseline_mean: number | null;
  candidate_mean: number | null;
  delta: number | null;
  baseline_pass_rate: number | null;
  candidate_pass_rate: number | null;
  higher_is_better: boolean;
  regressed: boolean;
  detail: string;
}

export interface Experiment {
  id: string;
  organization_id: string;
  project_id: string;
  name: string;
  description: string;
  baseline_run_id: string | null;
  candidate_run_id: string | null;
  comparison: {
    baseline_run_id?: string;
    candidate_run_id?: string;
    tolerance?: number;
    passed?: boolean;
    metric_deltas?: Record<string, MetricDelta>;
    dropped_metrics?: string[];
    newly_failed_cases?: Array<{
      case_id: string;
      question: string;
      newly_failed_metrics: string[];
      failure_types: string[];
    }>;
    warnings?: string[];
  };
  passed: boolean | null;
  judge_warning: string | null;
  created_at: string;
}

export interface AlertRecord {
  id: string;
  organization_id: string;
  project_id: string;
  run_id: string | null;
  experiment_id: string | null;
  severity: string;
  alert_type: string;
  message: string;
  details: {
    baseline_run_id?: string;
    candidate_run_id?: string;
    dropped_metrics?: string[];
    newly_failed_case_ids?: string[];
    tolerance?: number;
  };
  acknowledged: boolean;
  created_at: string;
}

export interface RunSSEEvent {
  run_id: string;
  status: string;
  completed_cases: number;
  total_cases: number;
  overall_score: number | null;
  pass_rate: number | null;
  judge_type: string;
  warning: string | null;
  cancel_requested: boolean;
}
