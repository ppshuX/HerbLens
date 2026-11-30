<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref } from "vue";
import {
  createFormalSession,
  fetchAuthSession,
  fetchPreferences,
  fetchSessionDetail,
  fetchSessions,
  loginDevSession,
  logoutAuthSession,
  savePreferences,
  streamFormalChat,
  streamTemporaryChat,
} from "./api/client";
import ConsultationStatusCard from "./components/ConsultationStatusCard.vue";
import ReportDrawer from "./components/ReportDrawer.vue";
import type {
  AccountInfo,
  ChatMode,
  ConsultationStage,
  ReportArtifact,
  SessionSummary,
  UiMessage,
} from "./types/runtime";
import { deriveConsultationStatusCard } from "./utils/consultationState";
import { renderSafeMarkdown } from "./utils/markdown";

interface ConversationViewState {
  sessionId: string | null;
  title: string;
  activeSkill: string;
  pendingSkillOffer: string;
  stage: ConsultationStage;
  consultationSeq: number;
  lastEmergencyReason: string;
  messages: UiMessage[];
  reports: ReportArtifact[];
  ephemeralToken: string | null;
}

function createEmptyConversation(title = "新对话"): ConversationViewState {
  return {
    sessionId: null,
    title,
    activeSkill: "",
    pendingSkillOffer: "",
    stage: "idle",
    consultationSeq: 0,
    lastEmergencyReason: "",
    messages: [],
    reports: [],
    ephemeralToken: null,
  };
}

const mode = ref<ChatMode>("formal");
const mobileSidebarOpen = ref(false);

const authChecked = ref(false);
const authenticated = ref(false);
const currentAccount = ref<AccountInfo | null>(null);
const devSessionEnabled = ref(false);
const authError = ref("");

const sessions = ref<SessionSummary[]>([]);
const formalState = reactive<ConversationViewState>(createEmptyConversation("新对话"));
const tempState = reactive<ConversationViewState>(createEmptyConversation("无痕临时对话"));

const inputMessage = ref("");
const isStreaming = ref(false);
const activeAbortController = ref<AbortController | null>(null);
const scrollContainer = ref<HTMLElement | null>(null);

const reportDrawerOpen = ref(false);
const selectedReportSeq = ref<number | null>(null);

const prefModalOpen = ref(false);
const userInstructionsDraft = ref("");
const prefSaving = ref(false);

const activeConv = computed<ConversationViewState>(() =>
  mode.value === "formal" ? formalState : tempState,
);

const statusCardModel = computed(() =>
  deriveConsultationStatusCard({
    activeSkill: activeConv.value.activeSkill,
    stage: activeConv.value.stage,
    consultationSeq: activeConv.value.consultationSeq,
    lastEmergencyReason: activeConv.value.lastEmergencyReason,
    hasReports: activeConv.value.reports.length > 0,
  }),
);

const canSendInCurrentMode = computed(
  () => mode.value === "temporary" || authenticated.value,
);

function resetConvState(target: ConversationViewState, title: string): void {
  Object.assign(target, createEmptyConversation(title));
}

async function scrollToBottom(): Promise<void> {
  await nextTick();
  if (scrollContainer.value) {
    scrollContainer.value.scrollTop = scrollContainer.value.scrollHeight;
  }
}

async function refreshSessionList(): Promise<void> {
  if (!authenticated.value) {
    sessions.value = [];
    return;
  }
  try {
    sessions.value = await fetchSessions();
  } catch {
    // Keep existing list on transient error
  }
}

async function initAuth(): Promise<void> {
  authError.value = "";
  try {
    const info = await fetchAuthSession();
    authenticated.value = info.authenticated;
    currentAccount.value = info.account;
    devSessionEnabled.value = info.dev_session_enabled;
    if (info.authenticated) {
      await refreshSessionList();
    }
  } catch (err) {
    authError.value = err instanceof Error ? err.message : "无法连接后端服务，请确认后端已启动。";
  } finally {
    authChecked.value = true;
  }
}

async function handleDevLogin(): Promise<void> {
  authError.value = "";
  try {
    const info = await loginDevSession("default");
    authenticated.value = info.authenticated;
    currentAccount.value = info.account;
    devSessionEnabled.value = info.dev_session_enabled;
    resetConvState(formalState, "新对话");
    await refreshSessionList();
  } catch (err) {
    authError.value = err instanceof Error ? err.message : "开发会话登录失败";
  }
}

async function handleLogout(): Promise<void> {
  try {
    await logoutAuthSession();
  } catch (err) {
    authError.value = err instanceof Error ? err.message : "退出失败，请重试。";
    return;
  }
  authenticated.value = false;
  currentAccount.value = null;
  sessions.value = [];
  resetConvState(formalState, "新对话");
}

function switchMode(nextMode: ChatMode): void {
  if (isStreaming.value) return;
  mode.value = nextMode;
  mobileSidebarOpen.value = false;
}

async function startNewFormalChat(startWithConsultation = false): Promise<void> {
  if (isStreaming.value || !authenticated.value) return;
  mobileSidebarOpen.value = false;
  if (!startWithConsultation) {
    resetConvState(formalState, "新对话");
    return;
  }
  const created = await createFormalSession({ active_skill: "inquire-tree" });
  resetConvState(formalState, created.title || "中医问诊");
  formalState.sessionId = created.session_id;
  formalState.activeSkill = created.active_skill;
  formalState.stage = created.stage as ConsultationStage;
  formalState.consultationSeq = created.active_consultation_seq;
  await refreshSessionList();
}

function clearTemporaryChat(): void {
  if (isStreaming.value) return;
  resetConvState(tempState, "无痕临时对话");
  reportDrawerOpen.value = false;
}

async function selectFormalSession(sessionId: string): Promise<void> {
  if (isStreaming.value) return;
  mobileSidebarOpen.value = false;
  const snap = await fetchSessionDetail(sessionId);
  formalState.sessionId = snap.session_id;
  formalState.title = snap.title || "未命名对话";
  formalState.activeSkill = snap.active_skill;
  formalState.pendingSkillOffer = snap.pending_skill_offer;
  formalState.stage = snap.stage;
  formalState.consultationSeq = snap.active_consultation_seq;
  formalState.lastEmergencyReason = snap.last_emergency_reason;
  formalState.reports = snap.artifacts ?? [];

  const reportSeqSet = new Set(formalState.reports.map((a) => a.consultation_seq));
  const attachedReportSeqs = new Set<number>();
  const uiMessages: UiMessage[] = [];

  // Attach report card to the last turn belonging to each completed consultation_seq
  const lastTurnIdxByConsultSeq = new Map<number, number>();
  snap.turns.forEach((t, idx) => {
    if (t.consultation_seq > 0 && reportSeqSet.has(t.consultation_seq)) {
      lastTurnIdxByConsultSeq.set(t.consultation_seq, idx);
    }
  });

  snap.turns.forEach((t, idx) => {
    uiMessages.push({
      id: `${t.turn_id}-u`,
      role: "user",
      content: t.user_text,
      mode: t.mode,
      consultationSeq: t.consultation_seq,
    });
    let reportSeq: number | undefined;
    if (
      t.consultation_seq > 0 &&
      lastTurnIdxByConsultSeq.get(t.consultation_seq) === idx &&
      !attachedReportSeqs.has(t.consultation_seq)
    ) {
      reportSeq = t.consultation_seq;
      attachedReportSeqs.add(t.consultation_seq);
    }
    uiMessages.push({
      id: `${t.turn_id}-a`,
      role: "assistant",
      content: t.assistant_text,
      mode: t.mode,
      consultationSeq: t.consultation_seq,
      reportSeq,
    });
  });

  formalState.messages = uiMessages;
  await scrollToBottom();
}

function openReportViewer(seq?: number): void {
  const list = activeConv.value.reports;
  if (!list.length) return;
  selectedReportSeq.value = seq ?? list[list.length - 1]?.consultation_seq ?? null;
  reportDrawerOpen.value = true;
}

async function openPreferencesModal(): Promise<void> {
  if (!authenticated.value) return;
  const data = await fetchPreferences();
  userInstructionsDraft.value = data.user_instructions || "";
  prefModalOpen.value = true;
}

async function handleSavePreferences(): Promise<void> {
  prefSaving.value = true;
  try {
    await savePreferences(userInstructionsDraft.value);
    prefModalOpen.value = false;
  } finally {
    prefSaving.value = false;
  }
}

function stopStreaming(): void {
  activeAbortController.value?.abort();
}

async function sendTurn(options: {
  text: string;
  startSkill?: "" | "inquire-tree";
  confirmSkillOffer?: boolean;
  generateReport?: boolean;
  stopConsultation?: boolean;
  forceReport?: boolean;
}): Promise<void> {
  const cleanText = options.text.trim();
  if (!cleanText || isStreaming.value || !canSendInCurrentMode.value) return;

  const conv = activeConv.value;
  const msgUid = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;

  conv.messages.push({
    id: `u-${msgUid}`,
    role: "user",
    content: cleanText,
  });

  const assistantMsg = reactive<UiMessage>({
    id: `a-${msgUid}`,
    role: "assistant",
    content: "",
    streaming: true,
    statusLabel: "正在思考……",
  });
  conv.messages.push(assistantMsg);

  if (conv.title === "新对话" && mode.value === "formal") {
    conv.title = cleanText.slice(0, 32);
  }

  inputMessage.value = "";
  isStreaming.value = true;
  const abortController = new AbortController();
  activeAbortController.value = abortController;
  await scrollToBottom();

  const callbacks = {
    onStatus(label: string) {
      assistantMsg.statusLabel = label;
    },
    onDelta(chunk: string) {
      assistantMsg.statusLabel = "";
      assistantMsg.content += chunk;
      void scrollToBottom();
    },
    onReport(payload: {
      artifact_id: number | null;
      consultation_seq: number;
      report: ReportArtifact["report"];
      report_markdown: string;
    }) {
      const seq = payload.consultation_seq || Math.max(1, conv.consultationSeq);
      const artifact: ReportArtifact = {
        id: payload.artifact_id,
        consultation_seq: seq,
        convergence_mode: payload.report.convergence_mode,
        report: payload.report,
        report_markdown: payload.report_markdown,
      };
      const existingIdx = conv.reports.findIndex((r) => r.consultation_seq === seq);
      if (existingIdx >= 0) {
        conv.reports.splice(existingIdx, 1, artifact);
      } else {
        conv.reports.push(artifact);
      }
      assistantMsg.reportSeq = seq;
      selectedReportSeq.value = seq;
    },
    onDone(donePayload: {
      session_id: string;
      active_skill: string;
      pending_skill_offer: string;
      stage: ConsultationStage;
      consultation_seq: number;
      emergency_triggered: boolean;
      ephemeral_token?: string;
    }) {
      conv.sessionId = donePayload.session_id || conv.sessionId;
      conv.activeSkill = donePayload.active_skill;
      conv.pendingSkillOffer = donePayload.pending_skill_offer;
      conv.stage = donePayload.stage;
      conv.consultationSeq = donePayload.consultation_seq;
      if (!donePayload.emergency_triggered && donePayload.stage !== "emergency_interrupted") {
        conv.lastEmergencyReason = "";
      }
      if (donePayload.ephemeral_token) {
        conv.ephemeralToken = donePayload.ephemeral_token;
      }
    },
    onError(errPayload: { message?: string; error?: string }) {
      assistantMsg.errorText =
        errPayload.message || errPayload.error || "对话处理过程中出现异常，请稍后重试。";
    },
  };

  try {
    if (mode.value === "formal") {
      const res = await streamFormalChat(
        {
          session_id: conv.sessionId,
          message: cleanText,
          start_skill: options.startSkill,
          confirm_skill_offer: options.confirmSkillOffer,
          generate_report: options.generateReport,
          stop_consultation: options.stopConsultation,
          force_report: options.forceReport,
        },
        callbacks,
        abortController.signal,
      );
      if (res.sessionIdHeader && !conv.sessionId) {
        conv.sessionId = res.sessionIdHeader;
      }
      await refreshSessionList();
    } else {
      await streamTemporaryChat(
        {
          message: cleanText,
          ephemeral_token: conv.ephemeralToken,
          start_skill: options.startSkill,
          confirm_skill_offer: options.confirmSkillOffer,
          generate_report: options.generateReport,
          stop_consultation: options.stopConsultation,
          force_report: options.forceReport,
        },
        callbacks,
        abortController.signal,
      );
    }
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      assistantMsg.statusLabel = "";
      if (!assistantMsg.content) {
        assistantMsg.content = "（已停止生成）";
      }
    } else {
      assistantMsg.errorText = err instanceof Error ? err.message : "网络或服务请求异常";
    }
  } finally {
    assistantMsg.streaming = false;
    assistantMsg.statusLabel = "";
    isStreaming.value = false;
    activeAbortController.value = null;
    await scrollToBottom();
  }
}

function handleComposerSubmit(): void {
  void sendTurn({ text: inputMessage.value });
}

function handleComposerKeydown(ev: KeyboardEvent): void {
  if (ev.key === "Enter" && !ev.shiftKey) {
    ev.preventDefault();
    handleComposerSubmit();
  }
}

function stageShortTag(s: SessionSummary): string {
  if (s.stage === "emergency_interrupted") return "安全中断";
  if (s.active_skill === "inquire-tree") return "问诊中";
  if (s.stage === "stopped_by_user") return "已暂停";
  if (s.stage === "report_generated") return "已出报告";
  return "普通对话";
}

onMounted(() => {
  void initAuth();
});
</script>

<template>
  <div class="workbench">
    <!-- Left Sidebar -->
    <aside class="sidebar" :class="{ 'sidebar--open': mobileSidebarOpen }">
      <div class="brand">
        <div>
          <div class="brand__title">本草之镜 · HerbLens</div>
          <div class="brand__sub">中医智能对话与问诊工作台</div>
        </div>
        <button
          v-if="mobileSidebarOpen"
          type="button"
          class="icon-btn"
          aria-label="收起侧栏"
          @click="mobileSidebarOpen = false"
        >
          ✕
        </button>
      </div>

      <div class="mode-switch" role="tablist" aria-label="使用模式切换">
        <button
          type="button"
          class="mode-switch__btn"
          :class="{ 'mode-switch__btn--active': mode === 'formal' }"
          @click="switchMode('formal')"
        >
          正式对话
        </button>
        <button
          type="button"
          class="mode-switch__btn"
          :class="{ 'mode-switch__btn--active': mode === 'temporary' }"
          @click="switchMode('temporary')"
        >
          无痕临时
        </button>
      </div>

      <template v-if="mode === 'formal'">
        <div class="sidebar-actions">
          <button
            type="button"
            class="btn btn--primary btn--full"
            :disabled="!authenticated || isStreaming"
            @click="startNewFormalChat(false)"
          >
            ＋ 新建对话
          </button>
        </div>

        <div class="session-list">
          <template v-if="authenticated && sessions.length">
            <button
              v-for="item in sessions"
              :key="item.session_id"
              type="button"
              class="session-item"
              :class="{ 'session-item--active': formalState.sessionId === item.session_id }"
              @click="selectFormalSession(item.session_id)"
            >
              <div class="session-item__title">{{ item.title || "未命名对话" }}</div>
              <div class="session-item__meta">
                <span>{{ stageShortTag(item) }}</span>
                <span>·</span>
                <span>{{ item.turn_count }} 轮</span>
              </div>
            </button>
          </template>
          <p v-else-if="authenticated" class="muted-text" style="padding: 8px 6px; font-size: 13px">
            暂无历史会话，直接发送消息即可创建。
          </p>
          <p v-else class="muted-text" style="padding: 8px 6px; font-size: 13px">
            连接正式账户会话后可保存多轮对话与问诊报告。
          </p>
        </div>

        <div class="account-bar">
          <template v-if="authenticated && currentAccount">
            <div class="account-bar__row">
              <span class="account-bar__name" :title="currentAccount.account_id">
                {{ currentAccount.display_name }}
              </span>
              <button type="button" class="btn btn--ghost btn--sm" @click="openPreferencesModal">
                回复偏好
              </button>
            </div>
            <button type="button" class="btn btn--outline btn--sm btn--full" @click="handleLogout">
              退出当前会话
            </button>
          </template>
          <template v-else-if="devSessionEnabled">
            <button type="button" class="btn btn--outline btn--sm btn--full" @click="handleDevLogin">
              连接本地开发账户
            </button>
          </template>
        </div>
      </template>

      <template v-else>
        <div class="temp-panel">
          <div>
            <strong>无痕临时对话模式</strong>
            <ul>
              <li>后端完全无状态，零数据库写入</li>
              <li>不触发后台上下文观察器（Observer）</li>
              <li>支持普通聊天、中医问诊与报告导出</li>
              <li>刷新或关闭页面即彻底清空</li>
            </ul>
          </div>
          <button
            type="button"
            class="btn btn--outline btn--sm btn--full"
            :disabled="isStreaming || !tempState.messages.length"
            @click="clearTemporaryChat"
          >
            清空当前临时对话
          </button>
        </div>
      </template>
    </aside>

    <!-- Main Chat Canvas -->
    <main class="chat-main">
      <header class="topbar">
        <div class="topbar__left">
          <button
            type="button"
            class="icon-btn mobile-menu-btn"
            aria-label="打开导航侧栏"
            @click="mobileSidebarOpen = true"
          >
            ☰
          </button>
          <h1 class="topbar__title">{{ activeConv.title }}</h1>
          <span v-if="mode === 'temporary'" class="pill pill--muted">不落库 · HMAC 签名状态</span>
        </div>

        <div class="topbar__right">
          <button
            v-if="activeConv.reports.length"
            type="button"
            class="btn btn--outline btn--sm"
            @click="openReportViewer()"
          >
            问诊报告 ({{ activeConv.reports.length }})
          </button>
        </div>
      </header>

      <!-- Consultation Lifecycle Status Card -->
      <div v-if="statusCardModel.kind !== 'hidden'" class="workspace-header-slot">
        <ConsultationStatusCard
          :status="statusCardModel"
          :disabled="isStreaming"
          @generate-report="
            sendTurn({
              text: '请基于目前已收集的信息进行收束判断并整理生成问诊报告。',
              generateReport: true,
              forceReport: true,
            })
          "
          @pause-inquiry="
            sendTurn({
              text: '先暂停本次问诊，回到普通对话。',
              stopConsultation: true,
            })
          "
          @open-report="openReportViewer()"
        />
      </div>

      <!-- Conversation Stream -->
      <div ref="scrollContainer" class="messages-scroll">
        <div class="messages-inner">
          <!-- Unauthenticated Formal Mode Prompt -->
          <div v-if="mode === 'formal' && authChecked && !authenticated" class="auth-gate-card">
            <h3>接入正式账户会话（Django Session）</h3>
            <p>
              正式模式下，您的对话历史、本聊上下文与结构化中医问诊报告将归属到独立账户保存；若不想保存任何记录，也可直接使用无痕临时模式。
            </p>
            <p v-if="authError" class="msg-error">{{ authError }}</p>
            <div class="auth-gate-card__actions">
              <button
                v-if="devSessionEnabled"
                type="button"
                class="btn btn--primary"
                @click="handleDevLogin"
              >
                一键登录本地开发体验账户
              </button>
              <a v-else href="/admin/login/" class="btn btn--primary">前往 Django 会话登录</a>
              <button type="button" class="btn btn--outline" @click="switchMode('temporary')">
                切换至无痕临时模式
              </button>
            </div>
          </div>

          <!-- Welcome Empty State -->
          <div
            v-else-if="!activeConv.messages.length"
            class="empty-hero"
          >
            <h2>温和、有据、诚实的中医健康交流</h2>
            <p>
              默认提供日常对话与中医药知识解答；当您需要系统梳理自身不适时，可随时进入四阶段中医问诊并生成结构化参考报告。
            </p>
            <div class="starter-grid">
              <button
                type="button"
                class="starter-card"
                @click="sendTurn({ text: '请问中医里常说的“痞满”主要指什么表现？日常饮食要注意什么？' })"
              >
                <strong>日常中医药科普</strong>
                <span>了解痞满概念与饮食起居调护知识</span>
              </button>
              <button
                type="button"
                class="starter-card"
                @click="sendTurn({ text: '我最近两周饭后经常胃胀，吃油腻后更明显，想咨询一下。' })"
              >
                <strong>描述不适（体验问诊邀请）</strong>
                <span>由助手先温和回应并询问是否开启规范问诊</span>
              </button>
              <button
                type="button"
                class="starter-card"
                @click="
                  sendTurn({
                    text: '请帮我开始一次规范的中医问诊，我最近两周饭后胃脘胀满。',
                    startSkill: 'inquire-tree',
                  })
                "
              >
                <strong>直接进入中医问诊</strong>
                <span>按十问与鉴别树动态采集信息并生成报告</span>
              </button>
            </div>
          </div>

          <!-- Message Items -->
          <template v-else>
            <div
              v-for="msg in activeConv.messages"
              :key="msg.id"
              class="msg-row"
              :class="`msg-row--${msg.role}`"
            >
              <div v-if="msg.role === 'user'" class="msg-bubble--user">{{ msg.content }}</div>

              <div v-else class="msg-card--assistant">
                <div v-if="msg.statusLabel" class="status-progress">
                  <span class="pulse-dot" aria-hidden="true"></span>
                  <span>{{ msg.statusLabel }}</span>
                </div>

                <div
                  v-if="msg.content"
                  class="markdown-body"
                  v-html="renderSafeMarkdown(msg.content)"
                ></div>

                <div v-if="msg.reportSeq" class="inline-report-banner">
                  <div>
                    <strong>第 {{ msg.reportSeq }} 次中医问诊参考报告已生成</strong>
                    <div class="muted-text" style="font-size: 13px; margin-top: 2px">
                      {{
                        activeConv.reports.find((r) => r.consultation_seq === msg.reportSeq)?.report
                          .syndrome_analysis.tendency_conclusion ||
                        "含四诊采集情况、核心辨证倾向与主要局限"
                      }}
                    </div>
                  </div>
                  <button
                    type="button"
                    class="btn btn--primary btn--sm"
                    @click="openReportViewer(msg.reportSeq)"
                  >
                    打开报告
                  </button>
                </div>

                <div v-if="msg.errorText" class="msg-error">
                  {{ msg.errorText }}
                </div>
              </div>
            </div>
          </template>
        </div>
      </div>

      <!-- Composer & Skill Offer Confirmation -->
      <footer v-if="canSendInCurrentMode" class="composer-zone">
        <div class="composer-inner">
          <!-- Proactive Consultation Skill Invitation Banner -->
          <div v-if="activeConv.pendingSkillOffer === 'inquire-tree'" class="offer-banner">
            <span>助手提议为您开启<strong>结构化中医问诊</strong>（完成后可生成问诊参考报告），是否进入？</span>
            <div class="offer-banner__actions">
              <button
                type="button"
                class="btn btn--primary btn--sm"
                :disabled="isStreaming"
                @click="
                  sendTurn({
                    text: '好的，请开始中医问诊吧。',
                    confirmSkillOffer: true,
                  })
                "
              >
                确认进入问诊
              </button>
              <button
                type="button"
                class="btn btn--ghost btn--sm"
                :disabled="isStreaming"
                @click="
                  sendTurn({
                    text: '先不用了，我们继续普通对话。',
                    confirmSkillOffer: false,
                  })
                "
              >
                暂不进入
              </button>
            </div>
          </div>

          <div class="composer-box">
            <textarea
              v-model="inputMessage"
              class="composer-textarea"
              rows="2"
              :placeholder="
                activeConv.activeSkill === 'inquire-tree'
                  ? '请直接描述您的具体感受，或输入 A / B / C 选项（Enter 发送，Shift+Enter 换行）……'
                  : '输入日常问题或描述身体不适（Enter 发送，Shift+Enter 换行）……'
              "
              :disabled="isStreaming"
              @keydown="handleComposerKeydown"
            ></textarea>

            <div class="composer-footer">
              <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap">
                <button
                  v-if="activeConv.activeSkill !== 'inquire-tree' && !isStreaming"
                  type="button"
                  class="btn btn--outline btn--sm"
                  @click="
                    sendTurn({
                      text: inputMessage.trim() || '请帮我开始一次中医问诊。',
                      startSkill: 'inquire-tree',
                    })
                  "
                >
                  开启中医问诊
                </button>
                <span class="composer-hint">仅供中医健康信息参考，不构成临床诊断或处方建议</span>
              </div>

              <div>
                <button
                  v-if="isStreaming"
                  type="button"
                  class="btn btn--danger btn--sm"
                  @click="stopStreaming"
                >
                  停止生成
                </button>
                <button
                  v-else
                  type="button"
                  class="btn btn--primary btn--sm"
                  :disabled="!inputMessage.trim()"
                  @click="handleComposerSubmit"
                >
                  发送
                </button>
              </div>
            </div>
          </div>
        </div>
      </footer>
    </main>

    <!-- Consultation Report Viewer Drawer -->
    <ReportDrawer
      :open="reportDrawerOpen"
      :reports="activeConv.reports"
      :selected-seq="selectedReportSeq"
      @close="reportDrawerOpen = false"
      @select-seq="(seq) => (selectedReportSeq = seq)"
    />

    <!-- Minimal L2 User Instructions Modal -->
    <div
      v-if="prefModalOpen"
      class="drawer-backdrop modal-center"
      @click.self="prefModalOpen = false"
    >
      <div class="pref-modal" role="dialog" aria-label="个人回复偏好指令">
        <h3>个人回复风格偏好（L2 指令）</h3>
        <p class="muted-text" style="font-size: 13px; margin: 0">
          跨正式会话生效，用于调节表达风格（如“请尽量用通俗简短的分点说明”），不会覆盖医疗安全红线。
        </p>
        <textarea
          v-model="userInstructionsDraft"
          maxlength="2000"
          placeholder="例如：请优先用通俗易懂的现代语言解释中医术语，每次回答尽量简洁。"
        ></textarea>
        <div style="display: flex; justify-content: flex-end; gap: 8px">
          <button type="button" class="btn btn--ghost btn--sm" @click="prefModalOpen = false">
            取消
          </button>
          <button
            type="button"
            class="btn btn--primary btn--sm"
            :disabled="prefSaving"
            @click="handleSavePreferences"
          >
            {{ prefSaving ? "保存中……" : "保存偏好" }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>
