<script setup lang="ts">
import { computed, ref, watch } from "vue";
import type { ReportArtifact } from "../types/runtime";
import { renderSafeMarkdown } from "../utils/markdown";

const props = defineProps<{
  open: boolean;
  reports: ReportArtifact[];
  selectedSeq: number | null;
}>();

const emit = defineEmits<{
  (e: "close"): void;
  (e: "select-seq", seq: number): void;
}>();

const viewTab = ref<"structured" | "markdown">("structured");
const copied = ref(false);

const activeReport = computed<ReportArtifact | null>(() => {
  if (!props.reports.length) return null;
  if (props.selectedSeq !== null) {
    const found = props.reports.find((r) => r.consultation_seq === props.selectedSeq);
    if (found) return found;
  }
  return props.reports[props.reports.length - 1] ?? null;
});

const renderedMarkdown = computed(() =>
  activeReport.value ? renderSafeMarkdown(activeReport.value.report_markdown) : "",
);

watch(
  () => props.open,
  () => {
    copied.value = false;
  },
);

async function copyMarkdown(): Promise<void> {
  if (!activeReport.value) return;
  await navigator.clipboard.writeText(activeReport.value.report_markdown);
  copied.value = true;
  window.setTimeout(() => {
    copied.value = false;
  }, 2000);
}

function triggerDownload(content: string, filename: string, mimeType: string): void {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

function downloadMarkdown(): void {
  if (!activeReport.value) return;
  const seq = activeReport.value.consultation_seq || 1;
  triggerDownload(
    activeReport.value.report_markdown,
    `herblens-consultation-report-C${seq}.md`,
    "text/markdown;charset=utf-8",
  );
}

function downloadJson(): void {
  if (!activeReport.value) return;
  const seq = activeReport.value.consultation_seq || 1;
  triggerDownload(
    JSON.stringify(activeReport.value.report, null, 2),
    `herblens-consultation-report-C${seq}.json`,
    "application/json;charset=utf-8",
  );
}
</script>

<template>
  <div v-if="open && activeReport" class="drawer-backdrop" @click.self="emit('close')">
    <aside class="report-drawer" aria-label="中医问诊参考报告">
      <header class="report-drawer__header">
        <div>
          <div class="report-drawer__eyebrow">
            结构化中医问诊参考报告
            <span v-if="activeReport.report.is_simulated" class="pill pill--muted">模拟体验</span>
            <span class="pill">{{ activeReport.report.convergence_mode }}</span>
          </div>
          <h2 class="report-drawer__title">
            第 {{ activeReport.consultation_seq }} 次问诊报告
          </h2>
        </div>
        <button type="button" class="icon-btn" aria-label="关闭报告面板" @click="emit('close')">
          ✕
        </button>
      </header>

      <div class="report-drawer__toolbar">
        <div v-if="reports.length > 1" class="seq-tabs">
          <button
            v-for="item in reports"
            :key="item.consultation_seq"
            type="button"
            class="seq-tab"
            :class="{ 'seq-tab--active': item.consultation_seq === activeReport.consultation_seq }"
            @click="emit('select-seq', item.consultation_seq)"
          >
            第 {{ item.consultation_seq }} 次
          </button>
        </div>

        <div class="view-tabs">
          <button
            type="button"
            class="seq-tab"
            :class="{ 'seq-tab--active': viewTab === 'structured' }"
            @click="viewTab = 'structured'"
          >
            分栏阅读
          </button>
          <button
            type="button"
            class="seq-tab"
            :class="{ 'seq-tab--active': viewTab === 'markdown' }"
            @click="viewTab = 'markdown'"
          >
            Markdown 视图
          </button>
        </div>

        <div class="export-actions">
          <button type="button" class="btn btn--outline btn--sm" @click="copyMarkdown">
            {{ copied ? "已复制 Markdown" : "复制报告" }}
          </button>
          <button type="button" class="btn btn--primary btn--sm" @click="downloadMarkdown">
            下载 .md
          </button>
          <button type="button" class="btn btn--ghost btn--sm" @click="downloadJson">
            下载 .json
          </button>
        </div>
      </div>

      <div v-if="viewTab === 'structured'" class="report-drawer__body">
        <section class="report-section">
          <h3>一、主诉</h3>
          <p>{{ activeReport.report.chief_complaint }}</p>
        </section>

        <section class="report-section">
          <h3>二、现病史</h3>
          <p>{{ activeReport.report.present_illness }}</p>
        </section>

        <section class="report-section">
          <h3>三、问诊要录</h3>
          <table v-if="activeReport.report.inquiry_highlights.length" class="report-table">
            <thead>
              <tr>
                <th>问诊维度</th>
                <th>采集结果</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(row, idx) in activeReport.report.inquiry_highlights" :key="idx">
                <td>{{ row.dimension }}</td>
                <td>{{ row.result }}</td>
              </tr>
            </tbody>
          </table>
          <p v-else class="muted-text">本次未额外记录分维度要录。</p>
        </section>

        <section class="report-section">
          <h3>四、相关病史</h3>
          <p>{{ activeReport.report.relevant_history }}</p>
        </section>

        <section class="report-section">
          <h3>五、四诊采集情况</h3>
          <table class="report-table">
            <tbody>
              <tr>
                <th>望诊</th>
                <td>{{ activeReport.report.four_diagnostics.inspection }}</td>
              </tr>
              <tr>
                <th>闻诊</th>
                <td>{{ activeReport.report.four_diagnostics.auscultation_olfaction }}</td>
              </tr>
              <tr>
                <th>问诊</th>
                <td>{{ activeReport.report.four_diagnostics.inquiry }}</td>
              </tr>
              <tr>
                <th>切诊</th>
                <td>{{ activeReport.report.four_diagnostics.palpation }}</td>
              </tr>
            </tbody>
          </table>
        </section>

        <section class="report-section">
          <h3>六、问诊小结与核心结论</h3>
          <div class="conclusion-highlight">
            <div class="conclusion-highlight__meta">
              <strong>核心倾向结论</strong>
              <span class="pill">{{ activeReport.report.convergence_mode }}</span>
            </div>
            <p>{{ activeReport.report.syndrome_analysis.tendency_conclusion }}</p>
          </div>

          <p class="report-subblock">
            <strong>综合脉络：</strong>{{ activeReport.report.syndrome_analysis.comprehensive_analysis }}
          </p>

          <div
            v-for="(cand, cIdx) in activeReport.report.syndrome_analysis.candidate_directions"
            :key="cIdx"
            class="candidate-card"
          >
            <div class="candidate-card__head">
              <strong>{{ cand.name }}</strong>
              <span class="pill">{{ cand.tendency_level }}</span>
            </div>
            <p v-if="cand.supporting_evidence.length">
              <span class="muted-label">支持线索：</span>{{ cand.supporting_evidence.join("；") }}
            </p>
            <p v-if="cand.counter_evidence.length">
              <span class="muted-label">反向/待核：</span>{{ cand.counter_evidence.join("；") }}
            </p>
          </div>

          <p v-if="activeReport.report.key_facts.length" class="report-subblock">
            <strong>已核实要点：</strong>{{ activeReport.report.key_facts.join("；") }}
          </p>

          <p
            v-if="activeReport.report.syndrome_analysis.professional_references.length"
            class="report-subblock"
          >
            <strong>参考出处：</strong>
            {{ activeReport.report.syndrome_analysis.professional_references.join("；") }}
          </p>

          <p v-if="activeReport.report.syndrome_analysis.limitations.length" class="report-subblock muted-text" style="font-size: 13px">
            <strong>主要局限：</strong>
            {{ activeReport.report.syndrome_analysis.limitations.slice(0, 3).join("；") }}
          </p>
        </section>

        <footer class="report-safety-notice">
          {{ activeReport.report.safety_notice }}
        </footer>
      </div>

      <div v-else class="report-drawer__body">
        <div class="markdown-body" v-html="renderedMarkdown"></div>
      </div>
    </aside>
  </div>
</template>
