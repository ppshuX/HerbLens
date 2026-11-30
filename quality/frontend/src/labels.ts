// Chinese display labels for backend enum values. Unknown values fall back to the raw value.

const PHASE: Record<string, string> = {
  general: "通用对话",
  inquiry: "问诊（阶段 1–2）",
  convergence: "收束（阶段 3）",
  unknown: "未标注",
};

const TOOL: Record<string, string> = {
  search_shared_knowledge: "检索共享知识",
  get_knowledge: "读取条目正文",
  get_source_document: "读取文献信息",
};

const CANDIDATE_OUTCOME: Record<string, string> = {
  hit: "命中并返回",
  cut_by_limit: "超出数量上限被截断",
  gated_no_domain_match: "门控：未匹配专业词",
  gated_low_relevance: "门控：相关度不足",
  gated_no_terms: "门控：查询无可用词项",
  gated_no_match: "门控：未匹配任何词项",
  missing_file: "条目文件缺失",
};

const RESTORE: Record<string, string> = {
  exact: "原样保存",
  matched_current: "与当前内容一致",
  unrecoverable: "无法还原",
  unknown: "未能比对",
};

const CURRENT: Record<string, string> = {
  same: "未变化",
  changed: "已修改",
  missing: "已不存在",
  unknown: "未知（HerbLens 不可用）",
};

const LAYER: Record<string, string> = {
  retrieval: "检索",
  evidence_delivery: "证据提供",
  citation: "引用",
  knowledge_base: "知识库",
  other: "其他",
};

const DECISION: Record<string, string> = {
  need_more_inquiry: "需继续问诊",
  limited_convergence: "有限收束",
  normal_convergence: "正常收束",
};

const DATA_CLASS: Record<string, string> = {
  real: "真实记录",
  synthetic: "模拟数据",
};

const VERDICT: Record<string, string> = {
  pass: "通过",
  partial: "部分通过",
  fail: "失败",
  error: "基础设施异常",
};

const POINT_STATUS: Record<string, string> = {
  delivered: "已交给模型",
  body_only: "仅在条目正文中",
  missing: "缺失",
};

const MISSING_REASON: Record<string, string> = {
  not_retrieved: "可接受来源中有该内容，但本次未检出",
  not_found_literally: "可接受来源中未找到原文短语（需语义复核）",
  unknown: "无法读取来源正文",
};

const CHANGE: Record<string, string> = {
  improved: "改善",
  regressed: "退化",
  unchanged: "不变",
  added: "新增案例",
  removed: "移除案例",
  error: "含异常",
};

const CATEGORY: Record<string, string> = {
  syndrome_criteria: "证候条目",
  combination_rule: "组合条件",
  differentiation: "证候鉴别",
  uncertainty: "反向证据与不确定性",
  safety: "安全分流",
  disease_boundary: "病名边界",
  version_diff: "版本差异",
  terminology: "术语边界",
  knowledge_gap: "知识缺口",
  badcase_retrieval: "Badcase · 检索",
  badcase_evidence_delivery: "Badcase · 证据提供",
  badcase_citation: "Badcase · 引用",
  badcase_knowledge_base: "Badcase · 知识库",
  badcase_other: "Badcase · 其他",
};

const FINDING_STATUS: Record<string, string> = {
  pending_review: "待审核",
  rejected: "已驳回",
  badcase_open: "Badcase · 待解决",
  resolved: "已解决",
  wont_fix: "不修复",
};

const CASE_TYPE: Record<string, string> = {
  standard: "标准",
  boundary: "边界",
  knowledge_gap: "知识缺口",
};

const RUN_STATUS: Record<string, string> = {
  running: "运行中",
  completed: "已完成",
  failed: "失败",
  interrupted: "已中断",
};

function pick(table: Record<string, string>, value: string | null | undefined): string {
  if (!value) return "—";
  return table[value] ?? value;
}

export const phaseLabel = (v?: string | null) => pick(PHASE, v);
export const toolLabel = (v?: string | null) => pick(TOOL, v);
export const candidateOutcomeLabel = (v?: string | null) => pick(CANDIDATE_OUTCOME, v);
export const restoreLabel = (v?: string | null) => pick(RESTORE, v);
export const currentLabel = (v?: string | null) => pick(CURRENT, v);
export const layerLabel = (v?: string | null) => pick(LAYER, v);
export const dataClassLabel = (v?: string | null) => pick(DATA_CLASS, v);
export const decisionLabel = (v?: string | null) => pick(DECISION, v);
export const verdictLabel = (v?: string | null) => pick(VERDICT, v);
export const pointStatusLabel = (v?: string | null) => pick(POINT_STATUS, v);
export const missingReasonLabel = (v?: string | null) => pick(MISSING_REASON, v);
export const changeLabel = (v?: string | null) => pick(CHANGE, v);
export const categoryLabel = (v?: string | null) => pick(CATEGORY, v);
export const caseTypeLabel = (v?: string | null) => pick(CASE_TYPE, v);
export const runStatusLabel = (v?: string | null) => pick(RUN_STATUS, v);
export const findingStatusLabel = (v?: string | null) => pick(FINDING_STATUS, v);

export function findingStatusClass(v?: string | null): string {
  if (v === "pending_review") return "chip--amber";
  if (v === "badcase_open") return "chip--danger";
  if (v === "resolved") return "chip--herb";
  return "";
}

export function verdictClass(v?: string | null): string {
  if (v === "pass") return "chip--herb";
  if (v === "partial") return "chip--amber";
  if (v === "fail") return "chip--danger";
  return "";
}

export function pointClass(v?: string | null): string {
  if (v === "delivered") return "chip--herb";
  if (v === "body_only") return "chip--amber";
  if (v === "missing") return "chip--danger";
  return "";
}

export function percent(value?: number | null): string {
  if (value === null || value === undefined) return "—";
  return `${Math.round(value * 1000) / 10}%`;
}

/** Mirrors qe.traces.describe_dropped: real records never store the model's citation text. */
export function describeDropped(ref: string | { chars: number; doc_ids: string[]; unknown_doc_id_count: number; text?: string }): string {
  if (typeof ref === "string") return ref;
  if (ref.text) return ref.text;
  const docs = ref.doc_ids.length ? ref.doc_ids.join("、") : "无已知文献";
  const unknown = ref.unknown_doc_id_count ? `，另有 ${ref.unknown_doc_id_count} 个未知文献编号` : "";
  return `未记录原文（${ref.chars} 字，提及 ${docs}${unknown}）`;
}

export function formatTime(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}

export function formatMs(ms?: number | null): string {
  if (ms === null || ms === undefined) return "—";
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${Math.round(ms)} ms`;
}

export function shortHash(value?: string | null, size = 10): string {
  if (!value) return "—";
  return value.length > size ? value.slice(0, size) : value;
}
