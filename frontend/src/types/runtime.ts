export type ConsultationStage =
  | "idle"
  | "opening"
  | "dynamic_inquiry"
  | "convergence"
  | "report_generated"
  | "stopped_by_user"
  | "emergency_interrupted";

export type ChatMode = "formal" | "temporary";

export interface AccountInfo {
  account_id: string;
  display_name: string;
}

export interface AuthSessionResponse {
  authenticated: boolean;
  account: AccountInfo | null;
  dev_session_enabled: boolean;
}

export interface SessionSummary {
  session_id: string;
  title: string;
  active_skill: string;
  pending_skill_offer: string;
  stage: ConsultationStage;
  active_consultation_seq: number;
  turn_count: number;
  last_observed_turn_seq: number;
  updated_at: string;
  created_at: string;
}

export interface InquiryDimensionItem {
  dimension: string;
  result: string;
}

export interface FourDiagnosticsRecord {
  inspection: string;
  auscultation_olfaction: string;
  inquiry: string;
  palpation: string;
}

export interface SyndromeCandidate {
  name: string;
  tendency_level: string;
  supporting_evidence: string[];
  counter_evidence: string[];
}

export interface SyndromeAnalysisSection {
  comprehensive_analysis: string;
  candidate_directions: SyndromeCandidate[];
  professional_references: string[];
  limitations: string[];
  tendency_conclusion: string;
}

export interface ConsultationReportData {
  is_simulated: boolean;
  chief_complaint: string;
  present_illness: string;
  inquiry_highlights: InquiryDimensionItem[];
  relevant_history: string;
  four_diagnostics: FourDiagnosticsRecord;
  key_facts: string[];
  pending_items: string[];
  convergence_mode: string;
  syndrome_analysis: SyndromeAnalysisSection;
  safety_notice: string;
}

export interface ReportArtifact {
  id: number | null;
  consultation_seq: number;
  convergence_mode: string;
  report: ConsultationReportData;
  report_markdown: string;
  created_at?: string;
}

export interface PersistedTurn {
  turn_id: string;
  seq: number;
  mode: string;
  consultation_seq: number;
  user_text: string;
  assistant_text: string;
  created_at: string;
}

export interface SessionDetailSnapshot {
  session_id: string;
  account_id: string;
  title: string;
  active_skill: string;
  pending_skill_offer: string;
  stage: ConsultationStage;
  active_consultation_seq: number;
  turn_count: number;
  last_observed_turn_seq: number;
  version: number;
  message_count: number;
  loaded_references: string[];
  citations: string[];
  last_emergency_reason: string;
  turns: PersistedTurn[];
  artifacts: ReportArtifact[];
}

export interface UiMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  mode?: string;
  consultationSeq?: number;
  streaming?: boolean;
  statusLabel?: string;
  errorText?: string;
  reportSeq?: number;
}

export interface SseReportEvent {
  artifact_id: number | null;
  consultation_seq: number;
  convergence_assessment: Record<string, unknown>;
  report: ConsultationReportData;
  report_markdown: string;
}

export interface SseDoneEvent {
  session_id: string;
  mode: string;
  active_skill: string;
  pending_skill_offer: string;
  stage: ConsultationStage;
  consultation_seq: number;
  emergency_triggered: boolean;
  user_stopped: boolean;
  artifact_id: number | null;
  convergence_decision: string | null;
  citations: string[];
  loaded_references: string[];
  temporary?: boolean;
  ephemeral_token?: string;
  turn_id?: string;
  turn_seq?: number;
}

export interface SseErrorEvent {
  code?: string;
  message?: string;
  error?: string;
}
