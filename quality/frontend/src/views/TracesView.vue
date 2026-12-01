<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { api, errorText } from "../api";
import type { TraceDetailResponse, TraceListResponse, TraceSummary } from "../types";
import {
  currentLabel,
  dataClassLabel,
  decisionLabel,
  describeDropped,
  findingStatusClass,
  findingStatusLabel,
  formatMs,
  formatTime,
  layerLabel,
  phaseLabel,
  restoreLabel,
  shortHash,
  toolLabel,
} from "../labels";
import TraceCallCard from "../components/TraceCallCard.vue";
import TraceFindings from "../components/TraceFindings.vue";
import StackBar, { type BarSegment } from "../components/StackBar.vue";

const list = ref<TraceListResponse | null>(null);
const listError = ref("");
const loadingList = ref(false);
const phase = ref("");
const signal = ref("");
const dataClass = ref("");

const selectedId = ref<string>("");
const detail = ref<TraceDetailResponse | null>(null);
const detailError = ref("");
const loadingDetail = ref(false);

function idFromHash(): string {
  const parts = window.location.hash.replace(/^#\/?/, "").split("/");
  return parts[0] === "traces" && parts[1] ? decodeURIComponent(parts[1]) : "";
}

async function loadList() {
  loadingList.value = true;
  try {
    const params = new URLSearchParams();
    if (phase.value) params.set("phase", phase.value);
    if (signal.value) params.set("signal", signal.value);
    const qs = params.toString();
    list.value = await api.get<TraceListResponse>(`/traces/${qs ? `?${qs}` : ""}`);
    listError.value = "";
  } catch (err) {
    listError.value = errorText(err);
  } finally {
    loadingList.value = false;
  }
}

async function loadDetail(id: string) {
  if (!id) {
    detail.value = null;
    return;
  }
  loadingDetail.value = true;
  detailError.value = "";
  try {
    detail.value = await api.get<TraceDetailResponse>(`/traces/${encodeURIComponent(id)}/`);
  } catch (err) {
    detail.value = null;
    detailError.value = errorText(err);
  } finally {
    loadingDetail.value = false;
  }
}

function select(id: string) {
  window.location.hash = `#/traces/${encodeURIComponent(id)}`;
}

function onHashChange() {
  const id = idFromHash();
  if (id !== selectedId.value) selectedId.value = id;
}

watch(selectedId, (id) => void loadDetail(id));
watch([phase, signal], () => void loadList());

const visible = computed<TraceSummary[]>(() =>
  (list.value?.traces ?? []).filter((t) => !dataClass.value || t.data_class === dataClass.value),
);
const signalDefs = computed(() => list.value?.signal_definitions ?? {});

function signalLabel(code: string): string {
  return signalDefs.value[code]?.label ?? code;
}

const bundle = computed(() => detail.value?.bundle ?? null);
const outcome = computed(() => bundle.value?.outcome ?? null);

const totalLatency = computed(() => (bundle.value?.calls ?? []).reduce((acc, c) => acc + (c.latency_ms || 0), 0));
const callSegments = computed<BarSegment[]>(() =>
  (bundle.value?.calls ?? []).map((c, i) => {
    const label = `#${i + 1} ${toolLabel(c.tool)}`;
    return {
      label,
      value: Math.max(0, c.latency_ms || 0),
      tone: c.tool === "search_shared_knowledge" ? "herb" : c.tool === "get_knowledge" ? "amber" : "muted",
      display: formatMs(c.latency_ms),
      hint: `${label} · ${formatMs(c.latency_ms)} · 命中 ${c.hits?.length ?? 0} 条 · 交给模型 ${c.delivered.chars} 字`,
    };
  }),
);
const evidenceIssueCount = computed(
  () => (detail.value?.evidence ?? []).filter((e) => e.restore === "unrecoverable" || e.current !== "same").length,
);

onMounted(() => {
  window.addEventListener("hashchange", onHashChange);
  selectedId.value = idFromHash();
  void loadList();
});
onBeforeUnmount(() => window.removeEventListener("hashchange", onHashChange));
</script>

<template>
  <main class="page page--split">
    <section class="panel">
      <div class="panel__head">
        <h3>检索记录</h3>
        <span class="muted small">{{ list ? `${visible.length} / ${list.total}` : "" }}</span>
        <span class="spacer" />
        <button type="button" class="btn btn--small" :disabled="loadingList" @click="loadList">刷新</button>
      </div>
      <div class="panel__body row" style="border-bottom: 1px solid var(--border-soft)">
        <select v-model="phase" aria-label="阶段">
          <option value="">全部阶段</option>
          <option value="convergence">收束（阶段 3）</option>
          <option value="inquiry">问诊（阶段 1–2）</option>
          <option value="general">通用对话</option>
        </select>
        <select v-model="signal" aria-label="可疑信号">
          <option value="">全部信号</option>
          <option v-for="(def, code) in signalDefs" :key="code" :value="code">{{ def.label }}</option>
        </select>
        <select v-model="dataClass" aria-label="数据类别">
          <option value="">全部数据</option>
          <option value="real">真实记录</option>
          <option value="synthetic">模拟数据</option>
        </select>
      </div>
      <div v-if="listError" class="panel__body"><div class="notice notice--danger">{{ listError }}</div></div>
      <div v-else-if="list && list.malformed_lines" class="panel__body">
        <div class="notice notice--amber">有 {{ list.malformed_lines }} 行记录无法解析，已跳过。</div>
      </div>
      <div v-if="list && list.total && !list.knowledge_available" class="panel__body small muted">
        未连接 HerbLens，列表中不含“当时的证据与当前知识库内容不一致”信号。
      </div>
      <div v-if="list && !visible.length" class="empty">
        暂无检索记录。<br />
        <span class="small">记录目录：<code>{{ list.trace_dir }}</code><br />在 HerbLens 正式会话中使用知识工具后会自动生成。</span>
      </div>
      <div class="list">
        <button
          v-for="t in visible"
          :key="t.trace_id"
          type="button"
          class="list__item"
          :class="{ 'list__item--active': t.trace_id === selectedId }"
          @click="select(t.trace_id)"
        >
          <div class="row">
            <span class="list__title">{{ formatTime(t.started_at) }}</span>
            <span class="chip" :class="t.data_class === 'real' ? 'chip--amber' : ''">{{ dataClassLabel(t.data_class) }}</span>
            <span v-if="t.has_outcome" class="chip chip--herb">收束结果</span>
            <span v-for="(s, i) in t.finding_statuses" :key="i" class="chip" :class="findingStatusClass(s)">
              {{ findingStatusLabel(s) }}
            </span>
          </div>
          <div class="small muted">
            {{ t.phases.map(phaseLabel).join("、") }} · {{ t.call_count }} 次调用 · {{ t.hit_count }} 条命中
            <template v-if="t.consultation_seq"> · 第 {{ t.consultation_seq }} 次问诊</template>
          </div>
          <div v-if="t.signals.length" class="row" style="margin-top: 4px; gap: 4px">
            <span v-for="code in t.signals" :key="code" class="chip chip--amber">{{ signalLabel(code) }}</span>
          </div>
        </button>
      </div>
    </section>

    <section class="stack">
      <div v-if="!selectedId" class="panel empty">从左侧选择一条检索记录查看详情。</div>
      <div v-else-if="loadingDetail && !detail" class="panel empty">加载中…</div>
      <div v-else-if="detailError" class="panel panel__body"><div class="notice notice--danger">{{ detailError }}</div></div>

      <template v-if="detail && bundle">
        <div class="panel">
          <div class="panel__head">
            <h3>单轮检索记录</h3>
            <code class="muted">{{ bundle.trace_id }}</code>
            <span class="chip" :class="bundle.data_class === 'real' ? 'chip--amber' : ''">{{ dataClassLabel(bundle.data_class) }}</span>
          </div>
          <div class="panel__body stack">
            <div class="row">
              <span v-if="outcome" class="chip chip--herb">{{ decisionLabel(outcome.decision) }} · {{ outcome.convergence_mode }}</span>
              <span v-if="outcome" class="chip" :class="outcome.grounded_references.length ? '' : 'chip--danger'">
                引用 {{ outcome.grounded_references.length }} 通过 · {{ outcome.dropped_references.length }} 剔除
              </span>
              <span class="chip" :class="detail.signals.length ? 'chip--amber' : ''">可疑信号 {{ detail.signals.length }}</span>
              <span class="chip">{{ bundle.calls.length }} 次调用 · 累计 {{ formatMs(totalLatency) }}</span>
            </div>
            <dl class="kv">
              <dt>开始时间</dt>
              <dd>{{ formatTime(bundle.started_at) }}</dd>
              <dt>阶段</dt>
              <dd>{{ bundle.phases.map(phaseLabel).join("、") }}</dd>
              <dt>会话</dt>
              <dd>
                <code>{{ shortHash(bundle.session_ref, 10) }}</code>
                <template v-if="bundle.consultation_seq"> · 第 {{ bundle.consultation_seq }} 次问诊</template>
              </dd>
            </dl>
            <div v-if="bundle.data_class === 'real'" class="notice notice--amber">
              真实记录：查询原文、词项与证候方向名称未记录；摘录、出处与指纹仍可能包含健康相关信息，请勿外传。
            </div>
            <div v-if="!detail.knowledge_available" class="notice">
              未能连接 HerbLens（{{ detail.meta_error }}），无法比对当前知识库内容。
            </div>
          </div>
        </div>

        <div class="panel">
          <div class="panel__head">
            <h3>可疑信号</h3>
            <span class="muted small">规则计算，只提示需要人工查看的位置，不等于 Badcase</span>
          </div>
          <div class="panel__body">
            <div v-if="!detail.signals.length" class="muted small">未发现可疑信号。</div>
            <table v-else class="tbl">
              <tbody>
                <tr v-for="s in detail.signals" :key="s.code">
                  <td style="width: 90px"><span class="chip">{{ layerLabel(s.layer) }}</span></td>
                  <td>
                    <div>{{ s.label }}</div>
                    <div v-if="s.detail" class="small muted">{{ s.detail }}</div>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <TraceFindings :trace-id="bundle.trace_id" :data-class="bundle.data_class" />

        <div v-if="outcome" class="panel">
          <div class="panel__head">
            <h3>收束结果与引用校验</h3>
            <span class="muted small">{{ formatTime(outcome.ts) }} · {{ formatMs(outcome.latency_ms) }}</span>
          </div>
          <div class="panel__body stack">
            <dl class="kv">
              <dt>判断</dt>
              <dd>
                {{ decisionLabel(outcome.decision) }} · {{ outcome.convergence_mode }}
                <span v-if="outcome.model_decision && outcome.model_decision !== outcome.decision" class="chip chip--amber">
                  模型原判断为{{ decisionLabel(outcome.model_decision) }}，引用校验后调整
                </span>
              </dd>
              <dt>可引用出处</dt>
              <dd>收束前 {{ outcome.citations_before.length }} 条 · 收束后 {{ outcome.citations_after.length }} 条</dd>
              <dt>局限说明</dt>
              <dd>{{ outcome.limitations_count }} 条</dd>
            </dl>
            <div>
              <div class="section-title">通过校验的引用（{{ outcome.grounded_references.length }}）</div>
              <div v-if="!outcome.grounded_references.length" class="chip chip--danger">没有通过校验的专业出处</div>
              <details v-else>
                <summary>完整出处标签（与各次调用新增的出处一致）</summary>
                <ul class="small" style="margin: 6px 0 0; padding-left: 18px">
                  <li v-for="r in outcome.grounded_references" :key="r">{{ r }}</li>
                </ul>
              </details>
              <div class="small muted">通过校验只说明出处被检索到过，不说明它支持结论。</div>
            </div>
            <div v-if="outcome.dropped_references.length">
              <div class="section-title">被剔除的引用（{{ outcome.dropped_references.length }}）</div>
              <ul class="small" style="margin: 0; padding-left: 18px; color: var(--danger-text)">
                <li v-for="(r, i) in outcome.dropped_references" :key="i">{{ describeDropped(r) }}</li>
              </ul>
              <div v-if="bundle.data_class === 'real'" class="small muted">
                被剔除的引用是模型自由文本，可能复述证候或患者信息，真实记录只保留长度与提及的已知文献编号。
              </div>
            </div>
            <details v-if="outcome.candidate_directions.length">
              <summary>
                候选方向 {{ outcome.candidate_directions.length }} 个<template v-if="bundle.data_class === 'real'">（真实记录不保存名称）</template>
              </summary>
              <table class="tbl" style="margin-top: 6px">
                <tbody>
                  <tr v-for="(d, i) in outcome.candidate_directions" :key="i">
                    <td>{{ d.name ?? "—" }}</td>
                    <td>{{ d.tendency_level }}</td>
                  </tr>
                </tbody>
              </table>
            </details>
          </div>
        </div>

        <div class="panel">
          <div class="panel__head">
            <h3>工具调用</h3>
            <span class="muted small">按时间顺序；摘录为当时实际交给模型的内容</span>
          </div>
          <div class="panel__body stack">
            <div v-if="!bundle.calls.length" class="muted small">本轮没有知识工具调用。</div>
            <template v-else>
              <StackBar :segments="callSegments" />
              <div class="small muted">段宽为各次调用的耗时占比；绿=检索，黄=读取条目正文，灰=读取文献信息。悬停查看命中数与交付字数。</div>
            </template>
            <TraceCallCard v-for="(call, i) in bundle.calls" :key="call.event_id" :call="call" :index="i" />
          </div>
        </div>

        <div v-if="detail.evidence.length" class="panel">
          <div class="panel__head">
            <h3>证据还原</h3>
            <span class="muted small">对比记录中的指纹与当前知识库，避免用修改后的内容冒充当时证据</span>
          </div>
          <div class="panel__body">
            <details :open="evidenceIssueCount > 0">
              <summary>
                逐项比对 {{ detail.evidence.length }} 项<template v-if="evidenceIssueCount">，{{ evidenceIssueCount }} 项需复核</template>
              </summary>
            <table class="tbl" style="margin-top: 8px">
              <thead>
                <tr>
                  <th>阶段</th>
                  <th>条目</th>
                  <th>形式</th>
                  <th>当时内容</th>
                  <th>当前知识库</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(e, i) in detail.evidence" :key="i">
                  <td>{{ phaseLabel(e.phase) }}</td>
                  <td><code>{{ e.knowledge_id }}</code></td>
                  <td>{{ e.kind === "excerpt" ? "摘录" : "整条正文" }}</td>
                  <td>
                    <span class="chip" :class="e.restore === 'unrecoverable' ? 'chip--danger' : e.restore === 'unknown' ? '' : 'chip--herb'">
                      {{ restoreLabel(e.restore) }}
                    </span>
                  </td>
                  <td>
                    <span class="chip" :class="e.current === 'same' ? '' : e.current === 'unknown' ? '' : 'chip--amber'">
                      {{ currentLabel(e.current) }}
                    </span>
                  </td>
                </tr>
              </tbody>
            </table>
            </details>
          </div>
        </div>

        <div v-if="bundle.related_traces.length" class="panel">
          <div class="panel__head">
            <h3>同一次问诊的其他轮次</h3>
            <span class="muted small">帮助判断阶段 3 之前模型已经看过哪些内容</span>
          </div>
          <div class="list">
            <button
              v-for="t in bundle.related_traces"
              :key="t.trace_id"
              type="button"
              class="list__item"
              @click="select(t.trace_id)"
            >
              <span class="list__title">{{ formatTime(t.started_at) }}</span>
              <span class="small muted"> · {{ t.phases.map(phaseLabel).join("、") }} · {{ t.call_count }} 次调用</span>
            </button>
          </div>
        </div>
      </template>
    </section>
  </main>
</template>
