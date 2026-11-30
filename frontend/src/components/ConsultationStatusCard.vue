<script setup lang="ts">
import type { ConsultationStatusCardModel } from "../utils/consultationState";

defineProps<{
  status: ConsultationStatusCardModel;
  disabled?: boolean;
}>();

const emit = defineEmits<{
  (e: "generate-report"): void;
  (e: "pause-inquiry"): void;
  (e: "open-report"): void;
}>();
</script>

<template>
  <section
    v-if="status.kind !== 'hidden'"
    class="status-card"
    :class="`status-card--${status.kind}`"
    aria-live="polite"
  >
    <div class="status-card__main">
      <div class="status-card__header">
        <span class="status-card__dot" aria-hidden="true"></span>
        <strong class="status-card__badge">{{ status.badge }}</strong>
        <span class="status-card__stage">{{ status.stageLabel }}</span>
      </div>
      <p class="status-card__desc">{{ status.description }}</p>
    </div>

    <div class="status-card__actions">
      <button
        v-if="status.canGenerateReport"
        type="button"
        class="btn btn--primary btn--sm"
        :disabled="disabled"
        @click="emit('generate-report')"
      >
        生成问诊报告
      </button>
      <button
        v-if="status.canPauseInquiry"
        type="button"
        class="btn btn--ghost btn--sm"
        :disabled="disabled"
        @click="emit('pause-inquiry')"
      >
        暂停问诊
      </button>
      <button
        v-if="status.canOpenReport"
        type="button"
        class="btn btn--outline btn--sm"
        @click="emit('open-report')"
      >
        查看问诊报告
      </button>
    </div>
  </section>
</template>
