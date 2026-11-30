<script setup lang="ts">
import { computed, watch } from "vue";
import type { Diagnosis } from "../types";

const model = defineModel<Diagnosis>({ required: true });
const props = defineProps<{ taxonomy: Record<string, Record<string, string>>; layerLabels: Record<string, string> }>();

const types = computed(() => props.taxonomy[model.value.layer] ?? {});

watch(
  () => model.value.layer,
  () => {
    if (!(model.value.problem_type in types.value)) model.value.problem_type = Object.keys(types.value)[0] ?? "";
  },
);
</script>

<template>
  <div class="stack">
    <div class="grid-2">
      <label class="field">
        问题层级
        <select v-model="model.layer">
          <option v-for="(label, key) in layerLabels" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
      <label class="field">
        问题类型
        <select v-model="model.problem_type">
          <option v-for="(label, key) in types" :key="key" :value="key">{{ label }}</option>
        </select>
      </label>
    </div>
    <label class="field">问题描述<input v-model="model.summary" type="text" maxlength="500" placeholder="一句话说明问题" /></label>

    <div>
      <div class="row">
        <span class="section-title">证据</span>
        <button type="button" class="btn btn--small" @click="model.evidence.push({ ref: '', observation: '' })">添加</button>
      </div>
      <div v-for="(e, i) in model.evidence" :key="i" class="row" style="margin-bottom: 4px">
        <input v-model="e.ref" type="text" placeholder="事件 ID / 信号 / 条目 ID" style="width: 180px" />
        <input v-model="e.observation" type="text" placeholder="观察到的事实" style="flex: 1" />
        <button type="button" class="btn btn--small btn--danger" @click="model.evidence.splice(i, 1)">删除</button>
      </div>
    </div>

    <div>
      <div class="row">
        <span class="section-title">根因假设（须可验证）</span>
        <button type="button" class="btn btn--small" @click="model.root_cause_hypotheses.push({ hypothesis: '', verification: '' })">添加</button>
      </div>
      <div v-for="(h, i) in model.root_cause_hypotheses" :key="i" class="row" style="margin-bottom: 4px">
        <input v-model="h.hypothesis" type="text" placeholder="假设" style="flex: 1" />
        <input v-model="h.verification" type="text" placeholder="验证方法" style="flex: 1" />
        <button type="button" class="btn btn--small btn--danger" @click="model.root_cause_hypotheses.splice(i, 1)">删除</button>
      </div>
    </div>

    <div>
      <div class="row">
        <span class="section-title">优化建议</span>
        <button type="button" class="btn btn--small" @click="model.suggestions.push({ action: '', expected_effect: '' })">添加</button>
      </div>
      <div v-for="(s, i) in model.suggestions" :key="i" class="row" style="margin-bottom: 4px">
        <input v-model="s.action" type="text" placeholder="建议" style="flex: 1" />
        <input v-model="s.expected_effect" type="text" placeholder="预期效果" style="flex: 1" />
        <button type="button" class="btn btn--small btn--danger" @click="model.suggestions.splice(i, 1)">删除</button>
      </div>
    </div>

    <label class="field">不确定性<textarea v-model="model.uncertainty" rows="2" /></label>
    <label class="field">补充说明<textarea v-model="model.notes" rows="2" /></label>
  </div>
</template>
