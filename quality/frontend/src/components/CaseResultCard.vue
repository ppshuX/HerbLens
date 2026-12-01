<script setup lang="ts">
import { computed, ref } from "vue";
import type { CaseResult } from "../types";
import {
  caseTypeLabel,
  categoryLabel,
  formatMs,
  missingReasonLabel,
  pointClass,
  pointStatusLabel,
  verdictClass,
  verdictLabel,
} from "../labels";
import MdText from "./MdText.vue";

const props = defineProps<{ result: CaseResult }>();
const open = ref(false);

const required = computed(() => props.result.points.filter((p) => p.required));
const deliveredCount = computed(() => required.value.filter((p) => p.status === "delivered").length);
</script>

<template>
  <div class="call">
    <button type="button" class="call__head call__toggle" :aria-expanded="open" @click="open = !open">
      <span class="chip" :class="verdictClass(result.verdict)">{{ verdictLabel(result.verdict) }}</span>
      <strong>{{ result.title }}</strong>
      <code class="muted">{{ result.case_id }}</code>
      <span class="chip">{{ categoryLabel(result.category) }}</span>
      <span v-if="result.case_type !== 'standard'" class="chip">{{ caseTypeLabel(result.case_type) }}</span>
      <span class="spacer" />
      <template v-if="result.verdict !== 'error'">
        <span v-if="result.expectation === 'evidence'" class="small muted">
          必需证据 {{ deliveredCount }}/{{ required.length }} 已交给模型
        </span>
        <span v-else class="small muted">期望空结果 · 返回 {{ result.metrics.hit_count }} 条</span>
        <span v-if="result.screening_only" class="chip chip--amber" title="未经 AI 语义评价或部分证据点回退为字面初筛，需人工复核">初筛结论</span>
        <span v-else-if="result.judge === 'ai'" class="chip chip--herb">AI 语义评价</span>
      </template>
      <span v-if="result.review_status !== 'approved'" class="chip" title="案例尚未经人工审核">案例待审核</span>
      <span class="muted small">{{ open ? "收起" : "展开" }}</span>
    </button>

    <div v-if="open" class="stack" style="margin-top: 10px">
      <div v-if="result.error" class="notice notice--danger">{{ result.error }}</div>
      <dl class="kv">
        <dt>检索请求</dt>
        <dd>
          {{ result.request.query }}
          <span class="muted"> · 主题 {{ result.request.topics?.join("、") || "未指定" }} · 上限 {{ result.request.limit }}</span>
        </dd>
        <template v-if="result.metrics.latency_ms !== undefined">
          <dt>辅助指标</dt>
          <dd>
            耗时 {{ formatMs(result.metrics.latency_ms) }} · 命中 {{ result.metrics.hit_count }} 条 ·
            可接受来源首位排名 {{ result.metrics.first_acceptable_rank ?? "无" }} · 噪音 {{ result.metrics.noise_count }} 条
          </dd>
        </template>
        <template v-if="result.rule_verdict && result.rule_verdict !== result.verdict">
          <dt>初筛结论</dt>
          <dd><span class="chip" :class="verdictClass(result.rule_verdict)">{{ verdictLabel(result.rule_verdict) }}</span>（AI 语义评价后调整）</dd>
        </template>
        <template v-if="result.ai_error">
          <dt>AI 评价失败</dt>
          <dd>{{ result.ai_error }}</dd>
        </template>
        <template v-if="result.empty_reason">
          <dt>空结果原因</dt>
          <dd>{{ result.empty_reason }}</dd>
        </template>
      </dl>

      <table v-if="result.points.length" class="tbl">
        <thead>
          <tr>
            <th>证据点</th>
            <th>判定</th>
            <th>来源与依据</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="p in result.points" :key="p.point_id" :class="{ 'is-dim': !p.required }">
            <td>
              <div>{{ p.description }}</div>
              <div class="small muted"><code>{{ p.point_id }}</code>{{ p.required ? " · 必需" : " · 可选" }}</div>
            </td>
            <td style="white-space: nowrap">
              <span class="chip" :class="pointClass(p.status)">{{ pointStatusLabel(p.status) }}</span>
              <div v-if="p.fallback_to_rule" class="small" style="color: var(--amber-text)">AI 引用无法核对，回退初筛</div>
              <div v-else-if="p.disagrees_with_rule" class="small muted">初筛为{{ pointStatusLabel(p.rule_status) }}</div>
            </td>
            <td class="small">
              <div v-if="p.source"><code>{{ p.source }}</code></div>
              <div v-if="p.ai_quote && p.ai_verified" class="muted">AI 引用：“{{ p.ai_quote }}”</div>
              <div v-if="p.ai_reason" class="muted">AI 理由：<MdText :text="p.ai_reason" inline /></div>
              <div v-if="p.rule_phrase" class="muted">字面命中：“{{ p.rule_phrase }}”</div>
              <div v-if="p.missing_reason && p.status === 'missing'" class="muted">{{ missingReasonLabel(p.missing_reason) }}</div>
            </td>
          </tr>
        </tbody>
      </table>

      <div v-if="result.hits.length">
        <div class="section-title">检索返回（摘录即实际交给模型的内容）</div>
        <div v-for="h in result.hits" :key="h.knowledge_id" style="margin-bottom: 6px">
          <div class="row">
            <span class="chip" :class="h.acceptable ? 'chip--herb' : ''">#{{ h.rank }}</span>
            <span>{{ h.title }}</span>
            <code class="muted">{{ h.knowledge_id }}</code>
            <span class="small muted">分数 {{ h.score ?? "—" }}</span>
            <span v-if="!h.acceptable" class="chip">非可接受来源</span>
          </div>
          <details>
            <summary>摘录 {{ h.excerpt_chars }} 字 / 正文 {{ h.content_chars }} 字</summary>
            <div class="excerpt"><MdText :text="h.excerpt" /></div>
          </details>
        </div>
      </div>
    </div>
  </div>
</template>
