// Response shapes of the Quality backend (/quality-api/).

export interface HerbLensStatus {
  reachable: boolean;
  message: string;
  backend?: string;
  embedding_model?: string | null;
  code?: {
    git: { commit: string | null; product_dirty: boolean | null };
    retrieval_fingerprint_startup: string;
    retrieval_fingerprint_current: string;
    server_matches_disk: boolean;
  };
  knowledge?: { fingerprint: string; eligible_count: number };
  trace?: { enabled: boolean; data_class: string };
}

export interface StatusResponse {
  herblens: HerbLensStatus;
  trace_dir: string;
  trace_dir_exists: boolean;
  local_dir: string;
  dataset_dir: string;
  llm?: { configured: boolean; local: boolean; model: string; daily_limit: number; used_today: number };
}

export interface SignalDefinition {
  layer: string;
  label: string;
}

export interface Signal {
  code: string;
  layer: string;
  label: string;
  detail: string;
}

export interface TraceSummary {
  trace_id: string;
  started_at: string;
  session_ref: string;
  consultation_seq: number;
  data_class: "real" | "synthetic";
  phases: string[];
  call_count: number;
  tool_counts: Record<string, number>;
  hit_count: number;
  has_outcome: boolean;
  decision: string | null;
  convergence_mode: string | null;
  signals: string[];
  finding_statuses: string[];
}

export interface TraceListResponse {
  traces: TraceSummary[];
  total: number;
  malformed_lines: number;
  knowledge_available: boolean;
  meta_error: string;
  trace_dir: string;
  signal_definitions: Record<string, SignalDefinition>;
}

export interface Candidate {
  knowledge_id: string;
  score: number | null;
  outcome: string;
  rank?: number;
  matched_terms?: string[];
}

export interface TraceHit {
  rank: number;
  knowledge_id: string;
  title: string;
  entry_type?: string;
  version?: string;
  score?: number;
  content_sha256: string;
  content_chars?: number;
  source_doc_ids: string[];
  source_labels: string[];
  excerpt: string;
}

export interface TraceCall {
  event_id: string;
  ts: string;
  phase: string;
  data_class: string;
  tool: "search_shared_knowledge" | "get_knowledge" | "get_source_document" | string;
  request: Record<string, unknown> & {
    query?: string;
    query_chars?: number;
    query_hash?: string;
    topics?: string[];
    limit?: number;
    knowledge_id?: string;
    document_id?: string;
    load_local_text?: boolean;
  };
  processing?: {
    backend: string;
    filtered_topics: string[];
    excluded_by_filters: string[];
    candidates_checked: number;
    domain_terms?: string[];
    generic_terms?: string[];
  };
  candidates?: Candidate[];
  hits?: TraceHit[];
  result?: Record<string, unknown> & {
    found: boolean;
    title?: string;
    version?: string;
    content_chars?: number;
    source_labels?: string[];
    label?: string;
    local_text_returned?: boolean;
    blocked_for_remote?: boolean;
  };
  sufficient_local_hits?: boolean;
  empty_reason?: string | null;
  delivered: { chars: number; sha256: string };
  citations_added: string[];
  latency_ms: number;
}

/** A citation that failed validation; real records keep no text, only length and known doc ids. */
export interface DroppedReference {
  chars: number;
  doc_ids: string[];
  unknown_doc_id_count: number;
  text?: string;
}

export interface TraceOutcome {
  ts: string;
  citations_before: string[];
  citations_after: string[];
  model_references?: string[];
  model_reference_count?: number;
  grounded_references: string[];
  dropped_references: Array<string | DroppedReference>;
  model_decision?: string;
  decision: string;
  convergence_mode: string;
  no_grounded_reference: boolean;
  candidate_directions: Array<Record<string, unknown>>;
  limitations_count: number;
  latency_ms: number;
}

export interface TraceBundle {
  trace_id: string;
  started_at: string;
  session_ref: string;
  consultation_seq: number;
  data_class: "real" | "synthetic";
  phases: string[];
  calls: TraceCall[];
  outcome: TraceOutcome | null;
  related_traces: TraceSummary[];
}

export interface EvidenceItem {
  event_id: string;
  phase: string;
  knowledge_id: string;
  kind: "excerpt" | "full_body";
  restore: "exact" | "matched_current" | "unrecoverable" | "unknown";
  current: "same" | "changed" | "missing" | "unknown";
}

export type Verdict = "pass" | "partial" | "fail" | "error";
export type PointStatus = "delivered" | "body_only" | "missing";

export interface RunEnvironment {
  git_commit: string | null;
  product_dirty: boolean | null;
  retrieval_fingerprint_startup: string;
  retrieval_fingerprint_current: string;
  server_matches_disk: boolean;
  knowledge_fingerprint: string;
  knowledge_eligible_count: number;
  retrieval_backend: string;
  embedding_model: string | null;
  index: string;
  retrieval_config: { tool_limit_default: number; tool_limit_max: number } | null;
}

export interface RunSummary {
  total: number;
  pass: number;
  partial: number;
  fail: number;
  error: number;
  screening_only: number;
  ai_judged: number;
  ai_errors: number;
  ai_rule_disagreements: number;
  unreviewed_cases: number;
  required_points: { total: number; delivered: number; body_only: number; missing: number };
  aux: {
    mean_latency_ms: number | null;
    mean_hits: number | null;
    noise_rate: number | null;
    acceptable_top1_rate: number | null;
    mean_first_acceptable_rank: number | null;
    gap_cases_with_hits: number;
  };
  by_category: Record<string, Record<Verdict, number>>;
}

export interface RunJudge {
  version: string;
  mode: "rule" | "rule+ai";
  model: string | null;
}

export interface RunDatasetInfo {
  dataset_id: string;
  version: string;
  sha256: string;
  case_count: number;
  subset: boolean;
}

export interface RunExperiment {
  question: string;
  hypothesis: string;
  baseline_run_id: string | null;
}

export interface RunListItem {
  run_id: string;
  label: string;
  status: "running" | "completed" | "failed" | "interrupted";
  created_at: string;
  finished_at: string | null;
  experiment: RunExperiment;
  judge: RunJudge;
  summary: RunSummary | null;
  progress: { done: number; total: number };
  error: string | null;
  dataset_sha256: string;
  git_commit: string | null;
}

export interface CasePoint {
  point_id: string;
  description: string;
  required: boolean;
  status: PointStatus;
  source: string | null;
  rule_status: PointStatus;
  rule_source: string | null;
  rule_phrase: string | null;
  missing_reason: string | null;
  ai_status?: PointStatus | null;
  ai_source?: string | null;
  ai_quote?: string;
  ai_reason?: string;
  ai_verified?: boolean;
  fallback_to_rule?: boolean;
  disagrees_with_rule?: boolean;
}

export interface CaseHit {
  rank: number;
  knowledge_id: string;
  title: string;
  score: number | null;
  acceptable: boolean;
  excerpt: string;
  excerpt_chars: number;
  content_chars: number;
}

export interface CaseResult {
  case_id: string;
  title: string;
  category: string;
  case_type: string;
  expectation: "evidence" | "empty";
  review_status: string;
  request: { query: string; topics: string[] | null; limit: number };
  verdict: Verdict;
  rule_verdict?: Verdict;
  judge?: "rule" | "ai";
  screening_only?: boolean;
  ai_error?: string | null;
  error: string | null;
  points: CasePoint[];
  hits: CaseHit[];
  empty_reason?: string | null;
  metrics: {
    latency_ms?: number;
    hit_count?: number;
    acceptable_hit_count?: number;
    first_acceptable_rank?: number | null;
    noise_count?: number;
  };
}

export interface Run extends Omit<RunListItem, "dataset_sha256" | "git_commit"> {
  environment: RunEnvironment;
  environment_after: RunEnvironment | null;
  stale_server_allowed: boolean;
  dataset: RunDatasetInfo;
  results: CaseResult[];
  warnings: string[];
}

export interface RunsResponse {
  runs: RunListItem[];
  baseline_run_id: string | null;
}

export interface CompareCase {
  case_id: string;
  title: string;
  category: string;
  before: Verdict | null;
  after: Verdict | null;
  change: "improved" | "regressed" | "unchanged" | "added" | "removed" | "error";
  hits_before: string[];
  hits_after: string[];
  hits_changed: boolean;
  excerpt_changed: string[];
  point_changes: Array<{ point_id: string; description: string; before: PointStatus | null; after: PointStatus }>;
}

export interface CompareResponse {
  base: { run_id: string; label: string; created_at: string; summary: RunSummary | null };
  target: { run_id: string; label: string; created_at: string; summary: RunSummary | null };
  environment_diff: Record<string, { before: unknown; after: unknown }>;
  warnings: string[];
  counts: Record<CompareCase["change"], number>;
  cases: CompareCase[];
}

export interface Diagnosis {
  layer: string;
  problem_type: string;
  summary: string;
  evidence: Array<{ ref: string; observation: string }>;
  root_cause_hypotheses: Array<{ hypothesis: string; verification: string }>;
  suggestions: Array<{ action: string; expected_effect: string }>;
  uncertainty: string;
  notes: string;
}

export type FindingStatus = "pending_review" | "rejected" | "badcase_open" | "resolved" | "wont_fix";

export interface FindingListItem {
  finding_id: string;
  trace_id: string;
  data_class: string;
  status: FindingStatus;
  source: "ai" | "manual";
  created_at: string;
  updated_at: string;
  layer: string | null;
  problem_type: string | null;
  summary: string | null;
  draft_id: string | null;
}

export interface Finding {
  finding_id: string;
  trace_id: string;
  data_class: string;
  created_at: string;
  updated_at: string;
  status: FindingStatus;
  source: "ai" | "manual";
  diagnosis: Diagnosis;
  analysis: {
    model: string;
    provider: string;
    local_model: boolean;
    payload_sha256: string;
    confirmed_remote_send: boolean;
    generated_at: string;
  } | null;
  review: { decision: string; comment: string; reviewed_at: string; final: Diagnosis | null } | null;
  resolution: { status: string; note: string; run_id: string | null; at: string } | null;
  draft_id: string | null;
  case_id?: string;
  trace_snapshot: { trace_id: string; started_at: string; data_class: string; phases: string[]; calls: TraceCall[] };
  signals_snapshot: Signal[];
  history: Array<{ at: string; action: string; from?: string; to?: string; note?: string }>;
}

export interface FindingsResponse {
  findings: FindingListItem[];
  taxonomy: Record<string, Record<string, string>>;
  layer_labels: Record<string, string>;
  status_labels: Record<string, string>;
}

export interface DiagnosisPreview {
  trace_id: string;
  data_class: string;
  llm: NonNullable<StatusResponse["llm"]>;
  requires_confirmation: boolean;
  payload: Record<string, unknown>;
  payload_sha256: string;
  payload_chars: number;
}

export interface EvalCase {
  case_id: string;
  title: string;
  category: string;
  case_type: string;
  expectation: "evidence" | "empty";
  request: { query: string; topics: string[] | null; limit: number };
  acceptable_sources: string[];
  evidence_points: Array<{ point_id: string; description: string; phrases: string[]; required: boolean }>;
  origin: { kind: string; finding_id: string | null; note: string };
  review: { status: "pending" | "approved"; reviewed_at: string | null; note: string };
  notes: string;
}

export interface DatasetResponse {
  meta: { dataset_id: string; version: string; title: string; description: string; scenario: string };
  sha256: string;
  directory: string;
  errors: Array<{ file: string; error: string }>;
  cases: EvalCase[];
}

export interface Draft {
  draft_id: string;
  finding_id: string;
  data_class: string;
  status: "draft" | "promoted";
  created_at: string;
  updated_at: string;
  case: EvalCase;
  validation_errors: string[];
  todo: string[];
  promoted_case_id: string | null;
}

export interface TraceDetailResponse {
  bundle: TraceBundle;
  signals: Signal[];
  evidence: EvidenceItem[];
  knowledge_available: boolean;
  meta_error: string;
}
