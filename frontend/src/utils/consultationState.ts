import type { ConsultationStage } from "../types/runtime";

export type StatusCardKind = "hidden" | "inquiring" | "paused" | "completed" | "emergency";

export interface ConsultationStatusCardModel {
  kind: StatusCardKind;
  badge: string;
  stageLabel: string;
  description: string;
  canGenerateReport: boolean;
  canPauseInquiry: boolean;
  canOpenReport: boolean;
}

const STAGE_LABELS: Record<ConsultationStage, string> = {
  idle: "普通对话",
  opening: "阶段 1 · 问诊开场",
  dynamic_inquiry: "阶段 2 · 动态问诊",
  convergence: "阶段 3 · 收束判断",
  report_generated: "阶段 4 · 报告已生成",
  stopped_by_user: "已暂停追问",
  emergency_interrupted: "急危重安全中断",
};

export function deriveConsultationStatusCard(params: {
  activeSkill: string;
  stage: ConsultationStage;
  consultationSeq: number;
  lastEmergencyReason?: string;
  hasReports: boolean;
}): ConsultationStatusCardModel {
  const { activeSkill, stage, consultationSeq, lastEmergencyReason, hasReports } = params;
  const seqPrefix = consultationSeq > 0 ? `第 ${consultationSeq} 次中医问诊` : "中医问诊";

  if (stage === "emergency_interrupted") {
    const clue = lastEmergencyReason?.trim() ? `（识别线索：${lastEmergencyReason.trim()}）` : "";
    return {
      kind: "emergency",
      badge: `${seqPrefix} · 医疗安全中断`,
      stageLabel: STAGE_LABELS.emergency_interrupted,
      description: `检测到急危重风险信号${clue}，当次常规问诊已立即终止且不生成常规问诊报告；请优先拨打 120 或前往就近医院急诊。若风险已线下妥善处置，您仍可继续普通对话。`,
      canGenerateReport: false,
      canPauseInquiry: false,
      canOpenReport: hasReports,
    };
  }

  if (activeSkill === "inquire-tree") {
    return {
      kind: "inquiring",
      badge: `${seqPrefix} · 进行中`,
      stageLabel: STAGE_LABELS[stage] || STAGE_LABELS.dynamic_inquiry,
      description: "正在按中医问诊规范动态采集症状线索，您可以直接自然回答，也可随时暂停或基于现有信息生成报告。",
      canGenerateReport: true,
      canPauseInquiry: true,
      canOpenReport: hasReports,
    };
  }

  if (stage === "stopped_by_user" && consultationSeq > 0) {
    return {
      kind: "paused",
      badge: `${seqPrefix} · 已暂停`,
      stageLabel: STAGE_LABELS.stopped_by_user,
      description: "已回到普通对话，不再继续追问；您可继续其他日常话题，或随时基于此前已采集信息生成阶段性问诊报告。",
      canGenerateReport: true,
      canPauseInquiry: false,
      canOpenReport: hasReports,
    };
  }

  if (stage === "report_generated" || hasReports) {
    return {
      kind: "completed",
      badge: `${seqPrefix} · 已完成`,
      stageLabel: STAGE_LABELS.report_generated,
      description: "结构化中医问诊参考报告已生成，当前会话已回到普通对话；您可随时查看、复制或下载报告，也可开启新的问诊。",
      canGenerateReport: false,
      canPauseInquiry: false,
      canOpenReport: hasReports,
    };
  }

  return {
    kind: "hidden",
    badge: "",
    stageLabel: "",
    description: "",
    canGenerateReport: false,
    canPauseInquiry: false,
    canOpenReport: false,
  };
}
