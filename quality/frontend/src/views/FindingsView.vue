<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { api, errorText } from "../api";
import type { Diagnosis, Draft, Finding, FindingsResponse, RunsResponse } from "../types";
import { dataClassLabel, findingStatusClass, findingStatusLabel, formatTime, phaseLabel } from "../labels";
import { cleanDiagnosis, cloneDiagnosis } from "../diagnosis";
import DiagnosisDisplay from "../components/DiagnosisDisplay.vue";
import DiagnosisForm from "../components/DiagnosisForm.vue";

const REVIEW_DECISIONS: Record<string, string> = { adopted: "采纳", adopted_with_changes: "修改后采纳", rejected: "驳回" };

const list = ref<FindingsResponse | null>(null);
const listError = ref("");
const statusFilter = ref("");
const selectedId = ref("");
const finding = ref<Finding | null>(null);
const traceAvailable = ref(true);
const detailError = ref("");
const busy = ref(false);

const decision = ref<"adopted" | "adopted_with_changes" | "rejected">("adopted");
const comment = ref("");
const edited = ref<Diagnosis | null>(null);
const resolveStatus = ref<"resolved" | "wont_fix">("resolved");
const resolveNote = ref("");
const resolveRun = ref("");
const runs = ref<RunsResponse | null>(null);

function idFromHash(): string {
  const parts = window.location.hash.replace(/^#\/?/, "").split("/");
  return parts[0] === "findings" && parts[1] ? decodeURIComponent(parts[1]) : "";
}

function select(id: string) {
  window.location.hash = `#/findings/${encodeURIComponent(id)}`;
}

function onHashChange() {
  const id = idFromHash();
  if (id !== selectedId.value) selectedId.value = id;
}

async function loadList() {
  try {
    const qs = statusFilter.value ? `?status=${statusFilter.value}` : "";
    list.value = await api.get<FindingsResponse>(`/findings/${qs}`);
    listError.value = "";
  } catch (err) {
    listError.value = errorText(err);
  }
}

async function loadDetail(id: string) {
  finding.value = null;
  detailError.value = "";
  if (!id) return;
  try {
    const resp = await api.get<{ finding: Finding; trace_available: boolean }>(`/findings/${encodeURIComponent(id)}/`);
    finding.value = resp.finding;
    traceAvailable.value = resp.trace_available;
    decision.value = "adopted";
    comment.value = "";
    edited.value = cloneDiagnosis(resp.finding.diagnosis);
    resolveNote.value = "";
    resolveRun.value = "";
  } catch (err) {
    detailError.value = errorText(err);
  }
}

async function act(path: string, body: unknown) {
  if (!finding.value) return;
  busy.value = true;
  detailError.value = "";
  try {
    const resp = await api.post<{ finding: Finding }>(`/findings/${encodeURIComponent(finding.value.finding_id)}/${path}/`, body);
    finding.value = resp.finding;
    await loadList();
  } catch (err) {
    detailError.value = errorText(err);
  } finally {
    busy.value = false;
  }
}

function submitReview() {
  const body: Record<string, unknown> = { decision: decision.value, comment: comment.value };
  if (decision.value === "adopted_with_changes" && edited.value) body.final = cleanDiagnosis(edited.value);
  void act("review", body);
}

function submitResolve() {
  void act("resolve", { status: resolveStatus.value, note: resolveNote.value, run_id: resolveRun.value || null });
}

async function makeDraft() {
  if (!finding.value) return;
  busy.value = true;
  try {
    const resp = await api.post<{ draft: Draft }>(`/findings/${encodeURIComponent(finding.value.finding_id)}/draft/`);
    window.location.hash = `#/dataset/drafts/${encodeURIComponent(resp.draft.draft_id)}`;
  } catch (err) {
    detailError.value = errorText(err);
  } finally {
    busy.value = false;
  }
}

const finalDiagnosis = computed(() => finding.value?.review?.final ?? null);
const completedRuns = computed(() => (runs.value?.runs ?? []).filter((r) => r.status === "completed"));

watch(selectedId, (id) => void loadDetail(id));
watch(statusFilter, () => void loadList());

onMounted(async () => {
  window.addEventListener("hashchange", onHashChange);
  selectedId.value = idFromHash();
  await loadList();
  try {
    runs.value = await api.get<RunsResponse>("/runs/");
  } catch {
    runs.value = null;
  }
});
onBeforeUnmount(() => window.removeEventListener("hashchange", onHashChange));
</script>

<template>
  <main class="page page--split">
    <section class="panel">
      <div class="panel__head">
        <h3>问题审核</h3>
        <span class="spacer" />
        <select v-model="statusFilter" aria-label="状态">
          <option value="">全部状态</option>
          <option v-for="(label, key) in list?.status_labels ?? {}" :key="key" :value="key">{{ label }}</option>
        </select>
      </div>
      <div v-if="listError" class="panel__body"><div class="notice notice--danger">{{ listError }}</div></div>
      <div v-if="list && !list.findings.length" class="empty">
        暂无问题记录。<br /><span class="small">在“检索记录”中对某一轮发起 AI 诊断或手动记录问题。</span>
      </div>
      <div class="list">
        <button
          v-for="f in list?.findings ?? []"
          :key="f.finding_id"
          type="button"
          class="list__item"
          :class="{ 'list__item--active': f.finding_id === selectedId }"
          @click="select(f.finding_id)"
        >
          <div class="row">
            <span class="chip" :class="findingStatusClass(f.status)">{{ findingStatusLabel(f.status) }}</span>
            <span class="list__title">{{ f.summary }}</span>
          </div>
          <div class="small muted">
            {{ list?.layer_labels[f.layer ?? ""] ?? f.layer }} · {{ list?.taxonomy[f.layer ?? ""]?.[f.problem_type ?? ""] ?? f.problem_type }}
          </div>
          <div class="small muted">
            {{ f.source === "ai" ? "AI 诊断" : "人工记录" }} · {{ dataClassLabel(f.data_class) }} · {{ formatTime(f.created_at) }}
          </div>
        </button>
      </div>
    </section>

    <section class="stack">
      <div v-if="!selectedId" class="panel empty">从左侧选择一条问题记录。</div>
      <div v-if="detailError" class="panel panel__body"><div class="notice notice--danger">{{ detailError }}</div></div>

      <template v-if="finding && list">
        <div class="panel">
          <div class="panel__head">
            <h3>问题记录</h3>
            <span class="chip" :class="findingStatusClass(finding.status)">{{ findingStatusLabel(finding.status) }}</span>
            <span class="chip">{{ finding.source === "ai" ? "AI 诊断" : "人工记录" }}</span>
            <span class="chip" :class="finding.data_class === 'real' ? 'chip--amber' : ''">{{ dataClassLabel(finding.data_class) }}</span>
          </div>
          <div class="panel__body stack">
            <dl class="kv">
              <dt>检索记录</dt>
              <dd>
                <a v-if="traceAvailable" :href="`#/traces/${finding.trace_id}`"><code>{{ finding.trace_id }}</code></a>
                <template v-else><code>{{ finding.trace_id }}</code> <span class="muted">（原始记录已清理，以下为创建时的快照）</span></template>
                · {{ formatTime(finding.trace_snapshot.started_at) }} · {{ finding.trace_snapshot.phases.map(phaseLabel).join("、") }}
                · {{ finding.trace_snapshot.calls.length }} 次调用
              </dd>
              <template v-if="finding.analysis">
                <dt>分析模型</dt>
                <dd>
                  {{ finding.analysis.model }}（{{ finding.analysis.local_model ? "本机" : "远端" }}）
                  {{ finding.analysis.confirmed_remote_send ? "· 发送前已人工确认" : "" }} · {{ formatTime(finding.analysis.generated_at) }}
                </dd>
              </template>
              <template v-if="finding.signals_snapshot.length">
                <dt>可疑信号</dt>
                <dd>
                  <span v-for="s in finding.signals_snapshot" :key="s.code" class="chip" style="margin: 0 4px 4px 0">{{ s.label }}</span>
                </dd>
              </template>
              <template v-if="finding.case_id">
                <dt>评测案例</dt>
                <dd><a :href="`#/dataset/cases/${finding.case_id}`"><code>{{ finding.case_id }}</code></a></dd>
              </template>
            </dl>
          </div>
        </div>

        <div class="panel">
          <div class="panel__head">
            <h3>{{ finding.source === "ai" ? "AI 诊断" : "人工诊断" }}</h3>
            <span class="muted small">根因为待验证的假设</span>
          </div>
          <div class="panel__body">
            <DiagnosisDisplay :diagnosis="finding.diagnosis" :taxonomy="list.taxonomy" :layer-labels="list.layer_labels" />
          </div>
        </div>

        <div v-if="finding.review" class="panel">
          <div class="panel__head">
            <h3>审核结论</h3>
            <span class="muted small">{{ formatTime(finding.review.reviewed_at) }}</span>
          </div>
          <div class="panel__body stack">
            <div>
              {{ REVIEW_DECISIONS[finding.review.decision] ?? finding.review.decision }}
              <span v-if="finding.review.comment" class="muted"> · {{ finding.review.comment }}</span>
            </div>
            <DiagnosisDisplay
              v-if="finding.review.decision === 'adopted_with_changes' && finalDiagnosis"
              :diagnosis="finalDiagnosis"
              :taxonomy="list.taxonomy"
              :layer-labels="list.layer_labels"
            />
          </div>
        </div>

        <div v-if="finding.status === 'pending_review'" class="panel">
          <div class="panel__head"><h3>人工审核</h3></div>
          <div class="panel__body stack">
            <div class="row">
              <label><input v-model="decision" type="radio" value="adopted" /> 采纳为 Badcase</label>
              <label><input v-model="decision" type="radio" value="adopted_with_changes" /> 修改后采纳</label>
              <label><input v-model="decision" type="radio" value="rejected" /> 驳回</label>
            </div>
            <DiagnosisForm
              v-if="decision === 'adopted_with_changes' && edited"
              v-model="edited"
              :taxonomy="list.taxonomy"
              :layer-labels="list.layer_labels"
            />
            <label class="field">审核意见<textarea v-model="comment" rows="2" /></label>
            <div class="row">
              <button type="button" class="btn btn--primary" :disabled="busy" @click="submitReview">提交审核</button>
            </div>
          </div>
        </div>

        <div v-if="finding.status === 'badcase_open'" class="panel">
          <div class="panel__head"><h3>处理 Badcase</h3></div>
          <div class="panel__body stack">
            <div class="grid-2">
              <label class="field">
                结果
                <select v-model="resolveStatus">
                  <option value="resolved">已解决</option>
                  <option value="wont_fix">不修复</option>
                </select>
              </label>
              <label class="field">
                验证运行（可选）
                <select v-model="resolveRun">
                  <option value="">不关联</option>
                  <option v-for="r in completedRuns" :key="r.run_id" :value="r.run_id">{{ r.label }}（{{ formatTime(r.created_at) }}）</option>
                </select>
              </label>
            </div>
            <label class="field">说明<textarea v-model="resolveNote" rows="2" /></label>
            <div class="row">
              <button type="button" class="btn btn--primary" :disabled="busy" @click="submitResolve">提交</button>
            </div>
          </div>
        </div>

        <div v-if="finding.status === 'badcase_open' || finding.status === 'resolved'" class="panel">
          <div class="panel__head">
            <h3>评测案例</h3>
            <span class="muted small">把 Badcase 改写成合成案例并加入评测集，用于回归验证</span>
          </div>
          <div class="panel__body row">
            <a v-if="finding.draft_id" :href="`#/dataset/drafts/${finding.draft_id}`">打开案例草稿</a>
            <button v-else type="button" class="btn" :disabled="busy" @click="makeDraft">生成评测案例草稿</button>
          </div>
        </div>

        <div v-if="finding.resolution" class="panel">
          <div class="panel__head"><h3>处理结果</h3></div>
          <div class="panel__body small">
            {{ findingStatusLabel(finding.resolution.status) }} · {{ formatTime(finding.resolution.at) }}
            <template v-if="finding.resolution.run_id"> · 验证运行 <a :href="`#/runs/${finding.resolution.run_id}`"><code>{{ finding.resolution.run_id }}</code></a></template>
            <div v-if="finding.resolution.note">{{ finding.resolution.note }}</div>
          </div>
        </div>

        <div class="panel">
          <div class="panel__head"><h3>变更记录</h3></div>
          <div class="panel__body">
            <table class="tbl">
              <tbody>
                <tr v-for="(h, i) in finding.history" :key="i">
                  <td class="small" style="white-space: nowrap">{{ formatTime(h.at) }}</td>
                  <td class="small">
                    {{ h.action }}
                    <template v-if="h.to"> → {{ findingStatusLabel(h.to) }}</template>
                    <span v-if="h.note" class="muted"> · {{ h.note }}</span>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </template>
    </section>
  </main>
</template>
