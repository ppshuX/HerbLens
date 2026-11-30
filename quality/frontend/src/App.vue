<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, provide, ref } from "vue";
import { api, errorText } from "./api";
import type { StatusResponse } from "./types";
import { shortHash } from "./labels";
import TracesView from "./views/TracesView.vue";
import RunsView from "./views/RunsView.vue";
import FindingsView from "./views/FindingsView.vue";
import DatasetView from "./views/DatasetView.vue";

const pages = [
  { key: "traces", label: "检索记录", component: TracesView },
  { key: "findings", label: "问题审核", component: FindingsView },
  { key: "dataset", label: "评测集", component: DatasetView },
  { key: "runs", label: "评测实验", component: RunsView },
] as const;
type PageKey = (typeof pages)[number]["key"];

function pageFromHash(): PageKey {
  const key = window.location.hash.replace(/^#\/?/, "").split("/")[0];
  return (pages.find((p) => p.key === key)?.key ?? "traces") as PageKey;
}

const current = ref<PageKey>(pageFromHash());
const currentPage = computed(() => pages.find((p) => p.key === current.value) ?? pages[0]);

function go(key: PageKey) {
  window.location.hash = `#/${key}`;
}

function onHashChange() {
  current.value = pageFromHash();
}

const status = ref<StatusResponse | null>(null);
const statusError = ref("");

async function loadStatus() {
  try {
    status.value = await api.get<StatusResponse>("/status/");
    statusError.value = "";
  } catch (err) {
    statusError.value = errorText(err);
  }
}

provide("refreshStatus", loadStatus);
provide("status", status);

const herblens = computed(() => status.value?.herblens);

onMounted(() => {
  window.addEventListener("hashchange", onHashChange);
  void loadStatus();
});
onBeforeUnmount(() => window.removeEventListener("hashchange", onHashChange));
</script>

<template>
  <div class="qw">
    <header class="topbar">
      <div class="brand">
        <div class="brand__title">HerbLens Quality</div>
        <div class="brand__sub">检索质量工作台 · 仅本地开发</div>
      </div>
      <nav class="nav">
        <button
          v-for="p in pages"
          :key="p.key"
          type="button"
          class="nav__item"
          :class="{ 'nav__item--active': p.key === current }"
          @click="go(p.key)"
        >
          {{ p.label }}
        </button>
      </nav>
      <div class="statusline">
        <template v-if="statusError">
          <span class="chip chip--danger">{{ statusError }}</span>
        </template>
        <template v-else-if="herblens">
          <span class="chip" :class="herblens.reachable ? 'chip--herb' : 'chip--danger'">
            HerbLens {{ herblens.reachable ? "已连接" : "未连接" }}
          </span>
          <template v-if="herblens.reachable">
            <span class="chip">检索后端 {{ herblens.backend }}</span>
            <span class="chip">Embedding：{{ herblens.embedding_model ?? "无" }}</span>
            <span class="chip" title="当前合格条目的知识库指纹">
              知识库 {{ shortHash(herblens.knowledge?.fingerprint, 8) }} · {{ herblens.knowledge?.eligible_count }} 条
            </span>
            <span class="chip" :title="herblens.code?.git.commit ?? ''">
              提交 {{ shortHash(herblens.code?.git.commit, 7) }}{{ herblens.code?.git.product_dirty ? " · 有未提交修改" : "" }}
            </span>
          </template>
          <span v-if="status?.llm" class="chip" :class="status.llm.configured ? '' : 'chip--amber'">
            分析模型 {{ status.llm.configured ? `${status.llm.model} · 今日 ${status.llm.used_today}/${status.llm.daily_limit}` : "未配置" }}
          </span>
        </template>
        <button type="button" class="btn btn--small" @click="loadStatus">刷新</button>
      </div>
    </header>

    <div v-if="herblens && !herblens.reachable" class="banner">
      无法调用 HerbLens 内部接口：{{ herblens.message }} 检索记录仍可离线查看，但无法比对当前知识库，也不能运行评测。
    </div>
    <div v-else-if="herblens?.code && !herblens.code.server_matches_disk" class="banner">
      HerbLens 检索代码在服务启动后被修改，正在运行的仍是旧代码。请重启 HerbLens 后再运行评测。
    </div>

    <component :is="currentPage.component" />
  </div>
</template>
