<script setup lang="ts">
import { computed, inject, ref, watch, type Ref } from "vue";
import { api, errorText } from "../api";
import type { Diagnosis, DiagnosisPreview, Finding, FindingsResponse, StatusResponse } from "../types";
import { findingStatusClass, findingStatusLabel, formatTime } from "../labels";
import { cleanDiagnosis, emptyDiagnosis } from "../diagnosis";
import DiagnosisForm from "./DiagnosisForm.vue";

const props = defineProps<{ traceId: string; dataClass: string }>();
const status = inject<Ref<StatusResponse | null>>("status", ref(null));
const refreshStatus = inject<() => Promise<void>>("refreshStatus", async () => {});

const list = ref<FindingsResponse | null>(null);
const error = ref("");
const mode = ref<"" | "preview" | "manual">("");
const preview = ref<DiagnosisPreview | null>(null);
const confirmed = ref(false);
const busy = ref(false);
const manual = ref<Diagnosis>(emptyDiagnosis());
const created = ref<Finding | null>(null);

const llmReady = computed(() => status.value?.llm?.configured ?? false);

async function load() {
  try {
    list.value = await api.get<FindingsResponse>(`/findings/?trace_id=${encodeURIComponent(props.traceId)}`);
    error.value = "";
  } catch (err) {
    error.value = errorText(err);
  }
}

async function openPreview() {
  mode.value = "preview";
  preview.value = null;
  confirmed.value = false;
  created.value = null;
  busy.value = true;
  try {
    preview.value = await api.get<DiagnosisPreview>(`/traces/${encodeURIComponent(props.traceId)}/diagnosis-preview/`);
    error.value = "";
  } catch (err) {
    error.value = errorText(err);
  } finally {
    busy.value = false;
    // The shown count comes from the shared status, which may predate calls made elsewhere.
    await refreshStatus();
  }
}

async function runDiagnosis() {
  if (!preview.value) return;
  busy.value = true;
  try {
    const body = preview.value.requires_confirmation ? { confirm_payload_sha256: preview.value.payload_sha256 } : {};
    const resp = await api.post<{ finding: Finding }>(`/traces/${encodeURIComponent(props.traceId)}/diagnose/`, body);
    created.value = resp.finding;
    mode.value = "";
    await load();
  } catch (err) {
    error.value = errorText(err);
  } finally {
    busy.value = false;
    // Failed calls also count against the daily limit.
    await refreshStatus();
  }
}

function openManual() {
  mode.value = "manual";
  manual.value = emptyDiagnosis();
  created.value = null;
}

async function saveManual() {
  busy.value = true;
  try {
    const resp = await api.post<{ finding: Finding }>(
      `/traces/${encodeURIComponent(props.traceId)}/findings/`,
      cleanDiagnosis(manual.value),
    );
    created.value = resp.finding;
    mode.value = "";
    await load();
  } catch (err) {
    error.value = errorText(err);
  } finally {
    busy.value = false;
  }
}

watch(
  () => props.traceId,
  () => {
    mode.value = "";
    created.value = null;
    error.value = "";
    void load();
  },
  { immediate: true },
);
</script>

<template>
  <div class="panel">
    <div class="panel__head">
      <h3>问题记录</h3>
      <span class="muted small">AI 只提出诊断建议，人工采纳后才成为 Badcase</span>
      <span class="spacer" />
      <button
        type="button"
        class="btn btn--small btn--primary"
        :disabled="!llmReady || busy"
        :title="llmReady ? '' : '未配置质量分析模型'"
        @click="openPreview"
      >
        AI 诊断
      </button>
      <button type="button" class="btn btn--small" :disabled="busy" @click="openManual">手动记录问题</button>
    </div>
    <div class="panel__body stack">
      <div v-if="error" class="notice notice--danger">{{ error }}</div>
      <div v-if="created" class="notice">
        已创建问题记录（{{ findingStatusLabel(created.status) }}），
        <a :href="`#/findings/${created.finding_id}`">前往问题审核</a>。
      </div>

      <div v-if="mode === 'preview'" class="stack">
        <div v-if="busy && !preview" class="muted small">正在整理待发送内容…</div>
        <template v-if="preview">
          <dl class="kv">
            <dt>分析模型</dt>
            <dd>{{ preview.llm.model }}（{{ preview.llm.local ? "本机模型" : "远端模型" }}）· 今日已用 {{ status?.llm?.used_today ?? preview.llm.used_today }}/{{ preview.llm.daily_limit }} 次</dd>
            <dt>发送内容</dt>
            <dd>
              本轮检索记录、可疑信号、知识条目目录（标题与摘要）、相关条目当前正文，共 {{ preview.payload_chars }} 字；
              不含聊天历史，不含文献本地全文。
            </dd>
          </dl>
          <details>
            <summary>查看将发送的完整内容</summary>
            <div class="excerpt" style="max-height: 420px">{{ JSON.stringify(preview.payload, null, 2) }}</div>
          </details>
          <div v-if="preview.requires_confirmation" class="notice notice--amber">
            这是一条真实记录，将发送到远端模型。摘录、出处与词语组合仍可能包含健康相关信息。
            <label class="small" style="display: block; margin-top: 4px">
              <input v-model="confirmed" type="checkbox" /> 我已查看上述内容，确认将这一条记录发送给 {{ preview.llm.model }}
            </label>
          </div>
          <div class="row">
            <button
              type="button"
              class="btn btn--primary"
              :disabled="busy || (preview.requires_confirmation && !confirmed)"
              @click="runDiagnosis"
            >
              {{ busy ? "诊断中…" : "发送并诊断" }}
            </button>
            <button type="button" class="btn" @click="mode = ''">取消</button>
          </div>
        </template>
      </div>

      <div v-if="mode === 'manual' && list" class="stack">
        <DiagnosisForm v-model="manual" :taxonomy="list.taxonomy" :layer-labels="list.layer_labels" />
        <div class="row">
          <button type="button" class="btn btn--primary" :disabled="busy || !manual.summary.trim()" @click="saveManual">保存为待审核</button>
          <button type="button" class="btn" @click="mode = ''">取消</button>
        </div>
      </div>

      <div v-if="list && !list.findings.length && !mode" class="muted small">这一轮还没有问题记录。</div>
      <div v-for="f in list?.findings ?? []" :key="f.finding_id" class="row">
        <span class="chip" :class="findingStatusClass(f.status)">{{ findingStatusLabel(f.status) }}</span>
        <a :href="`#/findings/${f.finding_id}`">{{ f.summary }}</a>
        <span class="small muted">{{ f.source === "ai" ? "AI 诊断" : "人工记录" }} · {{ formatTime(f.created_at) }}</span>
      </div>
    </div>
  </div>
</template>
