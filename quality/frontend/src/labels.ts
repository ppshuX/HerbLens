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
