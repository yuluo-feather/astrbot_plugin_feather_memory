<script setup lang="ts">
import { computed, ref, watch } from "vue";
import AppIcon from "../components/AppIcon.vue";
import { api, MemberItem, MemoryItem, TagItem, TopicItem } from "../api/feather";
import { notify, state } from "../store";

const members = ref<MemberItem[]>([]);
const selectedKey = ref("");
const memories = ref<MemoryItem[]>([]);
const topics = ref<TopicItem[]>([]);
const tags = ref<TagItem[]>([]);
const loading = ref(true);
const detailLoading = ref(false);
const busy = ref(false);
const error = ref("");
const clearOpen = ref(false);
const clearTarget = ref<MemberItem | null>(null);
const disableOpen = ref(false);
const disableTarget = ref<MemberItem | null>(null);

const canView = computed(() => Boolean(state.capabilities?.view_member_memories));
const selected = computed(
  () => members.value.find((m) => m.user_key === selectedKey.value) ?? null,
);
const maxTopic = computed(() => Math.max(1, ...topics.value.map((t) => t.count)));

async function loadMembers(preferKey = ""): Promise<void> {
  loading.value = true;
  error.value = "";
  try {
    members.value = (await api.adminMembers()).items;
    if (preferKey && members.value.some((m) => m.user_key === preferKey)) {
      selectedKey.value = preferKey;
    } else if (!members.value.some((m) => m.user_key === selectedKey.value)) {
      selectedKey.value = members.value[0]?.user_key ?? "";
    }
    if (selectedKey.value) {
      await loadDetail(selectedKey.value);
    } else {
      memories.value = [];
      topics.value = [];
      tags.value = [];
    }
  } catch (err) {
    error.value = String(err);
  } finally {
    loading.value = false;
  }
}

async function loadDetail(key: string): Promise<void> {
  memories.value = [];
  topics.value = [];
  tags.value = [];
  if (!canView.value) return;
  detailLoading.value = true;
  try {
    const [m, t, g] = await Promise.all([
      api.adminMemberMemories(key),
      api.adminMemberTopics(key),
      api.adminMemberTags(key),
    ]);
    memories.value = m.items;
    topics.value = t.items;
    tags.value = g.items;
  } catch (err) {
    error.value = String(err);
  } finally {
    detailLoading.value = false;
  }
}

async function pick(item: MemberItem): Promise<void> {
  selectedKey.value = item.user_key;
  await loadDetail(item.user_key);
}

function askDisable(item: MemberItem): void {
  disableTarget.value = item;
  disableOpen.value = true;
}

async function confirmDisable(): Promise<void> {
  if (!disableTarget.value) return;
  const target = disableTarget.value;
  busy.value = true;
  error.value = "";
  try {
    const result = await api.adminMemberDisable(target.user_key);
    const failures = Array.isArray(result.failures) ? result.failures : [];
    disableOpen.value = false;
    disableTarget.value = null;
    if (failures.length) {
      notify("已停用，但文件清理未完成，请稍后重试", "warning");
    } else {
      notify("已停用该成员的个人记忆");
    }
    await loadMembers(target.user_key);
  } catch (err) {
    error.value = String(err);
  } finally {
    busy.value = false;
  }
}

function askClear(item: MemberItem): void {
  clearTarget.value = item;
  clearOpen.value = true;
}

async function confirmClear(): Promise<void> {
  if (!clearTarget.value) return;
  const target = clearTarget.value;
  busy.value = true;
  error.value = "";
  try {
    const result = await api.adminMemberClear(target.user_key);
    const failures = Array.isArray(result.failures) ? result.failures : [];
    clearOpen.value = false;
    clearTarget.value = null;
    if (failures.length) {
      notify("已清空，但文件清理未完成，请稍后重试", "warning");
    } else {
      notify("已清空该成员的个人作用域数据");
    }
    await loadMembers(target.user_key);
  } catch (err) {
    error.value = String(err);
  } finally {
    busy.value = false;
  }
}

watch(
  () => state.capabilities,
  (caps) => {
    if (!caps) return;
    if (!caps.admin) {
      loading.value = false;
      return;
    }
    void loadMembers(selectedKey.value);
  },
  { immediate: true },
);
</script>

<template>
  <div>
    <div class="page-heading">
      <div>
        <h1>成员记忆 <em>名录</em></h1>
        <p>成员的个人作用域按平台身份隔离，只用于治理：可停用或清空，不改变群记忆。</p>
      </div>
      <v-btn
        v-if="state.capabilities?.admin"
        variant="tonal"
        class="refresh-button"
        @click="loadMembers(selectedKey)"
      >
        <AppIcon name="refresh" :size="15" />
        <span class="ml-1">刷新</span>
      </v-btn>
    </div>

    <v-progress-linear v-if="loading" indeterminate color="primary" class="mb-4" />
    <v-alert v-if="error" type="error" variant="tonal" rounded="xl" class="mb-4" :text="error" />

    <!-- 非管理员 -->
    <v-card v-if="!state.capabilities?.admin" class="locked-card">
      <div class="locked-art"><AppIcon name="lock" :size="30" /></div>
      <div class="locked-title">成员记忆只对管理员开放</div>
      <p class="locked-desc">
        在羽忆插件配置的 <code>api_admin_usernames</code> 中加入你的 Dashboard 用户名后，
        这里会列出成员个人作用域的状态与计数，并可停用或清空。成员的个人记忆不会展示给非管理员。
      </p>
    </v-card>

    <template v-else-if="!loading">
      <div v-if="!members.length" class="fm-empty empty-card">
        <div class="empty-art"><AppIcon name="heart" :size="26" /></div>
        <strong>还没有成员个人作用域</strong>
        成员完成一次私聊占卜或主动保存记忆后，会出现在这里。
      </div>

      <v-row v-else>
        <v-col cols="12" md="5">
          <div class="group-list">
            <button
              v-for="item in members"
              :key="item.user_key"
              type="button"
              class="group-item"
              :class="{ active: item.user_key === selectedKey }"
              @click="pick(item)"
            >
              <div class="group-item-top">
                <span class="group-mark" :class="{ off: !item.enabled }">
                  <AppIcon name="heart" :size="16" />
                </span>
                <div class="group-key">{{ item.user_key }}</div>
                <span class="group-state" :class="{ off: !item.enabled }">
                  {{ item.enabled ? "已开启" : "已停用" }}
                </span>
              </div>
              <div class="group-stats">
                <span>记忆 {{ item.memories }}</span>
                <span>主题 {{ item.topics }}</span>
                <span>标签 {{ item.tags }}</span>
              </div>
              <div class="group-foot">
                <span>最近占卜 · {{ item.last_reading_at || "暂无" }}</span>
                <span class="group-chevron"><AppIcon name="spark" :size="12" /></span>
              </div>
            </button>
          </div>
        </v-col>

        <v-col cols="12" md="7">
          <v-card v-if="selected" class="fm-panel detail-card">
            <div class="detail-head">
              <div class="detail-title-wrap">
                <span class="detail-kicker">个人作用域</span>
                <div class="detail-key">{{ selected.user_key }}</div>
                <div class="detail-meta">
                  自动历史 {{ selected.auto_history ? "开启" : "关闭" }} ·
                  主题记录 {{ selected.store_topic ? "开启" : "关闭" }}
                </div>
              </div>
              <div class="detail-actions">
                <v-btn
                  v-if="selected.enabled"
                  size="small"
                  variant="tonal"
                  :disabled="busy"
                  @click="askDisable(selected)"
                >
                  停用该成员
                </v-btn>
                <v-btn
                  size="small"
                  variant="tonal"
                  color="error"
                  :disabled="busy"
                  @click="askClear(selected)"
                >
                  <AppIcon name="trash" :size="14" />
                  <span class="ml-1">清理</span>
                </v-btn>
              </div>
            </div>

            <v-alert
              v-if="!canView"
              type="info"
              variant="tonal"
              rounded="xl"
              class="view-note"
              text="当前只显示计数与状态，不显示成员正文。管理员可在羽忆插件配置打开 api_admin_view_member_memories 查看主动记忆、近期主题与今日标签。"
            />

            <template v-else>
              <v-progress-linear v-if="detailLoading" indeterminate color="primary" class="mb-3" />

              <div class="detail-section">
                <div class="detail-section-title">
                  <span class="section-mark plum"><AppIcon name="clock" :size="14" /></span>
                  近期主题
                  <span class="count-pill">{{ topics.length }}</span>
                </div>
                <div v-if="!topics.length" class="mini-empty">暂时没有个人主题记录。</div>
                <div v-for="topic in topics" :key="topic.topic" class="topic-row">
                  <span class="topic-name">{{ topic.topic }}</span>
                  <div class="fm-progress-track topic-track">
                    <div
                      class="fm-progress-fill"
                      :style="{ width: `${Math.max(8, (topic.count / maxTopic) * 100)}%` }"
                    ></div>
                  </div>
                  <span class="topic-count">{{ topic.count }} 次</span>
                </div>
              </div>

              <div class="detail-section">
                <div class="detail-section-title">
                  <span class="section-mark gold"><AppIcon name="tag" :size="14" /></span>
                  今日标签
                  <span class="count-pill">{{ tags.length }}</span>
                </div>
                <template v-if="tags.length">
                  <div v-for="tag in tags" :key="tag.tag_key + tag.day_key" class="fm-tag-ticket">
                    <span class="tag-badge"><AppIcon name="spark" :size="15" /></span>
                    <div>
                      <div class="tag-label">{{ tag.label }} · {{ tag.day_key }}</div>
                      <div class="tag-value">{{ tag.value }}</div>
                      <div class="tag-meta">有效至 {{ tag.expires_at }}</div>
                    </div>
                  </div>
                </template>
                <div v-else class="mini-empty">该成员今天还没有牌语标签。</div>
              </div>

              <div class="detail-section">
                <div class="detail-section-title">
                  <span class="section-mark sage"><AppIcon name="book" :size="14" /></span>
                  主动记忆
                  <span class="count-pill">{{ memories.length }}</span>
                </div>
                <div v-if="!memories.length" class="mini-empty">该成员目前没有主动保存的记忆。</div>
                <div v-else class="group-memory-list">
                  <div v-for="item in memories" :key="item.id" class="group-memory-item">
                    <span class="id-chip">#{{ item.id }} · {{ item.category_label }}</span>
                    <span>{{ item.content }}</span>
                  </div>
                </div>
              </div>
            </template>
          </v-card>
        </v-col>
      </v-row>
    </template>

    <v-dialog v-model="disableOpen" max-width="460">
      <v-card class="dialog-card">
        <div class="dialog-head">
          <span class="section-mark danger"><AppIcon name="lock" :size="16" /></span>
          <div>
            <div class="dialog-title">停用这个成员的个人记忆？</div>
            <div class="dialog-sub">
              会停止该成员的记录与注入，并清理待处理事件与个人上下文，不影响群记忆。
            </div>
          </div>
        </div>
        <div v-if="disableTarget" class="delete-preview">{{ disableTarget.user_key }}</div>
        <div class="dialog-actions">
          <v-btn variant="text" @click="disableOpen = false">先留着</v-btn>
          <v-btn color="error" :loading="busy" @click="confirmDisable">确认停用</v-btn>
        </div>
      </v-card>
    </v-dialog>

    <v-dialog v-model="clearOpen" max-width="460">
      <v-card class="dialog-card">
        <div class="dialog-head">
          <span class="section-mark danger"><AppIcon name="trash" :size="16" /></span>
          <div>
            <div class="dialog-title">清理这个成员的个人记忆？</div>
            <div class="dialog-sub">
              会删除该成员的个人主动记忆、近期主题、今日标签与个人上下文，不影响群记忆；不可恢复。
            </div>
          </div>
        </div>
        <div v-if="clearTarget" class="delete-preview">{{ clearTarget.user_key }}</div>
        <div class="dialog-actions">
          <v-btn variant="text" @click="clearOpen = false">先留着</v-btn>
          <v-btn color="error" :loading="busy" @click="confirmClear">确认清理</v-btn>
        </div>
      </v-card>
    </v-dialog>
  </div>
</template>

<style scoped>
.locked-card {
  display: flex; flex-direction: column; align-items: center;
  padding: 44px 28px; text-align: center;
}
.locked-art {
  width: 64px; height: 64px;
  display: grid; place-items: center;
  border-radius: 22px;
  background: var(--fm-plum-soft); color: var(--fm-plum);
}
.locked-title { margin-top: 16px; color: var(--fm-strong); font-size: 16px; font-weight: 700; }
.locked-desc { max-width: 48ch; margin: 8px 0 0; color: var(--fm-muted); font-size: 12.5px; line-height: 1.8; }
.locked-desc code {
  padding: 1px 6px; border-radius: 6px;
  background: var(--fm-soft-2); color: var(--fm-plum);
}
.empty-card { border: 1px dashed var(--fm-line-strong); border-radius: 22px; }
.group-list { display: flex; flex-direction: column; gap: 10px; }
.group-item {
  width: 100%;
  padding: 14px 15px;
  border: 1px solid var(--fm-line);
  border-radius: 18px;
  background: var(--fm-card);
  color: inherit;
  text-align: left;
  font: inherit;
  cursor: pointer;
  box-shadow: var(--fm-shadow-soft);
  transition: border-color 0.18s ease, box-shadow 0.18s ease, transform 0.18s ease;
}
.group-item:hover { border-color: var(--fm-line-strong); transform: translateY(-1px); }
.group-item.active {
  border-color: rgba(166, 94, 131, 0.45);
  box-shadow: 0 12px 28px rgba(166, 94, 131, 0.12);
  background: linear-gradient(145deg, var(--fm-card-solid), var(--fm-rose-soft));
}
.group-item-top { display: flex; align-items: center; gap: 9px; }
.group-mark {
  width: 30px; height: 30px; flex: 0 0 auto;
  display: grid; place-items: center;
  border-radius: 10px;
  background: var(--fm-rose-soft); color: var(--fm-rose);
}
.group-mark.off { background: var(--fm-soft-2); color: var(--fm-faint); }
.group-key {
  flex: 1; min-width: 0;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  color: var(--fm-strong); font-size: 12px; font-weight: 650;
}
.group-state {
  padding: 2px 8px;
  border-radius: 99px;
  background: var(--fm-sage-soft); color: var(--fm-sage);
  font-size: 10px; font-weight: 700;
}
.group-state.off { background: var(--fm-soft-2); color: var(--fm-muted); }
.group-stats {
  display: flex; flex-wrap: wrap; gap: 6px;
  margin-top: 10px;
}
.group-stats span {
  padding: 3px 8px;
  border-radius: 8px;
  background: var(--fm-soft);
  color: var(--fm-muted);
  font-size: 10.5px; font-weight: 600;
}
.group-foot {
  display: flex; align-items: center; justify-content: space-between;
  margin-top: 9px;
  color: var(--fm-faint); font-size: 10.5px;
}
.group-chevron { color: var(--fm-rose); }
.detail-card { padding: 20px 20px 8px; }
.detail-head {
  display: flex; align-items: flex-start; justify-content: space-between;
  gap: 12px; flex-wrap: wrap;
  padding-bottom: 15px; border-bottom: 1px dashed var(--fm-line);
}
.detail-kicker { color: var(--fm-rose); font-size: 10.5px; font-weight: 700; letter-spacing: 0.12em; }
.detail-key {
  margin-top: 3px;
  color: var(--fm-strong); font-size: 14px; font-weight: 700;
  word-break: break-all;
}
.detail-meta { margin-top: 4px; color: var(--fm-muted); font-size: 11px; }
.detail-actions { display: flex; gap: 7px; flex-wrap: wrap; }
.view-note { margin: 15px 0 8px; font-size: 12px; line-height: 1.7; }
.detail-section { padding: 15px 0; border-bottom: 1px dashed var(--fm-line); }
.detail-section:last-child { border-bottom: 0; }
.detail-section-title {
  display: flex; align-items: center; gap: 8px;
  margin-bottom: 10px;
  color: var(--fm-strong); font-size: 12.5px; font-weight: 700;
}
.count-pill {
  padding: 1px 7px;
  border-radius: 99px;
  background: var(--fm-soft-2); color: var(--fm-muted);
  font-size: 10px; font-weight: 700;
}
.mini-empty { color: var(--fm-muted); font-size: 11.5px; padding: 4px 0; }
.topic-row { display: flex; align-items: center; gap: 10px; padding: 5px 0; }
.topic-name { width: 48px; flex: 0 0 auto; color: var(--fm-ink); font-size: 12px; font-weight: 650; }
.topic-track { flex: 1; }
.topic-count { width: 44px; flex: 0 0 auto; text-align: right; color: var(--fm-muted); font-size: 10.5px; }
.group-memory-list { display: flex; flex-direction: column; gap: 6px; }
.group-memory-item {
  display: flex; align-items: baseline; gap: 8px;
  padding: 8px 10px;
  border-radius: 11px;
  background: var(--fm-soft);
  font-size: 12px; color: var(--fm-ink);
}
.id-chip { flex: 0 0 auto; color: var(--fm-rose); font-size: 10.5px; font-weight: 700; white-space: nowrap; }
.dialog-card { padding: 22px; }
.dialog-head { display: flex; align-items: flex-start; gap: 11px; margin-bottom: 16px; }
.dialog-title { color: var(--fm-strong); font-size: 15px; font-weight: 700; }
.dialog-sub { margin-top: 2px; color: var(--fm-muted); font-size: 11.5px; line-height: 1.6; }
.section-mark.danger { background: rgba(178, 84, 99, 0.12); color: #b25463; }
.delete-preview {
  padding: 10px 12px; border-radius: 12px;
  border: 1px solid var(--fm-line); background: var(--fm-soft);
  font-size: 12px; word-break: break-all;
}
.dialog-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 18px; }
</style>
