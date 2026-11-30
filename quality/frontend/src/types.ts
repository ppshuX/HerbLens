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
  finding_status?: string | null;
}

export interface TraceListResponse {
  traces: TraceSummary[];
  total: number;
  malformed_lines: number;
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

export interface TraceOutcome {
  ts: string;
  citations_before: string[];
  citations_after: string[];
  model_references: string[];
  grounded_references: string[];
  dropped_references: string[];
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

export interface TraceDetailResponse {
  bundle: TraceBundle;
  signals: Signal[];
  evidence: EvidenceItem[];
  knowledge_available: boolean;
  meta_error: string;
}
