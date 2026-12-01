<script setup lang="ts">
import { computed } from "vue";
import { renderInline, renderMarkdown } from "../markdown";

const props = defineProps<{ text: string; inline?: boolean }>();
const html = computed(() => (props.inline ? renderInline(props.text) : renderMarkdown(props.text)));
</script>

<template>
  <span v-if="inline" class="md md--inline" v-html="html" />
  <div v-else class="md" v-html="html" />
</template>
