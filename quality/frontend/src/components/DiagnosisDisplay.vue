<script setup lang="ts">
import type { Diagnosis } from "../types";
import MdText from "./MdText.vue";

defineProps<{
  diagnosis: Diagnosis;
  taxonomy: Record<string, Record<string, string>>;
  layerLabels: Record<string, string>;
}>();
</script>

<template>
  <div class="stack">
    <div class="row">
      <span class="chip">{{ layerLabels[diagnosis.layer] ?? diagnosis.layer }}</span>
      <span class="chip chip--amber">{{ taxonomy[diagnosis.layer]?.[diagnosis.problem_type] ?? diagnosis.problem_type }}</span>
      <strong><MdText :text="diagnosis.summary" inline /></strong>
    </div>
    <div v-if="diagnosis.evidence.length">
      <div class="section-title">证据</div>
      <ul class="small" style="margin: 0; padding-left: 18px">
        <li v-for="(e, i) in diagnosis.evidence" :key="i"><code v-if="e.ref">{{ e.ref }}</code> <MdText :text="e.observation" inline /></li>
      </ul>
    </div>
    <div v-if="diagnosis.root_cause_hypotheses.length">
      <div class="section-title">根因假设（待验证）</div>
      <table class="tbl">
        <thead><tr><th>假设</th><th>验证方法</th></tr></thead>
        <tbody>
          <tr v-for="(h, i) in diagnosis.root_cause_hypotheses" :key="i">
            <td><MdText :text="h.hypothesis" inline /></td>
            <td><MdText :text="h.verification" inline /></td>
          </tr>
        </tbody>
      </table>
    </div>
    <div v-if="diagnosis.suggestions.length">
      <div class="section-title">优化建议</div>
      <table class="tbl">
        <thead><tr><th>建议</th><th>预期效果</th></tr></thead>
        <tbody>
          <tr v-for="(s, i) in diagnosis.suggestions" :key="i">
            <td><MdText :text="s.action" inline /></td>
            <td><MdText v-if="s.expected_effect" :text="s.expected_effect" inline /><template v-else>—</template></td>
          </tr>
        </tbody>
      </table>
    </div>
    <dl class="kv">
      <template v-if="diagnosis.uncertainty">
        <dt>不确定性</dt>
        <dd><MdText :text="diagnosis.uncertainty" /></dd>
      </template>
      <template v-if="diagnosis.notes">
        <dt>补充</dt>
        <dd><MdText :text="diagnosis.notes" /></dd>
      </template>
    </dl>
  </div>
</template>
