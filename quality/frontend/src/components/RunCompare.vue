<script setup lang="ts">
import { computed, ref } from "vue";
import type { CompareResponse, RunSummary } from "../types";
import { categoryLabel, changeLabel, pointStatusLabel, shortHash, verdictClass, verdictLabel } from "../labels";
import StackBar, { type BarSegment } from "./StackBar.vue";

const props = defineProps<{ data: CompareResponse }>();
const showUnchanged = ref(false);

const visibleCases = computed(() =>
  props.data.cases.filter((c) => showUnchanged.value || c.change !== "unchanged" || c.hits_changed || c.excerpt_changed.length),
);

const changeSegments = computed<BarSegment[]>(() => [
  { label: "改善", value: props.data.counts.improved, tone: "herb" },
  { label: "退化", value: props.data.counts.regressed, tone: "danger" },
  { label: "不变", value: props.data.counts.unchanged, tone: "muted" },
  { label: "新增", value: props.data.counts.added, tone: "amber" },
  { label: "移除", value: props.data.counts.removed, tone: "amber" },
]);

function dist(s: RunSummary | null): string {
  if (!s) return "—";
  return `通过 ${s.pass} · 部分 ${s.partial} · 失败 ${s.fail} · 异常 ${s.error}`;
}

function changeClass(change: string): string {
  if (change === "improved") return "chip--herb";
  if (change === "regressed") return "chip--danger";
  if (change === "error") return "chip--amber";
  return "";
}

const ENV_LABEL: Record<string, string> = {
  git_commit: "Git 提交",
  product_dirty: "产品工作区有未提交修改",
  retrieval_fingerprint_current: "检索代码指纹",
  knowledge_fingerprint: "知识库指纹",
  retrieval_backend: "检索后端",
  embedding_model: "Embedding",
};

function envValue(v: unknown): string {
  if (v === null || v === undefined) return "无";
  if (typeof v === "string") return shortHash(v, 12);
  return String(v);
}
</script>

<template>
  <div class="stack">
    <div class="grid-2">
      <div class="stat">
        <div class="stat__label">对比基准：{{ data.base.label }}</div>
        <div>{{ dist(data.base.summary) }}</div>
      </div>
      <div class="stat">
        <div class="stat__label">本次：{{ data.target.label }}</div>
        <div>{{ dist(data.target.summary) }}</div>
      </div>
    </div>
    <div class="row">
      <span class="chip chip--herb">改善 {{ data.counts.improved }}</span>
      <span class="chip chip--danger">退化 {{ data.counts.regressed }}</span>
      <span class="chip">不变 {{ data.counts.unchanged }}</span>
      <span v-if="data.counts.added" class="chip">新增 {{ data.counts.added }}</span>
      <span v-if="data.counts.removed" class="chip">移除 {{ data.counts.removed }}</span>
      <span v-if="data.counts.error" class="chip chip--amber">含异常 {{ data.counts.error }}</span>
    </div>
    <StackBar :segments="changeSegments" :legend="false" />
    <div v-for="w in data.warnings" :key="w" class="notice notice--amber">{{ w }}</div>
    <table v-if="Object.keys(data.environment_diff).length" class="tbl">
      <thead>
        <tr><th>版本信息变化</th><th>对比基准</th><th>本次</th></tr>
      </thead>
      <tbody>
        <tr v-for="(d, key) in data.environment_diff" :key="key">
          <td>{{ ENV_LABEL[key] ?? key }}</td>
          <td><code>{{ envValue(d.before) }}</code></td>
          <td><code>{{ envValue(d.after) }}</code></td>
        </tr>
      </tbody>
    </table>
    <div v-else class="small muted">两次运行的提交、检索代码、知识库与检索后端一致。</div>

    <div class="row">
      <div class="section-title">案例变化</div>
      <span class="spacer" />
      <label class="small muted"><input v-model="showUnchanged" type="checkbox" /> 显示无变化案例</label>
    </div>
    <div v-if="!visibleCases.length" class="small muted">没有结论或命中发生变化的案例。</div>
    <table v-else class="tbl">
      <thead>
        <tr><th>案例</th><th>结论</th><th>变化</th><th>细节</th></tr>
      </thead>
      <tbody>
        <tr v-for="c in visibleCases" :key="c.case_id">
          <td>
            <div>{{ c.title }}</div>
            <div class="small muted"><code>{{ c.case_id }}</code> · {{ categoryLabel(c.category) }}</div>
          </td>
          <td style="white-space: nowrap">
            <span class="chip" :class="verdictClass(c.before)">{{ c.before ? verdictLabel(c.before) : "—" }}</span>
            →
            <span class="chip" :class="verdictClass(c.after)">{{ c.after ? verdictLabel(c.after) : "—" }}</span>
          </td>
          <td><span class="chip" :class="changeClass(c.change)">{{ changeLabel(c.change) }}</span></td>
          <td class="small">
            <div v-for="p in c.point_changes" :key="p.point_id">
              {{ p.description }}：{{ pointStatusLabel(p.before) }} → {{ pointStatusLabel(p.after) }}
            </div>
            <div v-if="c.hits_changed" class="muted">
              命中：{{ c.hits_before.join("、") || "空" }} → {{ c.hits_after.join("、") || "空" }}
            </div>
            <div v-if="c.excerpt_changed.length" class="muted">摘录变化：{{ c.excerpt_changed.join("、") }}</div>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
