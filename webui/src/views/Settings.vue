<script setup lang="ts">
import { onMounted, ref } from "vue";
import AppIcon from "../components/AppIcon.vue";
import { api } from "../api/feather";
import { notify } from "../store";

const autoHistory = ref(true);
const storeTopic = ref(true);
const enabled = ref(false);
const loading = ref(true);
const busy = ref(false);
const error = ref("");

const principles = [
  {
    icon: "lock",
    title: "不保存原话",
    text: "只留下固定主题、牌阵 / 牌面与今日标签；原始问题和聊天原文不会入库。",
  },
  {
    icon: "users",
    title: "个人与群聊隔离",
    text: "个人记忆不进群，群记忆不出群；群内只注入本群的共享上下文。",
  },
  {
    icon: "clock",
    title: "今日牌语当日有效",
    text: "按星羽“今天”时区次日 00:00 过期；读路径、上下文与清理任务都会过滤。",
  },
  {
    icon: "shield",
    title: "只在本机 SQLite",
    text: "记忆正文只保存在你本机的 plugin_data；清空会同时删除导出副本，日志不记正文。",
  },
];

async function load(): Promise<void> {
  loading.value = true;
  error.value = "";
  try {
    const overview = await api.overview();
    autoHistory.value = Boolean(overview.auto_history);
    storeTopic.value = Boolean(overview.store_topic);
    enabled.value = Boolean(overview.enabled);
  } catch (err) {
    error.value = String(err);
  } finally {
    loading.value = false;
  }
}

async function save(): Promise<void> {
  busy.value = true;
  error.value = "";
  try {
    await api.updateSettings({
      auto_history: autoHistory.value,
      store_topic: storeTopic.value,
    });
    notify("设置已保存");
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
        <h1>设置与隐私 <em>羽约</em></h1>
        <p>你决定本羽能记住什么、记到什么时候；每一项都可以随时收回。</p>
      </div>
    </div>

    <v-progress-linear v-if="loading" indeterminate color="primary" class="mb-4" />
    <v-alert v-if="error" type="error" variant="tonal" rounded="xl" class="mb-4" :text="error" />

    <v-card v-if="!loading" class="status-banner mb-4" :class="{ off: !enabled }">
      <div class="banner-icon">
        <AppIcon :name="enabled ? 'spark' : 'lock'" :size="20" />
      </div>
      <div class="banner-copy">
        <div class="banner-title">{{ enabled ? "羽忆正在为你记录" : "总开关目前未开启" }}</div>
        <div class="banner-text">
          总开关可在私聊发送 <code>/羽忆 开启</code> 或 <code>/羽忆 关闭</code> 调整；
          下方是单项细调，关闭后不会影响已经保存的记忆。
        </div>
      </div>
      <v-chip
        size="small"
        variant="tonal"
        :color="enabled ? 'success' : undefined"
      >
        {{ enabled ? "已开启" : "未开启" }}
      </v-chip>
    </v-card>

    <v-row v-if="!loading">
      <v-col cols="12" md="6">
        <v-card class="fm-panel h-100">
          <v-card-title>
            <span class="section-mark plum"><AppIcon name="sliders" :size="16" /></span>
            <span class="section-title">个人开关</span>
          </v-card-title>
          <v-card-text>
            <div class="fm-switch-row">
              <div class="fm-switch-copy">
                <span class="fm-switch-icon"><AppIcon name="book" :size="16" /></span>
                <div>
                  <div class="fm-switch-title">自动历史</div>
                  <div class="fm-switch-desc">
                    允许把私聊普通占卜计入近期主题；只记固定主题，不记原话。
                  </div>
                </div>
              </div>
              <v-switch v-model="autoHistory" color="primary" hide-details inset />
            </div>
            <div class="fm-switch-row">
              <div class="fm-switch-copy">
                <span class="fm-switch-icon"><AppIcon name="tag" :size="16" /></span>
                <div>
                  <div class="fm-switch-title">主题记录</div>
                  <div class="fm-switch-desc">
                    允许事件携带固定主题枚举；开启前需要先打开自动历史。
                  </div>
                </div>
              </div>
              <v-switch v-model="storeTopic" color="primary" hide-details inset />
            </div>
            <div class="save-row">
              <v-btn color="primary" :loading="busy" @click="save">
                <AppIcon name="check" :size="15" />
                <span class="ml-1">保存设置</span>
              </v-btn>
              <span class="save-hint">保存后立即生效，无需重载插件。</span>
            </div>
          </v-card-text>
        </v-card>
      </v-col>

      <v-col cols="12" md="6">
        <v-card class="fm-panel h-100">
          <v-card-title>
            <span class="section-mark sage"><AppIcon name="shield" :size="16" /></span>
            <span class="section-title">隐私约定</span>
          </v-card-title>
          <v-card-text>
            <div class="principle-grid">
              <div v-for="item in principles" :key="item.title" class="principle-item">
                <span class="principle-icon"><AppIcon :name="item.icon" :size="16" /></span>
                <div>
                  <div class="principle-title">{{ item.title }}</div>
                  <div class="principle-text">{{ item.text }}</div>
                </div>
              </div>
            </div>
          </v-card-text>
        </v-card>
      </v-col>
    </v-row>
  </div>
</template>

<style scoped>
.status-banner {
  display: flex; align-items: center; gap: 14px;
  padding: 16px 18px;
  background: linear-gradient(135deg, var(--fm-card-solid), var(--fm-sage-soft)) !important;
}
.status-banner.off {
  background: linear-gradient(135deg, var(--fm-card-solid), var(--fm-soft-2)) !important;
}
.banner-icon {
  width: 42px; height: 42px; flex: 0 0 auto;
  display: grid; place-items: center;
  border-radius: 14px;
  background: var(--fm-card-solid);
  color: var(--fm-sage);
  box-shadow: 0 5px 14px rgba(91, 56, 76, 0.07);
}
.status-banner.off .banner-icon { color: var(--fm-muted); }
.banner-copy { flex: 1; min-width: 0; }
.banner-title { color: var(--fm-strong); font-size: 13.5px; font-weight: 700; }
.banner-text { margin-top: 3px; color: var(--fm-muted); font-size: 11.5px; line-height: 1.65; }
.banner-text code {
  padding: 1px 6px; border-radius: 6px;
  background: rgba(166, 94, 131, 0.12); color: var(--fm-rose-deep);
}
.save-row { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; margin-top: 16px; padding-top: 14px; border-top: 1px dashed var(--fm-line); }
.save-hint { color: var(--fm-muted); font-size: 11px; }
.principle-grid { display: grid; grid-template-columns: 1fr; gap: 13px; padding-top: 4px; }
.principle-item { display: flex; gap: 11px; align-items: flex-start; }
.principle-icon {
  width: 30px; height: 30px; flex: 0 0 auto;
  display: grid; place-items: center;
  border-radius: 10px;
  background: var(--fm-soft-2); color: var(--fm-plum);
}
.principle-title { color: var(--fm-strong); font-size: 12.5px; font-weight: 700; }
.principle-text { margin-top: 2px; color: var(--fm-muted); font-size: 11.5px; line-height: 1.65; }
@media (min-width: 600px) {
  .principle-grid { grid-template-columns: 1fr 1fr; }
}
@media (max-width: 600px) {
  .status-banner { flex-wrap: wrap; }
}
</style>
