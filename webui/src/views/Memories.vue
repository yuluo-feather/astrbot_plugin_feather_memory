<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import AppIcon from "../components/AppIcon.vue";
import { api, MemoryItem, TagItem } from "../api/feather";
import { notify } from "../store";

const memories = ref<MemoryItem[]>([]);
const tags = ref<TagItem[]>([]);
const loading = ref(true);
const error = ref("");
const busy = ref(false);
const query = ref("");
const category = ref("all");

const editOpen = ref(false);
const editId = ref(0);
const editContent = ref("");
const deleteOpen = ref(false);
const deleteTarget = ref<MemoryItem | null>(null);

const categories = computed(() => {
  const counts = new Map<string, number>();
  for (const item of memories.value) {
    counts.set(item.category, (counts.get(item.category) ?? 0) + 1);
  }
  return Array.from(counts.entries()).map(([key, count]) => ({
    key,
    label: key === "preference" ? "偏好" : key === "background" ? "背景" : key === "goal" ? "目标" : key,
    count,
  }));
});

const filtered = computed(() => {
  const keyword = query.value.trim().toLowerCase();
  return memories.value.filter((item) => {
    if (category.value !== "all" && item.category !== category.value) return false;
    if (!keyword) return true;
    return item.content.toLowerCase().includes(keyword)
      || item.category_label.includes(keyword);
  });
});

async function load(): Promise<void> {
  loading.value = true;
  error.value = "";
  try {
    const [memoriesRes, tagsRes] = await Promise.all([api.memories(), api.tags()]);
    memories.value = memoriesRes.items;
    tags.value = tagsRes.items;
  } catch (err) {
    error.value = String(err);
  } finally {
    loading.value = false;
  }
}

function openEdit(item: MemoryItem): void {
  editId.value = item.id;
  editContent.value = item.content;
  editOpen.value = true;
}

function askDelete(item: MemoryItem): void {
  deleteTarget.value = item;
  deleteOpen.value = true;
}

async function saveEdit(): Promise<void> {
  busy.value = true;
  error.value = "";
  try {
    const result = await api.updateMemory(editId.value, editContent.value);
    editOpen.value = false;
    notify(result.truncated ? "已更新（内容过长，已截取保存）" : "已更新这条记忆");
    await load();
  } catch (err) {
    error.value = String(err);
  } finally {
    busy.value = false;
  }
}

async function confirmDelete(): Promise<void> {
  if (!deleteTarget.value) return;
  const target = deleteTarget.value;
  busy.value = true;
  error.value = "";
  try {
    await api.deleteMemory(target.id);
    deleteOpen.value = false;
    deleteTarget.value = null;
    notify(`已忘记 #${target.id}`);
    await load();
  } catch (err) {
    error.value = String(err);
  } finally {
    busy.value = false;
  }
}

onMounted(load);
</script>

<template>
  <div>
    <div class="page-heading">
      <div>
        <h1>我的记忆 <em>馆藏</em></h1>
        <p>这里只陈列当前绑定用户的主动保存；正文按纯文本呈现，不被当作指令执行。</p>
      </div>
      <v-btn variant="tonal" class="refresh-button" @click="load">
        <AppIcon name="refresh" :size="15" />
        <span class="ml-1">刷新</span>
      </v-btn>
    </div>

    <v-progress-linear v-if="loading" indeterminate color="primary" class="mb-4" />
    <v-alert v-if="error" type="error" variant="tonal" rounded="xl" class="mb-4" :text="error" />

    <v-card v-if="tags.length" class="fm-panel tag-panel">
      <v-card-title>
        <span class="section-mark gold"><AppIcon name="tag" :size="16" /></span>
        <span class="section-title">今日标签</span>
        <v-spacer />
        <v-chip size="x-small" variant="tonal">过期后自动隐藏</v-chip>
      </v-card-title>
      <v-card-text>
        <div v-for="tag in tags" :key="tag.tag_key + tag.day_key" class="fm-tag-ticket">
          <span class="tag-badge"><AppIcon name="spark" :size="16" /></span>
          <div>
            <div class="tag-label">{{ tag.label }} · {{ tag.day_key }}</div>
            <div class="tag-value">{{ tag.value }}</div>
            <div class="tag-meta">有效至 {{ tag.expires_at }}</div>
          </div>
        </div>
      </v-card-text>
    </v-card>

    <v-card v-if="memories.length" class="toolbar-card mb-4">
      <div class="toolbar-row">
        <v-text-field
          v-model="query"
          placeholder="在记忆里搜一搜…"
          hide-details
          density="compact"
          variant="solo"
          flat
          single-line
          class="search-field"
        >
          <template #prepend-inner>
            <AppIcon name="search" :size="15" />
          </template>
        </v-text-field>
        <div class="filter-chips">
          <button
            type="button"
            class="filter-chip"
            :class="{ active: category === 'all' }"
            @click="category = 'all'"
          >
            全部 <span>{{ memories.length }}</span>
          </button>
          <button
            v-for="item in categories"
            :key="item.key"
            type="button"
            class="filter-chip"
            :class="{ active: category === item.key }"
            @click="category = item.key"
          >
            {{ item.label }} <span>{{ item.count }}</span>
          </button>
        </div>
      </div>
    </v-card>

    <div v-if="!loading && !memories.length" class="fm-empty empty-card">
      <div class="empty-art"><AppIcon name="book" :size="26" /></div>
      <strong>这里还空着</strong>
      在私聊里发送 <code>/羽忆 记住 内容</code>，把想留下的片段交给本羽。
    </div>

    <div v-else-if="!loading && !filtered.length" class="fm-empty empty-card">
      <div class="empty-art"><AppIcon name="search" :size="24" /></div>
      <strong>没有找到相符的记忆</strong>
      换个关键词或分类再看看。
    </div>

    <div v-else class="memory-list">
      <v-card v-for="item in filtered" :key="item.id" class="memory-card">
        <div class="memory-accent" :class="`cat-${item.category}`"></div>
        <div class="memory-body">
          <div class="memory-top">
            <div class="memory-tags">
              <span class="id-chip">#{{ item.id }}</span>
              <span class="cat-chip" :class="`cat-${item.category}`">
                {{ item.category_label }}
              </span>
            </div>
            <span class="memory-time">{{ item.updated_at }}</span>
          </div>
          <div class="memory-content">{{ item.content }}</div>
        </div>
        <div class="memory-actions">
          <v-btn size="small" variant="tonal" :disabled="busy" @click="openEdit(item)">
            <AppIcon name="edit" :size="14" />
            <span class="ml-1">编辑</span>
          </v-btn>
          <v-btn
            size="small"
            variant="tonal"
            color="error"
            :disabled="busy"
            @click="askDelete(item)"
          >
            <AppIcon name="trash" :size="14" />
            <span class="ml-1">忘记</span>
          </v-btn>
        </div>
      </v-card>
    </div>

    <!-- 编辑 -->
    <v-dialog v-model="editOpen" max-width="580">
      <v-card class="dialog-card">
        <div class="dialog-head">
          <span class="section-mark"><AppIcon name="edit" :size="16" /></span>
          <div>
            <div class="dialog-title">编辑 #{{ editId }}</div>
            <div class="dialog-sub">可加「偏好」「背景」「目标」前缀来调整分类。</div>
          </div>
        </div>
        <v-textarea
          v-model="editContent"
          label="记忆内容"
          rows="5"
          maxlength="4000"
          counter
          variant="outlined"
          hide-details
        />
        <div class="dialog-actions">
          <v-btn variant="text" @click="editOpen = false">取消</v-btn>
          <v-btn
            color="primary"
            :loading="busy"
            :disabled="!editContent.trim()"
            @click="saveEdit"
          >
            保存修改
          </v-btn>
        </div>
      </v-card>
    </v-dialog>

    <!-- 删除确认 -->
    <v-dialog v-model="deleteOpen" max-width="460">
      <v-card class="dialog-card">
        <div class="dialog-head">
          <span class="section-mark danger"><AppIcon name="trash" :size="16" /></span>
          <div>
            <div class="dialog-title">忘记这条记忆？</div>
            <div class="dialog-sub">删除后不可恢复，且会同时刷新你的记忆上下文。</div>
          </div>
        </div>
        <div v-if="deleteTarget" class="delete-preview">{{ deleteTarget.content }}</div>
        <div class="dialog-actions">
          <v-btn variant="text" @click="deleteOpen = false">先留着</v-btn>
          <v-btn color="error" :loading="busy" @click="confirmDelete">确认忘记</v-btn>
        </div>
      </v-card>
    </v-dialog>
  </div>
</template>

<style scoped>
.tag-panel { margin-bottom: 16px; }
.toolbar-card { padding: 12px 14px; }
.toolbar-row { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.search-field { flex: 1 1 240px; min-width: 200px; max-width: 360px; }
.search-field :deep(.v-field) { background: var(--fm-soft) !important; border-radius: 12px !important; }
.search-field :deep(.v-field__prepend-inner) { color: var(--fm-muted); }
.filter-chips { display: flex; flex-wrap: wrap; gap: 7px; }
.filter-chip {
  display: inline-flex; align-items: center; gap: 6px;
  padding: 6px 12px;
  border: 1px solid var(--fm-line);
  border-radius: 99px;
  background: transparent;
  color: var(--fm-muted);
  font: inherit; font-size: 12px; font-weight: 650;
  cursor: pointer;
  transition: background 0.16s ease, color 0.16s ease, border-color 0.16s ease;
}
.filter-chip span { font-size: 10.5px; opacity: 0.75; }
.filter-chip:hover { background: var(--fm-soft); color: var(--fm-rose-deep); }
.filter-chip.active {
  border-color: transparent;
  background: var(--fm-rose);
  color: #fff9fc;
}
.v-theme--dark .filter-chip.active { color: #2b1c25; }
.empty-card { border: 1px dashed var(--fm-line-strong); border-radius: 22px; }
.empty-card code {
  padding: 1px 6px; border-radius: 6px;
  background: var(--fm-rose-soft); color: var(--fm-rose-deep);
}
.memory-list { display: flex; flex-direction: column; gap: 10px; }
.memory-card {
  display: flex; align-items: center; gap: 14px;
  padding: 15px 16px 15px 12px !important;
  overflow: hidden;
}
.memory-accent {
  width: 4px; align-self: stretch; flex: 0 0 auto;
  border-radius: 99px;
  background: var(--fm-rose);
}
.memory-accent.cat-background { background: var(--fm-plum); }
.memory-accent.cat-goal { background: var(--fm-sage); }
.memory-body { flex: 1; min-width: 0; }
.memory-top { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.memory-tags { display: inline-flex; align-items: center; gap: 6px; }
.id-chip {
  color: var(--fm-muted);
  font-size: 11px; font-weight: 700;
  font-variant-numeric: tabular-nums;
}
.cat-chip {
  padding: 2px 8px;
  border-radius: 99px;
  background: var(--fm-rose-soft);
  color: var(--fm-rose-deep);
  font-size: 10.5px; font-weight: 700;
}
.cat-chip.cat-background { background: var(--fm-plum-soft); color: var(--fm-plum); }
.cat-chip.cat-goal { background: var(--fm-sage-soft); color: var(--fm-sage); }
.memory-accent.cat-preference { background: var(--fm-rose); }
.memory-time { color: var(--fm-faint); font-size: 10.5px; }
.memory-content {
  margin-top: 7px;
  color: var(--fm-strong);
  font-size: 13.5px; line-height: 1.65;
  white-space: pre-wrap; word-break: break-word;
}
.memory-actions { display: flex; flex-direction: column; gap: 6px; flex: 0 0 auto; }
.dialog-card { padding: 22px; }
.dialog-head { display: flex; align-items: flex-start; gap: 11px; margin-bottom: 16px; }
.dialog-title { color: var(--fm-strong); font-size: 15px; font-weight: 700; }
.dialog-sub { margin-top: 2px; color: var(--fm-muted); font-size: 11.5px; }
.section-mark.danger { background: rgba(178, 84, 99, 0.12); color: #b25463; }
.delete-preview {
  margin-bottom: 16px; padding: 11px 13px;
  border: 1px solid var(--fm-line); border-radius: 12px;
  background: var(--fm-soft);
  color: var(--fm-ink); font-size: 12.5px;
  white-space: pre-wrap; word-break: break-word;
}
.dialog-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 18px; }
@media (max-width: 600px) {
  .memory-card { align-items: flex-start; flex-wrap: wrap; }
  .memory-actions { flex-direction: row; width: 100%; padding-left: 18px; }
}
</style>
