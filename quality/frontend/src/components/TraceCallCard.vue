<script setup lang="ts">
import { computed } from "vue";
import type { TraceCall } from "../types";
import { candidateOutcomeLabel, formatMs, formatTime, phaseLabel, shortHash, toolLabel } from "../labels";
import MdText from "./MdText.vue";

const props = defineProps<{ call: TraceCall; index: number }>();

const isSearch = computed(() => props.call.tool === "search_shared_knowledge");
const isKnowledge = computed(() => props.call.tool === "get_knowledge");
const isDocument = computed(() => props.call.tool === "get_source_document");

function outcomeClass(outcome: string): string {
  if (outcome === "hit") return "chip--herb";
  if (outcome === "cut_by_limit") return "chip--amber";
  if (outcome === "missing_file") return "chip--danger";
  return "";
}

const sortedCandidates = computed(() =>
  [...(props.call.candidates ?? [])].sort((a, b) => (a.rank ?? 99) - (b.rank ?? 99) || (b.score ?? -1) - (a.score ?? -1)),
);
</script>

<template>
  <div class="call">
    <div class="call__head">
      <span class="muted small">#{{ index + 1 }}</span>
      <span class="chip">{{ phaseLabel(call.phase) }}</span>
      <strong>{{ toolLabel(call.tool) }}</strong>
      <span class="muted small">{{ formatTime(call.ts) }} · {{ formatMs(call.latency_ms) }}</span>
      <span class="spacer" />
      <span class="muted small" title="工具实际返回给模型的文本长度">交给模型 {{ call.delivered.chars }} 字</span>
    </div>

    <template v-if="isSearch">
      <dl class="kv">
        <dt>查询</dt>
        <dd>
          <template v-if="call.request.query">{{ call.request.query }}</template>
          <span v-else class="muted">
            未记录原文（{{ call.request.query_chars }} 字，哈希 <code>{{ shortHash(call.request.query_hash, 8) }}</code>）
          </span>
        </dd>
        <dt>主题 / 数量</dt>
        <dd>
          {{ call.request.topics?.length ? call.request.topics.join("、") : "未指定" }} · 上限 {{ call.request.limit }}
          <span v-if="call.processing?.filtered_topics?.length" class="muted">
            （实际按主题过滤：{{ call.processing.filtered_topics.join("、") }}）
          </span>
        </dd>
        <template v-if="call.processing?.domain_terms">
          <dt>词项</dt>
          <dd>
            专业词：{{ call.processing.domain_terms.join("、") || "无" }}；通用词：{{ call.processing.generic_terms?.join("、") || "无" }}
          </dd>
        </template>
        <template v-if="call.processing?.excluded_by_filters?.length">
          <dt>被过滤排除</dt>
          <dd><span class="chip chip--amber">{{ call.processing.excluded_by_filters.join("、") }}</span></dd>
        </template>
        <template v-if="call.empty_reason">
          <dt>空结果原因</dt>
          <dd>{{ call.empty_reason }}</dd>
        </template>
      </dl>

      <div v-if="sortedCandidates.length" class="section-title">候选去向（{{ sortedCandidates.length }}）</div>
      <table v-if="sortedCandidates.length" class="tbl">
        <thead>
          <tr>
            <th>排名</th>
            <th>条目</th>
            <th>分数</th>
            <th>去向</th>
            <th v-if="call.processing?.domain_terms">匹配词项</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="c in sortedCandidates" :key="c.knowledge_id" :class="{ 'is-dim': c.outcome.startsWith('gated') }">
            <td>{{ c.rank ?? "—" }}</td>
            <td><code>{{ c.knowledge_id }}</code></td>
            <td>{{ c.score ?? "—" }}</td>
            <td><span class="chip" :class="outcomeClass(c.outcome)">{{ candidateOutcomeLabel(c.outcome) }}</span></td>
            <td v-if="call.processing?.domain_terms">{{ c.matched_terms?.join("、") || "—" }}</td>
          </tr>
        </tbody>
      </table>

      <div class="section-title">返回给模型的命中（{{ call.hits?.length ?? 0 }}）</div>
      <div v-if="!call.hits?.length" class="muted small">无命中</div>
      <div v-for="hit in call.hits" :key="hit.knowledge_id" class="stack" style="gap: 4px; margin-bottom: 8px">
        <div class="row">
          <span class="chip chip--herb">#{{ hit.rank }}</span>
          <strong>{{ hit.title }}</strong>
          <code class="muted">{{ hit.knowledge_id }}</code>
          <span class="muted small">分数 {{ hit.score ?? "—" }} · 版本 {{ hit.version ?? "—" }}</span>
        </div>
        <div v-if="hit.source_labels.length" class="small muted">出处：{{ hit.source_labels.join("；") }}</div>
        <details>
          <summary>交给模型的摘录（{{ hit.excerpt.length }} 字，正文共 {{ hit.content_chars ?? "?" }} 字）</summary>
          <div class="excerpt"><MdText :text="hit.excerpt" /></div>
        </details>
      </div>
    </template>

    <template v-else-if="isKnowledge">
      <dl class="kv">
        <dt>条目</dt>
        <dd><code>{{ call.request.knowledge_id }}</code></dd>
        <dt>结果</dt>
        <dd>
          <template v-if="call.result?.found">
            {{ call.result.title }} · 版本 {{ call.result.version }} · 正文 {{ call.result.content_chars }} 字
            <span class="muted">（整条正文只记录指纹）</span>
          </template>
          <span v-else class="chip chip--danger">未找到或不可用</span>
        </dd>
        <template v-if="call.result?.source_labels?.length">
          <dt>出处</dt>
          <dd>{{ call.result.source_labels.join("；") }}</dd>
        </template>
      </dl>
    </template>

    <template v-else-if="isDocument">
      <dl class="kv">
        <dt>文献</dt>
        <dd><code>{{ call.request.document_id }}</code>{{ call.request.load_local_text ? " · 请求本地全文" : "" }}</dd>
        <dt>结果</dt>
        <dd>
          <template v-if="call.result?.found">
            {{ call.result.label }} ·
            {{ call.result.local_text_returned ? "返回了本地全文" : "未返回本地全文" }}
            <span v-if="call.result.blocked_for_remote" class="chip chip--amber">远端模型禁止读取全文</span>
            <div class="muted small">只取得文献元数据，不含条目正文。</div>
          </template>
          <span v-else class="chip chip--danger">未找到</span>
        </dd>
      </dl>
    </template>

    <div v-if="call.citations_added.length" class="small muted" style="margin-top: 6px">
      新增可引用出处：{{ call.citations_added.join("；") }}
    </div>
  </div>
</template>
