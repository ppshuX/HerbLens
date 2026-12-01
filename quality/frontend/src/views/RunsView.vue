<script setup lang="ts">
import { computed, inject, onBeforeUnmount, onMounted, ref, watch, type Ref } from "vue";
import { api, errorText } from "../api";
import type { CompareResponse, Run, RunsResponse, StatusResponse } from "../types";
import {
  categoryLabel,
  formatMs,
  formatTime,
  percent,
  runStatusLabel,
  shortHash,
  verdictLabel,
} from "../labels";
import CaseResultCard from "../components/CaseResultCard.vue";
import RunCompare from "../components/RunCompare.vue";
import StackBar, { type BarSegment } from "../components/StackBar.vue";

const status = inject<Ref<StatusResponse | null>>("status", ref(null));
const refreshStatus = inject<() => Promise<void>>("refreshStatus", async () => {});

const runs = ref<RunsResponse | null>(null);
const listError = ref("");
const selectedId = ref("");
const run = ref<Run | null>(null);
const runError = ref("");
const compareWith = ref("");
const compareData = ref<CompareResponse | null>(null);
const compareError = ref("");
const verdictFilter = ref("");

const showForm = ref(false);
const form = ref({ label: "", question: "", hypothesis: "", baseline_run_id: "", use_ai: false, allow_stale: false });
const submitting = ref(false);
const formError = ref("");

const llmReady = computed(() => status.value?.llm?.configured ?? false);
const serverStale = computed(() => status.value?.herblens.code?.server_matches_disk === false);
const herblensDown = computed(() => status.value?.herblens.reachable === false);

function idFromHash(): string {
  const parts = window.location.hash.replace(/^#\/?/, "").split("/");
  return parts[0] === "runs" && parts[1] ? decodeURIComponent(parts[1]) : "";
}

function select(id: string) {
  window.location.hash = `#/runs/${encodeURIComponent(id)}`;
}

function onHashChange() {
  const id = idFromHash();
  if (id !== selectedId.value) selectedId.value = id;
}

async function loadRuns() {
  try {
    runs.value = await api.get<RunsResponse>("/runs/");
    listError.value = "";
    if (!selectedId.value && runs.value.runs.length) select(runs.value.runs[0].run_id);
  } catch (err) {
    listError.value = errorText(err);
  }
}

async function loadRun(id: string) {
  if (!id) {
    run.value = null;
    return;
  }
  try {
    const resp = await api.get<{ run: Run }>(`/runs/${encodeURIComponent(id)}/`);
    const previous = run.value?.run_id;
    run.value = resp.run;
    runError.value = "";
    if (previous !== id) {
      const base = resp.run.experiment.baseline_run_id;
      compareWith.value = base && base !== id ? base : "";
    }
  } catch (err) {
    run.value = null;
    runError.value = errorText(err);
  }
}

async function loadCompare() {
  compareData.value = null;
  compareError.value = "";
  if (!run.value || !compareWith.value || run.value.status !== "completed") return;
  try {
    compareData.value = await api.get<CompareResponse>(
      `/runs/compare/?base=${encodeURIComponent(compareWith.value)}&target=${encodeURIComponent(run.value.run_id)}`,
    );
  } catch (err) {
    compareError.value = errorText(err);
  }
}

function openForm() {
  form.value = {
    label: "",
    question: "",
    hypothesis: "",
    baseline_run_id: runs.value?.baseline_run_id ?? "",
    use_ai: llmReady.value,
    allow_stale: false,
  };
  formError.value = "";
  showForm.value = true;
  void refreshStatus();
}

async function submit() {
  submitting.value = true;
  formError.value = "";
  try {
    const body = { ...form.value, baseline_run_id: form.value.baseline_run_id || null };
    const created = await api.post<{ run_id: string }>("/runs/", body);
    showForm.value = false;
    await loadRuns();
    select(created.run_id);
  } catch (err) {
    formError.value = errorText(err);
  } finally {
    submitting.value = false;
  }
}

async function setBaseline() {
  if (!run.value) return;
  try {
    await api.post(`/runs/${encodeURIComponent(run.value.run_id)}/baseline/`);
    await loadRuns();
  } catch (err) {
    runError.value = errorText(err);
  }
}

const otherRuns = computed(() =>
  (runs.value?.runs ?? []).filter((r) => r.run_id !== selectedId.value && r.status === "completed"),
);
const isBaseline = computed(() => !!run.value && runs.value?.baseline_run_id === run.value.run_id);
const filteredResults = computed(() =>
  (run.value?.results ?? []).filter((r) => !verdictFilter.value || r.verdict === verdictFilter.value),
);

const verdictSegments = computed<BarSegment[]>(() => {
  const s = run.value?.summary;
  if (!s) return [];
  return [
    { label: "通过", value: s.pass, tone: "herb" },
    { label: "部分通过", value: s.partial, tone: "amber" },
    { label: "失败", value: s.fail, tone: "danger" },
    { label: "异常", value: s.error, tone: "muted" },
  ];
});
const pointSegments = computed<BarSegment[]>(() => {
  const s = run.value?.summary;
  if (!s) return [];
  return [
    { label: "已交给模型", value: s.required_points.delivered, tone: "herb" },
    { label: "仅在条目正文", value: s.required_points.body_only, tone: "amber" },
    { label: "缺失", value: s.required_points.missing, tone: "danger" },
  ];
});

let timer: number | undefined;
function schedulePoll() {
  window.clearInterval(timer);
  const running = run.value?.status === "running" || runs.value?.runs.some((r) => r.status === "running");
  if (running) {
    timer = window.setInterval(async () => {
      await loadRuns();
      await loadRun(selectedId.value);
      if (run.value?.status !== "running" && !runs.value?.runs.some((r) => r.status === "running")) {
        window.clearInterval(timer);
        void loadCompare();
      }
    }, 1500);
  }
}

watch(selectedId, async (id) => {
  await loadRun(id);
  await loadCompare();
  schedulePoll();
});
watch(compareWith, () => void loadCompare());

onMounted(async () => {
  window.addEventListener("hashchange", onHashChange);
  selectedId.value = idFromHash();
  await loadRuns();
  schedulePoll();
});
onBeforeUnmount(() => {
  window.removeEventListener("hashchange", onHashChange);
  window.clearInterval(timer);
});
</script>

<template>
  <main class="page page--split">
    <section class="panel">
      <div class="panel__head">
        <h3>评测实验</h3>
        <span class="spacer" />
        <button type="button" class="btn btn--primary btn--small" :disabled="herblensDown" @click="openForm">新建评测</button>
      </div>
      <div v-if="listError" class="panel__body"><div class="notice notice--danger">{{ listError }}</div></div>
      <div v-if="runs && !runs.runs.length" class="empty">还没有评测运行。<br /><span class="small">运行一次并设为基线后，后续修改即可与之对比。</span></div>
      <div class="list">
        <button
          v-for="r in runs?.runs ?? []"
          :key="r.run_id"
          type="button"
          class="list__item"
          :class="{ 'list__item--active': r.run_id === selectedId }"
          @click="select(r.run_id)"
        >
          <div class="row">
            <span class="list__title">{{ r.label }}</span>
            <span v-if="runs?.baseline_run_id === r.run_id" class="chip chip--herb">基线</span>
            <span v-if="r.status !== 'completed'" class="chip" :class="r.status === 'running' ? '' : 'chip--danger'">
              {{ runStatusLabel(r.status) }}{{ r.status === "running" ? ` ${r.progress.done}/${r.progress.total}` : "" }}
            </span>
          </div>
          <div class="small muted">
            {{ formatTime(r.created_at) }} · {{ r.judge.mode === "rule" ? "初筛" : "初筛 + AI" }} · 提交 {{ shortHash(r.git_commit, 7) }}
          </div>
          <div v-if="r.summary" class="small">
            通过 {{ r.summary.pass }} · 部分 {{ r.summary.partial }} · 失败 {{ r.summary.fail }}
            <template v-if="r.summary.error"> · 异常 {{ r.summary.error }}</template>
          </div>
        </button>
      </div>
    </section>

    <section class="stack">
      <div v-if="showForm" class="panel">
        <div class="panel__head">
          <h3>新建评测</h3>
          <span class="muted small">直接调用 HerbLens 内部检索接口，不经过 Agent 流程</span>
        </div>
        <div class="panel__body stack">
          <div class="grid-2">
            <label class="field">名称<input v-model="form.label" type="text" maxlength="80" placeholder="如：初始基线 / 摘录按证据点截取" /></label>
            <label class="field">
              对比基线
              <select v-model="form.baseline_run_id">
                <option value="">不对比</option>
                <option v-for="r in runs?.runs.filter((x) => x.status === 'completed') ?? []" :key="r.run_id" :value="r.run_id">
                  {{ r.label }}（{{ formatTime(r.created_at) }}）{{ runs?.baseline_run_id === r.run_id ? " · 当前基线" : "" }}
                </option>
              </select>
            </label>
          </div>
          <label class="field">实验问题<textarea v-model="form.question" rows="2" placeholder="这次评测要回答什么问题？" /></label>
          <label class="field">假设<textarea v-model="form.hypothesis" rows="2" placeholder="预期哪些案例会变化、为什么？" /></label>
          <label class="small">
            <input v-model="form.use_ai" type="checkbox" :disabled="!llmReady" />
            使用 AI 语义评价证据点{{ llmReady ? `（${status?.llm?.model}，按案例计入每日调用上限）` : "（未配置质量分析模型，仅做字面初筛）" }}
          </label>
          <div v-if="serverStale" class="notice notice--amber">
            HerbLens 检索代码在服务启动后被修改，当前服务运行的仍是旧代码。建议重启 HerbLens 后再评测。
            <label class="small" style="display: block; margin-top: 4px">
              <input v-model="form.allow_stale" type="checkbox" /> 仍然运行（结果会标记为不代表磁盘上的代码）
            </label>
          </div>
          <div v-if="formError" class="notice notice--danger">{{ formError }}</div>
          <div class="row">
            <button type="button" class="btn btn--primary" :disabled="submitting" @click="submit">{{ submitting ? "启动中…" : "开始评测" }}</button>
            <button type="button" class="btn" @click="showForm = false">取消</button>
          </div>
        </div>
      </div>

      <div v-if="runError" class="panel panel__body"><div class="notice notice--danger">{{ runError }}</div></div>
      <div v-if="!run && !showForm && !runError" class="panel empty">选择一次评测运行，或新建评测。</div>

      <template v-if="run">
        <div class="panel">
          <div class="panel__head">
            <h3>{{ run.label }}</h3>
            <span class="chip" :class="run.status === 'completed' ? 'chip--herb' : run.status === 'running' ? '' : 'chip--danger'">
              {{ runStatusLabel(run.status) }}{{ run.status === "running" ? ` ${run.progress.done}/${run.progress.total}` : "" }}
            </span>
            <span v-if="isBaseline" class="chip chip--herb">当前基线</span>
            <span class="spacer" />
            <button v-if="run.status === 'completed' && !isBaseline" type="button" class="btn btn--small" @click="setBaseline">设为基线</button>
          </div>
          <div class="panel__body stack">
            <div v-if="run.error" class="notice notice--danger">{{ run.error }}</div>
            <div v-for="w in run.warnings" :key="w" class="notice notice--amber">{{ w }}</div>
            <div v-if="run.summary?.screening_only" class="notice notice--amber">
              {{ run.summary.screening_only }} 个证据类案例为“初筛结论”：字面短语匹配只用于初筛，不能替代语义与证据支持判断，需人工复核。
            </div>
            <div v-if="run.summary?.unreviewed_cases" class="notice">
              本次有 {{ run.summary.unreviewed_cases }} 个案例尚未经人工审核，结论仅供参考。
            </div>
            <dl class="kv">
              <dt>时间</dt>
              <dd>{{ formatTime(run.created_at) }} → {{ formatTime(run.finished_at) }}</dd>
              <template v-if="run.experiment.question">
                <dt>实验问题</dt>
                <dd>{{ run.experiment.question }}</dd>
              </template>
              <template v-if="run.experiment.hypothesis">
                <dt>假设</dt>
                <dd>{{ run.experiment.hypothesis }}</dd>
              </template>
            </dl>
            <details>
              <summary>
                环境与版本信息（提交 {{ shortHash(run.environment.git_commit, 10) }} · 知识库 {{ shortHash(run.environment.knowledge_fingerprint, 12) }} · 评测集 {{ run.dataset.case_count }} 例）
              </summary>
            <dl class="kv" style="margin-top: 8px">
              <dt>代码版本</dt>
              <dd>
                <code>{{ shortHash(run.environment.git_commit, 10) }}</code>
                {{ run.environment.product_dirty ? "· 产品代码有未提交修改" : "· 工作区干净" }}
                · 检索代码 <code>{{ shortHash(run.environment.retrieval_fingerprint_current, 10) }}</code>
                {{ run.environment.server_matches_disk ? "（服务已加载）" : "（服务未重启，运行旧代码）" }}
              </dd>
              <dt>知识库</dt>
              <dd><code>{{ shortHash(run.environment.knowledge_fingerprint, 12) }}</code> · {{ run.environment.knowledge_eligible_count }} 条合格条目</dd>
              <dt>检索配置</dt>
              <dd>
                {{ run.environment.retrieval_backend }} · Embedding：{{ run.environment.embedding_model ?? "无" }} ·
                默认 {{ run.environment.retrieval_config?.tool_limit_default }} 条（上限 {{ run.environment.retrieval_config?.tool_limit_max }}）
                <div class="small muted">{{ run.environment.index }}</div>
              </dd>
              <dt>评测集</dt>
              <dd>
                {{ run.dataset.dataset_id }} v{{ run.dataset.version }} · {{ run.dataset.case_count }} 个案例{{ run.dataset.subset ? "（子集）" : "" }} ·
                <code>{{ shortHash(run.dataset.sha256, 12) }}</code>
              </dd>
              <dt>评价方式</dt>
              <dd>{{ run.judge.mode === "rule" ? "字面初筛" : `字面初筛 + AI 语义评价（${run.judge.model}）` }} · {{ run.judge.version }}</dd>
            </dl>
            </details>
          </div>
        </div>

        <div v-if="run.summary" class="panel">
          <div class="panel__head"><h3>结果分布</h3></div>
          <div class="panel__body stack">
            <StackBar :segments="verdictSegments" :total="run.summary.total" :legend="false" />
            <div class="stats">
              <div class="stat"><div class="stat__value" style="color: var(--accent-herb)">{{ run.summary.pass }}</div><div class="stat__label">通过</div></div>
              <div class="stat"><div class="stat__value" style="color: var(--amber-text)">{{ run.summary.partial }}</div><div class="stat__label">部分通过</div></div>
              <div class="stat"><div class="stat__value" style="color: var(--danger-text)">{{ run.summary.fail }}</div><div class="stat__label">失败</div></div>
              <div class="stat"><div class="stat__value">{{ run.summary.error }}</div><div class="stat__label">基础设施异常（单独计数）</div></div>
            </div>
            <div>
              <div class="section-title">必需证据点覆盖（{{ run.summary.required_points.delivered }}/{{ run.summary.required_points.total }} 已交给模型）</div>
              <StackBar :segments="pointSegments" :total="run.summary.required_points.total" />
            </div>
            <div class="small muted">
              辅助指标（不参与结论）：平均耗时 {{ formatMs(run.summary.aux.mean_latency_ms) }} ·
              平均命中 {{ run.summary.aux.mean_hits ?? "—" }} 条 ·
              非可接受来源占比 {{ percent(run.summary.aux.noise_rate) }} ·
              可接受来源排第一 {{ percent(run.summary.aux.acceptable_top1_rate) }} ·
              知识缺口案例返回非空 {{ run.summary.aux.gap_cases_with_hits }} 个
              <template v-if="run.summary.ai_judged"> · AI 评价 {{ run.summary.ai_judged }} 例，与初筛结论不同 {{ run.summary.ai_rule_disagreements }} 例</template>
              <template v-if="run.summary.ai_errors"> · AI 评价失败 {{ run.summary.ai_errors }} 例</template>
            </div>
            <table class="tbl">
              <thead>
                <tr><th>类别</th><th>通过</th><th>部分通过</th><th>失败</th><th>异常</th></tr>
              </thead>
              <tbody>
                <tr v-for="(b, cat) in run.summary.by_category" :key="cat">
                  <td>{{ categoryLabel(cat) }}</td>
                  <td>{{ b.pass }}</td>
                  <td>{{ b.partial }}</td>
                  <td>{{ b.fail }}</td>
                  <td>{{ b.error }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <div v-if="run.status === 'completed'" class="panel">
          <div class="panel__head">
            <h3>版本对比</h3>
            <select v-model="compareWith" aria-label="对比运行">
              <option value="">不对比</option>
              <option v-for="r in otherRuns" :key="r.run_id" :value="r.run_id">
                {{ r.label }}（{{ formatTime(r.created_at) }}）{{ runs?.baseline_run_id === r.run_id ? " · 基线" : "" }}
              </option>
            </select>
          </div>
          <div class="panel__body">
            <div v-if="compareError" class="notice notice--danger">{{ compareError }}</div>
            <RunCompare v-else-if="compareData" :data="compareData" />
            <div v-else class="small muted">选择一次已完成的运行作为对比基准。</div>
          </div>
        </div>

        <div class="panel">
          <div class="panel__head">
            <h3>案例结果</h3>
            <span class="muted small">{{ filteredResults.length }} / {{ run.results.length }}</span>
            <span class="spacer" />
            <select v-model="verdictFilter" aria-label="按结论筛选">
              <option value="">全部结论</option>
              <option v-for="v in ['pass', 'partial', 'fail', 'error']" :key="v" :value="v">{{ verdictLabel(v) }}</option>
            </select>
          </div>
          <div class="panel__body stack">
            <CaseResultCard v-for="r in filteredResults" :key="r.case_id" :result="r" />
          </div>
        </div>
      </template>
    </section>
  </main>
</template>
