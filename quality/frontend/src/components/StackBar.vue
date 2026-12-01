<script setup lang="ts">
import { computed } from "vue";

export interface BarSegment {
  label: string;
  value: number;
  tone: "herb" | "amber" | "danger" | "muted";
  /** Legend text; defaults to the raw value. */
  display?: string;
  /** Tooltip with the full detail of the segment. */
  hint?: string;
}

// withDefaults matters: an absent boolean prop would otherwise be cast to false and hide the legend.
const props = withDefaults(defineProps<{ segments: BarSegment[]; total?: number; legend?: boolean }>(), { legend: true });

const sum = computed(() => props.total ?? props.segments.reduce((acc, s) => acc + Math.max(0, s.value), 0));
const visible = computed(() => props.segments.filter((s) => s.value > 0));

function width(value: number): string {
  return sum.value > 0 ? `${(Math.max(0, value) / sum.value) * 100}%` : "0%";
}
</script>

<template>
  <div class="bars">
    <div class="bars__track">
      <span
        v-for="(s, i) in visible"
        :key="i"
        class="bars__seg"
        :class="`tone-${s.tone}`"
        :style="{ width: width(s.value) }"
        :title="s.hint ?? `${s.label}：${s.display ?? s.value}`"
      />
    </div>
    <div v-if="legend" class="bars__legend">
      <span v-for="(s, i) in visible" :key="i" class="bars__key" :title="s.hint">
        <i class="bars__dot" :class="`tone-${s.tone}`" />{{ s.label }} {{ s.display ?? s.value }}
      </span>
    </div>
  </div>
</template>
