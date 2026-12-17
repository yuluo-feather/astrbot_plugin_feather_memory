<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import AppIcon from "../components/AppIcon.vue";
import { api } from "../api/feather";
import { notify } from "../store";

const payload = ref<Record<string, any> | null>(null);
const loading = ref(true);
const error = ref("");
const copied = ref(false);

const pretty = computed(() =>
  payload.value ? JSON.stringify(payload.value, null, 2) : "",
);
const counts = computed(() => ({
  memories: (payload.value?.memories as unknown[] | undefined)?.length ?? 0,
  topics: (payload.value?.recent_topics as unknown[] | undefined)?.length ?? 0,
  tags: (payload.value?.tags as unknown[] | undefined)?.length ?? 0,
}));

async function load(): Promise<void> {
  loading.value = true;
  error.value = "";
  try {
    payload.value = await api.exportData();
  } catch (err) {
    error.value = String(err);
  } finally {
    loading.value = false;
  }
}

function download(): void {
  if (!payload.value) return;
  const blob = new Blob([pretty.value], { type: "application/json;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `feather-memory-export-${new Date().toISOString().slice(0, 10)}.json`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  notify("已开始下载导出文件");
}

function copyFallback(text: string): boolean {
  const area = document.createElement("textarea");
  area.value = text;
  area.setAttribute("readonly", "");
  area.style.position = "fixed";
  area.style.top = "-9999px";
  area.style.opacity = "0";
  document.body.appendChild(area);
  area.select();
  area.setSelectionRange(0, text.length);
  let ok = false;
  try {
    ok = document.execCommand("copy");
  } catch {
    ok = false;
  }
  area.remove();
  return ok;
}

async function copyJson(): Promise<void> {
  if (!payload.value) return;
  let ok = false;
  try {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      await navigator.clipboard.writeText(pretty.value);
      ok = true;
    }
  } catch {
    ok = false;
  }
  if (!ok) ok = copyFallback(pretty.value);
  if (!ok) {
    notify("当前环境不允许写剪贴板，请改用下载", "error");
    return;
  }
  copied.value = true;
  notify("已复制到剪贴板");
  setTimeout(() => { copied.value = false; }, 1800);
}

onMounted(load);
</script>

<template>
  <div>
    <div class="page-heading">
      <div>
        <h1>导出 <em>带走</em></h1>
        <p>导出当前绑定用户的记忆、近期主题、未过期今日标签与开关状态；不含账号标识或原始问题。</p>
      </div>
      <v-btn variant="tonal" class="refresh-button" @click="load">
        <AppIcon name="refresh" :size="15" />
        <span class="ml-1">重新生成</span>
      </v-btn>
    </div>

    <v-progress-linear v-if="loading" indeterminate color="primary" class="mb-4" />
    <v-alert v-if="error" type="error" variant="tonal" rounded="xl" class="mb-4" :text="error" />

    <template v-if="!loading && payload">
      <v-row class="mb-1">
        <v-col cols="12" sm="4">
          <v-card class="fm-stat-card stat-rose">
            <v-card-text>
              <span class="stat-icon"><AppIcon name="book" :size="17" /></span>
              <div class="stat-label">包含的记忆</div>
              <div class="stat-value">{{ counts.memories }}</div>
            </v-card-text>
          </v-card>
        </v-col>
        <v-col cols="12" sm="4">
          <v-card class="fm-stat-card stat-plum">
            <v-card-text>
              <span class="stat-icon"><AppIcon name="clock" :size="17" /></span>
              <div class="stat-label">近期主题</div>
              <div class="stat-value">{{ counts.topics }}</div>
            </v-card-text>
          </v-card>
        </v-col>
        <v-col cols="12" sm="4">
          <v-card class="fm-stat-card stat-gold">
            <v-card-text>
              <span class="stat-icon"><AppIcon name="tag" :size="17" /></span>
              <div class="stat-label">今日标签</div>
              <div class="stat-value">{{ counts.tags }}</div>
            </v-card-text>
          </v-card>
        </v-col>
      </v-row>

      <v-card class="fm-panel">
        <v-card-title>
          <span class="section-mark plum"><AppIcon name="download" :size="16" /></span>
          <span class="section-title">JSON 预览</span>
          <v-spacer />
          <v-chip size="x-small" variant="tonal">
            数据版本 {{ payload.data_version ?? "—" }}
          </v-chip>
          <v-btn size="small" variant="tonal" @click="copyJson">
            <AppIcon :name="copied ? 'check' : 'copy'" :size="14" />
            <span class="ml-1">{{ copied ? "已复制" : "复制 JSON" }}</span>
          </v-btn>
          <v-btn size="small" color="primary" class="ml-2" @click="download">
            <AppIcon name="download" :size="14" />
            <span class="ml-1">下载 JSON</span>
          </v-btn>
        </v-card-title>
        <v-card-text>
          <pre class="fm-code">{{ pretty }}</pre>
          <div class="export-note">
            <AppIcon name="shield" :size="14" />
            <span>文件只包含你自己的数据，不写账号标识、平台 ID 或原始占卜问题。</span>
          </div>
        </v-card-text>
      </v-card>
    </template>
  </div>
</template>

<style scoped>
.export-note {
  display: flex; align-items: center; gap: 7px;
  margin-top: 12px;
  color: var(--fm-muted); font-size: 11.5px;
}
.export-note :deep(svg) { color: var(--fm-sage); flex: 0 0 auto; }
</style>
