<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { api, errorText } from "../api";
import type { DatasetResponse, Draft, EvalCase } from "../types";
import { caseTypeLabel, categoryLabel, formatTime, shortHash } from "../labels";

type Selection = { kind: "cases" | "drafts"; id: string };

const data = ref<DatasetResponse | null>(null);
const drafts = ref<Draft[]>([]);
const error = ref("");
const tab = ref<"cases" | "drafts">("cases");
const reviewFilter = ref("");
const selection = ref<Selection>({ kind: "cases", id: "" });

const draft = ref<Draft | null>(null);
const draftText = ref("");
const draftParseError = ref("");
const confirmSynthetic = ref(false);
const reviewNote = ref("");
const busy = ref(false);
const actionError = ref("");

function fromHash(): Selection {
  const parts = window.location.hash.replace(/^#\/?/, "").split("/");
  if (parts[0] !== "dataset") return { kind: "cases", id: "" };
  const kind = parts[1] === "drafts" ? "drafts" : "cases";
  return { kind, id: parts[2] ? decodeURIComponent(parts[2]) : "" };
}

function go(kind: "cases" | "drafts", id: string) {
  window.location.hash = `#/dataset/${kind}/${encodeURIComponent(id)}`;
}

function onHashChange() {
  const next = fromHash();
  if (next.kind !== selection.value.kind || next.id !== selection.value.id) selection.value = next;
}

async function load() {
  try {
    const [ds, dr] = await Promise.all([
      api.get<DatasetResponse>("/dataset/"),
      api.get<{ drafts: Draft[] }>("/drafts/"),
    ]);
    data.value = ds;
    drafts.value = dr.drafts;
    error.value = "";
  } catch (err) {
    error.value = errorText(err);
  }
}

const cases = computed(() =>
  (data.value?.cases ?? []).filter((c) => !reviewFilter.value || c.review.status === reviewFilter.value),
);
const pendingCount = computed(() => (data.value?.cases ?? []).filter((c) => c.review.status !== "approved").length);
const selectedCase = computed<EvalCase | null>(() =>
  selection.value.kind === "cases" ? (data.value?.cases.find((c) => c.case_id === selection.value.id) ?? null) : null,
);

async function loadDraft(id: string) {
  draft.value = null;
  if (!id) return;
  try {
    draft.value = (await api.get<{ draft: Draft }>(`/drafts/${encodeURIComponent(id)}/`)).draft;
    draftText.value = JSON.stringify(draft.value.case, null, 2);
    draftParseError.value = "";
  } catch (err) {
    actionError.value = errorText(err);
  }
}

async function saveDraft() {
  if (!draft.value) return;
  let parsed: unknown;
  try {
    parsed = JSON.parse(draftText.value);
    draftParseError.value = "";
  } catch (err) {
    draftParseError.value = `不是合法 JSON：${errorText(err)}`;
    return;
  }
  busy.value = true;
  try {
    const saved = (await api.post<{ draft: Draft }>(`/drafts/${encodeURIComponent(draft.value.draft_id)}/`, { case: parsed })).draft;
    draft.value = saved;
    drafts.value = drafts.value.map((d) => (d.draft_id === saved.draft_id ? saved : d));
    actionError.value = "";
  } catch (err) {
    actionError.value = errorText(err);
  } finally {
    busy.value = false;
  }
}

async function promote() {
  if (!draft.value) return;
  busy.value = true;
  try {
    const resp = await api.post<{ draft: Draft; case: EvalCase }>(
      `/drafts/${encodeURIComponent(draft.value.draft_id)}/promote/`,
      { confirm_synthetic: confirmSynthetic.value, note: reviewNote.value },
    );
    await load();
    go("cases", resp.case.case_id);
  } catch (err) {
    actionError.value = errorText(err);
  } finally {
    busy.value = false;
  }
}

async function approve() {
  if (!selectedCase.value) return;
  busy.value = true;
  try {
    await api.post(`/dataset/cases/${encodeURIComponent(selectedCase.value.case_id)}/approve/`, {
      confirm_synthetic: confirmSynthetic.value,
      note: reviewNote.value,
    });
    await load();
    actionError.value = "";
  } catch (err) {
    actionError.value = errorText(err);
  } finally {
    busy.value = false;
  }
}

watch(
  selection,
  (sel) => {
    tab.value = sel.kind;
    confirmSynthetic.value = false;
    reviewNote.value = "";
    actionError.value = "";
    if (sel.kind === "drafts") void loadDraft(sel.id);
  },
  { deep: true },
);

onMounted(async () => {
  window.addEventListener("hashchange", onHashChange);
  selection.value = fromHash();
  tab.value = selection.value.kind;
  await load();
});
onBeforeUnmount(() => window.removeEventListener("hashchange", onHashChange));
</script>

<template>
  <main class="page page--split">
    <section class="panel">
      <div class="panel__head">
        <h3>评测集</h3>
        <span v-if="data" class="muted small">v{{ data.meta.version }} · <code>{{ shortHash(data.sha256, 10) }}</code></span>
      </div>
      <div v-if="error" class="panel__body"><div class="notice notice--danger">{{ error }}</div></div>
      <div v-if="data" class="panel__body small" style="border-bottom: 1px solid var(--border-soft)">
        <div><strong>{{ data.meta.title }}</strong></div>
        <div class="muted">{{ data.cases.length }} 个案例 · {{ pendingCount }} 个待审核 · {{ data.directory }}</div>
        <div v-for="e in data.errors" :key="e.file" class="notice notice--danger" style="margin-top: 6px">{{ e.file }}：{{ e.error }}</div>
      </div>
      <div class="panel__body row" style="border-bottom: 1px solid var(--border-soft)">
        <button type="button" class="nav__item" :class="{ 'nav__item--active': tab === 'cases' }" @click="tab = 'cases'">案例</button>
        <button type="button" class="nav__item" :class="{ 'nav__item--active': tab === 'drafts' }" @click="tab = 'drafts'">
          草稿（{{ drafts.filter((d) => d.status === "draft").length }}）
        </button>
        <span class="spacer" />
        <select v-if="tab === 'cases'" v-model="reviewFilter" aria-label="审核状态">
          <option value="">全部</option>
          <option value="pending">待审核</option>
          <option value="approved">已审核</option>
        </select>
      </div>
      <div v-if="tab === 'cases'" class="list">
        <button
          v-for="c in cases"
          :key="c.case_id"
          type="button"
          class="list__item"
          :class="{ 'list__item--active': selection.kind === 'cases' && selection.id === c.case_id }"
          @click="go('cases', c.case_id)"
        >
          <div class="row">
            <span class="chip" :class="c.review.status === 'approved' ? 'chip--herb' : 'chip--amber'">
              {{ c.review.status === "approved" ? "已审核" : "待审核" }}
            </span>
            <span class="list__title">{{ c.title }}</span>
          </div>
          <div class="small muted"><code>{{ c.case_id }}</code> · {{ categoryLabel(c.category) }} · {{ caseTypeLabel(c.case_type) }}</div>
        </button>
      </div>
      <div v-else class="list">
        <div v-if="!drafts.length" class="empty small">暂无草稿。在“问题审核”中对已采纳的 Badcase 生成。</div>
        <button
          v-for="d in drafts"
          :key="d.draft_id"
          type="button"
          class="list__item"
          :class="{ 'list__item--active': selection.kind === 'drafts' && selection.id === d.draft_id }"
          @click="go('drafts', d.draft_id)"
        >
          <div class="row">
            <span class="chip" :class="d.status === 'promoted' ? 'chip--herb' : 'chip--amber'">{{ d.status === "promoted" ? "已转为案例" : "草稿" }}</span>
            <span class="list__title">{{ d.case.title }}</span>
          </div>
          <div class="small muted">{{ formatTime(d.updated_at) }} · 来自 {{ d.finding_id }}</div>
        </button>
      </div>
    </section>

    <section class="stack">
      <div v-if="actionError" class="panel panel__body"><div class="notice notice--danger">{{ actionError }}</div></div>

      <template v-if="selection.kind === 'cases'">
        <div v-if="!selectedCase" class="panel empty">选择一个案例查看与审核。</div>
        <template v-else>
          <div class="panel">
            <div class="panel__head">
              <h3>{{ selectedCase.title }}</h3>
              <code class="muted">{{ selectedCase.case_id }}</code>
              <span class="chip" :class="selectedCase.review.status === 'approved' ? 'chip--herb' : 'chip--amber'">
                {{ selectedCase.review.status === "approved" ? "已审核" : "待审核" }}
              </span>
            </div>
            <div class="panel__body stack">
              <dl class="kv">
                <dt>类别</dt>
                <dd>{{ categoryLabel(selectedCase.category) }} · {{ caseTypeLabel(selectedCase.case_type) }}</dd>
                <dt>期望</dt>
                <dd>{{ selectedCase.expectation === "empty" ? "知识缺口：检索为空才算通过" : "检出关键证据并交给模型" }}</dd>
                <dt>检索请求</dt>
                <dd>{{ selectedCase.request.query }} <span class="muted">· 主题 {{ selectedCase.request.topics?.join("、") || "未指定" }} · 上限 {{ selectedCase.request.limit }}</span></dd>
                <template v-if="selectedCase.acceptable_sources.length">
                  <dt>可接受来源</dt>
                  <dd><code v-for="s in selectedCase.acceptable_sources" :key="s" style="margin-right: 8px">{{ s }}</code></dd>
                </template>
                <dt>来源</dt>
                <dd>
                  {{ selectedCase.origin.kind === "badcase" ? "由 Badcase 转化" : "人工构建的合成案例" }}
                  <template v-if="selectedCase.origin.finding_id"> · <a :href="`#/findings/${selectedCase.origin.finding_id}`">{{ selectedCase.origin.finding_id }}</a></template>
                  <span v-if="selectedCase.origin.note" class="muted"> · {{ selectedCase.origin.note }}</span>
                </dd>
                <dt>审核</dt>
                <dd>
                  {{ selectedCase.review.status === "approved" ? `已审核 · ${formatTime(selectedCase.review.reviewed_at)}` : "待审核" }}
                  <span v-if="selectedCase.review.note" class="muted"> · {{ selectedCase.review.note }}</span>
                </dd>
                <template v-if="selectedCase.notes">
                  <dt>备注</dt>
                  <dd>{{ selectedCase.notes }}</dd>
                </template>
              </dl>
              <table v-if="selectedCase.evidence_points.length" class="tbl">
                <thead><tr><th>证据点</th><th>字面初筛短语</th><th></th></tr></thead>
                <tbody>
                  <tr v-for="p in selectedCase.evidence_points" :key="p.point_id" :class="{ 'is-dim': !p.required }">
                    <td>{{ p.description }}<div class="small muted"><code>{{ p.point_id }}</code></div></td>
                    <td class="small">{{ p.phrases.map((x) => `“${x}”`).join(" / ") }}</td>
                    <td class="small">{{ p.required ? "必需" : "可选" }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
          <div v-if="selectedCase.review.status !== 'approved'" class="panel">
            <div class="panel__head"><h3>人工审核</h3><span class="muted small">审核结果写入 Git 跟踪的评测集文件，请随代码提交</span></div>
            <div class="panel__body stack">
              <label class="small">
                <input v-model="confirmSynthetic" type="checkbox" />
                已核对：案例为合成内容、不含真实健康信息；证据点描述与可接受来源准确
              </label>
              <label class="field">审核备注<input v-model="reviewNote" type="text" maxlength="500" /></label>
              <div class="row">
                <button type="button" class="btn btn--primary" :disabled="busy || !confirmSynthetic" @click="approve">审核通过</button>
              </div>
            </div>
          </div>
        </template>
      </template>

      <template v-else>
        <div v-if="!draft" class="panel empty">选择一个草稿。</div>
        <template v-else>
          <div class="panel">
            <div class="panel__head">
              <h3>案例草稿</h3>
              <code class="muted">{{ draft.draft_id }}</code>
              <span class="chip" :class="draft.status === 'promoted' ? 'chip--herb' : 'chip--amber'">{{ draft.status === "promoted" ? "已转为案例" : "草稿" }}</span>
            </div>
            <div class="panel__body stack">
              <dl class="kv">
                <dt>来源问题</dt>
                <dd><a :href="`#/findings/${draft.finding_id}`">{{ draft.finding_id }}</a> · {{ draft.data_class === "real" ? "真实记录（未记录查询原文）" : "模拟数据" }}</dd>
                <template v-if="draft.promoted_case_id">
                  <dt>正式案例</dt>
                  <dd><a :href="`#/dataset/cases/${draft.promoted_case_id}`"><code>{{ draft.promoted_case_id }}</code></a></dd>
                </template>
              </dl>
              <div v-if="draft.status === 'draft'" class="notice notice--amber">
                <div v-for="t in draft.todo" :key="t">· {{ t }}</div>
              </div>
              <div v-if="draft.validation_errors.length" class="notice notice--danger">
                <div>尚未通过校验：</div>
                <div v-for="e in draft.validation_errors" :key="e" class="small">· {{ e }}</div>
              </div>
              <label class="field">
                案例内容（JSON，字段见评测集说明）
                <textarea v-model="draftText" rows="22" class="mono" :readonly="draft.status !== 'draft'" spellcheck="false" />
              </label>
              <div v-if="draftParseError" class="notice notice--danger">{{ draftParseError }}</div>
              <div v-if="draft.status === 'draft'" class="row">
                <button type="button" class="btn" :disabled="busy" @click="saveDraft">保存并校验</button>
              </div>
            </div>
          </div>
          <div v-if="draft.status === 'draft'" class="panel">
            <div class="panel__head"><h3>审核并加入评测集</h3></div>
            <div class="panel__body stack">
              <label class="small">
                <input v-model="confirmSynthetic" type="checkbox" />
                已改写为合成内容、不含真实健康信息，并核对了证据点与可接受来源
              </label>
              <label class="field">审核备注<input v-model="reviewNote" type="text" maxlength="500" /></label>
              <div class="row">
                <button
                  type="button"
                  class="btn btn--primary"
                  :disabled="busy || !confirmSynthetic || draft.validation_errors.length > 0"
                  @click="promote"
                >
                  加入评测集
                </button>
                <span v-if="draft.validation_errors.length" class="small muted">先保存并通过校验</span>
              </div>
            </div>
          </div>
        </template>
      </template>
    </section>
  </main>
</template>
