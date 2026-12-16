<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import AppIcon from "../components/AppIcon.vue";
import { api, BindingStatus, TagItem } from "../api/feather";
import { loadBase, notify, state } from "../store";

const overview = ref<Record<string, any> | null>(null);
const binding = ref<BindingStatus | null>(null);
const code = ref("");
const error = ref("");
const loading = ref(true);
const busy = ref(false);

async function load(): Promise<void> {
  loading.value = true;
  error.value = "";
  try {
    binding.value = await api.bindingStatus();
    overview.value = binding.value.bound ? await api.overview() : null;
  } catch (err) {
    error.value = String(err);
  } finally {
    loading.value = false;
  }
}

async function submitBind(): Promise<void> {
  busy.value = true;
  error.value = "";
  try {
    await api.bind(code.value.trim());
    code.value = "";
    notify("绑定成功，欢迎回到拾羽馆");
    await load();
    await loadBase();
  } catch (err) {
    error.value = String(err);
  } finally {
    busy.value = false;
  }
}

async function unbind(): Promise<void> {
  if (!window.confirm("确认解除当前 Dashboard 账号与平台身份的绑定？")) {
    return;
  }
  busy.value = true;
  error.value = "";
  try {
    await api.unbind();
    notify("已解除绑定");
    await load();
    await loadBase();
  } catch (err) {
    error.value = String(err);
  } finally {
    busy.value = false;
  }
}

const tags = computed<TagItem[]>(() => (overview.value?.tags as TagItem[] | undefined) ?? []);
const displayVersion = computed(() =>
  overview.value?.plugin_version ? `v${overview.value.plugin_version}` : "—",
);

onMounted(load);
</script>

<template>
  <div class="overview-page">
    <v-progress-linear v-if="loading" indeterminate color="primary" class="mb-4" />
    <v-alert v-if="error" type="error" variant="tonal" rounded="xl" class="mb-4" :text="error" />

    <template v-if="!loading">
      <!-- 未绑定：引导绑定 -->
      <section v-if="!binding?.bound" class="hero-card onboarding">
        <div class="hero-copy">
          <div class="hero-kicker"><AppIcon name="spark" :size="15" /> 欢迎来到拾羽馆</div>
          <h1 class="hero-title">先把你的平台身份<br /><em>轻轻系在这里</em></h1>
          <p class="hero-desc">
            在私聊里发送 <code>/羽忆 绑定</code>，本羽会给你一枚 6 位一次性绑定码，
            10 分钟内有效。输入后就能在这里整理自己的记忆。
          </p>
          <div class="bind-row">
            <v-text-field
              v-model="code"
              label="6 位绑定码"
              placeholder="例如 482913"
              maxlength="6"
              hide-details
              density="comfortable"
              variant="outlined"
              class="bind-input"
              @keyup.enter="code.trim().length === 6 && submitBind()"
            />
            <v-btn
              color="primary"
              size="large"
              :loading="busy"
              :disabled="code.trim().length !== 6"
              @click="submitBind"
            >
              进入拾羽馆
            </v-btn>
          </div>
          <div class="hero-steps">
            <div class="hero-step"><span>1</span>私聊发送 /羽忆 绑定</div>
            <div class="hero-step"><span>2</span>把 6 位码填在上方</div>
            <div class="hero-step"><span>3</span>开始整理自己的记忆</div>
          </div>
        </div>
        <div class="hero-art" aria-hidden="true">
          <i class="orbit orbit-1"></i>
          <i class="orbit orbit-2"></i>
          <i class="orbit orbit-3"></i>
          <span class="orbit-core"><AppIcon name="spark" :size="30" /></span>
          <b class="orbit-dot d1"></b><b class="orbit-dot d2"></b><b class="orbit-dot d3"></b>
        </div>
      </section>

      <template v-else-if="overview">
        <!-- 已绑定：品牌横幅 -->
        <section class="hero-card bound">
          <div class="hero-copy">
            <div class="hero-kicker"><AppIcon name="spark" :size="15" /> 拾羽馆 · 今日状态</div>
            <h1 class="hero-title">记忆已为你归位</h1>
            <p class="hero-desc">
              这里陈列着你允许留下的一切。今日牌语只留到今晚，其他记忆会安静地等你回来翻看。
            </p>
            <div class="hero-chips">
              <span class="hero-chip"><AppIcon name="shield" :size="13" /> 版本 {{ displayVersion }}</span>
              <span class="hero-chip" :class="{ on: overview.enabled }">
                <AppIcon name="check" :size="13" /> {{ overview.enabled ? "已开启" : "未开启" }}
              </span>
              <span v-if="overview.admin" class="hero-chip gold">
                <AppIcon name="spark" :size="13" /> 管理员视角
              </span>
            </div>
            <div class="hero-actions">
              <v-btn color="primary" :to="{ path: '/memories' }">
                <AppIcon name="book" :size="16" />
                <span class="ml-1">翻看我的记忆</span>
              </v-btn>
              <v-btn variant="outlined" :to="{ path: '/topics' }">
                <AppIcon name="clock" :size="16" />
                <span class="ml-1">近期主题</span>
              </v-btn>
            </div>
          </div>
          <div class="hero-art" aria-hidden="true">
            <i class="orbit orbit-1"></i>
            <i class="orbit orbit-2"></i>
            <i class="orbit orbit-3"></i>
            <span class="orbit-core"><AppIcon name="spark" :size="30" /></span>
            <b class="orbit-dot d1"></b><b class="orbit-dot d2"></b><b class="orbit-dot d3"></b>
          </div>
        </section>

        <!-- 统计卡 -->
        <v-row class="stats-row">
          <v-col cols="12" sm="6" md="3">
            <v-card class="fm-stat-card stat-rose">
              <v-card-text>
                <span class="stat-icon"><AppIcon name="book" :size="17" /></span>
                <div class="stat-label">主动保存的记忆</div>
                <div class="stat-value">{{ overview.memory_count }}</div>
              </v-card-text>
            </v-card>
          </v-col>
          <v-col cols="12" sm="6" md="3">
            <v-card class="fm-stat-card stat-plum">
              <v-card-text>
                <span class="stat-icon"><AppIcon name="clock" :size="17" /></span>
                <div class="stat-label">近期主题</div>
                <div class="stat-value">{{ overview.topic_count }}</div>
              </v-card-text>
            </v-card>
          </v-col>
          <v-col cols="12" sm="6" md="3">
            <v-card class="fm-stat-card stat-gold">
              <v-card-text>
                <span class="stat-icon"><AppIcon name="tag" :size="17" /></span>
                <div class="stat-label">今日标签</div>
                <div class="stat-value">{{ overview.tag_count }}</div>
              </v-card-text>
            </v-card>
          </v-col>
          <v-col cols="12" sm="6" md="3">
            <v-card class="fm-stat-card stat-sage">
              <v-card-text>
                <span class="stat-icon">
                  <AppIcon :name="overview.admin ? 'users' : 'spark'" :size="17" />
                </span>
                <div class="stat-label">{{ overview.admin ? "群记忆作用域" : "自动记录" }}</div>
                <div class="stat-value">
                  <template v-if="overview.admin">{{ overview.group_count ?? 0 }}</template>
                  <template v-else>{{ overview.auto_history ? "开" : "关" }}</template>
                </div>
              </v-card-text>
            </v-card>
          </v-col>
        </v-row>

        <v-row class="mt-1">
          <v-col cols="12" md="7">
            <v-card class="fm-panel h-100">
              <v-card-title>
                <span class="section-mark plum"><AppIcon name="sliders" :size="16" /></span>
                <span class="section-title">当前状态</span>
                <v-spacer />
                <v-chip size="x-small" variant="tonal">本机 SQLite</v-chip>
              </v-card-title>
              <v-card-text>
                <div class="fm-kv-row">
                  <span class="k">总开关</span>
                  <span class="v">
                    <v-chip
                      size="x-small"
                      variant="tonal"
                      :color="overview.enabled ? 'success' : undefined"
                    >
                      {{ overview.enabled ? "已开启" : "未开启" }}
                    </v-chip>
                  </span>
                </div>
                <div class="fm-kv-row">
                  <span class="k">自动历史</span>
                  <span class="v">{{ overview.auto_history ? "开" : "关" }}</span>
                </div>
                <div class="fm-kv-row">
                  <span class="k">主题记录</span>
                  <span class="v">{{ overview.store_topic ? "开" : "关" }}</span>
                </div>
                <div class="fm-kv-row">
                  <span class="k">身份绑定</span>
                  <span class="v">{{ overview.bound_at || "已绑定" }}</span>
                </div>
                <div class="fm-kv-row">
                  <span class="k">馆内权限</span>
                  <span class="v">{{ overview.admin ? "管理员" : "个人" }}</span>
                </div>
                <div class="fm-kv-row">
                  <span class="k">服务版本</span>
                  <span class="v">{{ displayVersion }}</span>
                </div>
                <div class="status-actions">
                  <v-btn variant="tonal" size="small" :to="{ path: '/settings' }">
                    <AppIcon name="sliders" :size="14" />
                    <span class="ml-1">调整开关</span>
                  </v-btn>
                  <v-btn variant="text" size="small" :disabled="busy" @click="unbind">
                    解除绑定
                  </v-btn>
                </div>
              </v-card-text>
            </v-card>
          </v-col>

          <v-col cols="12" md="5">
            <v-card class="fm-panel h-100">
              <v-card-title>
                <span class="section-mark gold"><AppIcon name="tag" :size="16" /></span>
                <span class="section-title">今日牌语</span>
                <v-spacer />
                <v-chip size="x-small" variant="tonal">当日有效</v-chip>
              </v-card-title>
              <v-card-text>
                <template v-if="tags.length">
                  <div v-for="tag in tags" :key="tag.tag_key + tag.day_key" class="fm-tag-ticket">
                    <span class="tag-badge"><AppIcon name="spark" :size="16" /></span>
                    <div>
                      <div class="tag-label">{{ tag.label }} · {{ tag.day_key }}</div>
                      <div class="tag-value">{{ tag.value }}</div>
                      <div class="tag-meta">有效至 {{ tag.expires_at }}</div>
                    </div>
                  </div>
                </template>
                <div v-else class="fm-empty">
                  <div class="empty-art"><AppIcon name="tag" :size="24" /></div>
                  <strong>今天还没有牌语</strong>
                  做完今日牌运后，它会在次日 00:00 自动隐去。
                </div>
              </v-card-text>
            </v-card>
          </v-col>
        </v-row>
      </template>
    </template>
  </div>
</template>

<style scoped>
.hero-card {
  position: relative;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 18px;
  overflow: hidden;
  margin-bottom: 20px;
  padding: 30px 32px;
  border: 1px solid var(--fm-line);
  border-radius: 26px;
  background:
    radial-gradient(circle at 88% 16%, rgba(246, 214, 196, 0.55), transparent 24rem),
    linear-gradient(135deg, rgba(255, 252, 250, 0.96), rgba(246, 231, 239, 0.86) 55%, rgba(239, 233, 245, 0.9));
  box-shadow: var(--fm-shadow);
}
.v-theme--dark .hero-card {
  background:
    radial-gradient(circle at 88% 16%, rgba(120, 78, 62, 0.25), transparent 24rem),
    linear-gradient(135deg, rgba(45, 38, 51, 0.96), rgba(58, 45, 58, 0.9) 55%, rgba(49, 45, 64, 0.92));
}
.hero-card.onboarding {
  background:
    radial-gradient(circle at 88% 16%, rgba(246, 214, 196, 0.55), transparent 24rem),
    linear-gradient(135deg, rgba(255, 252, 250, 0.97), rgba(243, 230, 241, 0.9) 55%, rgba(232, 238, 246, 0.9));
}
.hero-copy { position: relative; z-index: 1; min-width: 0; }
.hero-kicker {
  display: inline-flex; align-items: center; gap: 6px;
  color: var(--fm-rose);
  font-size: 11.5px; font-weight: 700; letter-spacing: 0.12em;
}
.hero-title {
  margin: 12px 0 0;
  color: var(--fm-strong);
  font-size: 32px; font-weight: 700; line-height: 1.32; letter-spacing: 0.02em;
}
.hero-title em { color: var(--fm-rose); font-style: normal; }
.hero-desc {
  max-width: 56ch;
  margin: 12px 0 0;
  color: var(--fm-ink);
  font-size: 13px; line-height: 1.8;
  opacity: 0.82;
}
.hero-desc code {
  padding: 2px 7px;
  border-radius: 7px;
  background: rgba(166, 94, 131, 0.12);
  color: var(--fm-rose-deep);
  font-size: 12px;
}
.bind-row {
  display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
  margin-top: 20px;
}
.bind-input { width: 230px; flex: 0 0 auto; }
.hero-steps { display: flex; flex-wrap: wrap; gap: 8px 18px; margin-top: 18px; }
.hero-step {
  display: inline-flex; align-items: center; gap: 7px;
  color: var(--fm-muted); font-size: 11.5px;
}
.hero-step span {
  width: 19px; height: 19px;
  display: inline-grid; place-items: center;
  border-radius: 50%;
  background: rgba(166, 94, 131, 0.14);
  color: var(--fm-rose-deep);
  font-size: 10px; font-weight: 700;
}
.hero-chips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 16px; }
.hero-chip {
  display: inline-flex; align-items: center; gap: 5px;
  padding: 5px 10px;
  border: 1px solid var(--fm-line);
  border-radius: 99px;
  background: rgba(255, 253, 251, 0.68);
  color: var(--fm-muted);
  font-size: 11px; font-weight: 650;
}
.v-theme--dark .hero-chip { background: rgba(255, 255, 255, 0.05); }
.hero-chip.on { color: var(--fm-sage); }
.hero-chip.gold { color: var(--fm-gold); }
.hero-actions { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 20px; }
.hero-art {
  position: relative;
  align-self: center;
  width: 190px; height: 190px;
  display: grid; place-items: center;
  color: var(--fm-rose);
}
.hero-art .orbit {
  position: absolute;
  border-radius: 50%;
  border: 1px solid rgba(166, 94, 131, 0.24);
}
.hero-art .orbit-1 { width: 176px; height: 176px; }
.hero-art .orbit-2 {
  width: 132px; height: 132px;
  border-style: dashed;
  border-color: rgba(109, 87, 119, 0.28);
  transform: rotate(18deg);
}
.hero-art .orbit-3 {
  width: 92px; height: 92px;
  border-color: rgba(185, 141, 87, 0.32);
}
.hero-art .orbit-core {
  position: relative; z-index: 1;
  width: 64px; height: 64px;
  display: grid; place-items: center;
  border-radius: 22px;
  background: rgba(255, 253, 251, 0.72);
  color: var(--fm-rose);
  box-shadow: 0 10px 24px rgba(166, 94, 131, 0.16);
}
.v-theme--dark .hero-art .orbit-core { background: rgba(48, 40, 56, 0.8); }
.hero-art .orbit-dot {
  position: absolute;
  width: 8px; height: 8px;
  border-radius: 50%;
  background: var(--fm-rose);
  box-shadow: 0 0 0 4px rgba(166, 94, 131, 0.12);
}
.hero-art .orbit-dot.d1 { top: 8px; left: 92px; }
.hero-art .orbit-dot.d2 { right: 14px; bottom: 48px; background: var(--fm-gold); box-shadow: 0 0 0 4px rgba(185, 141, 87, 0.16); }
.hero-art .orbit-dot.d3 { left: 26px; bottom: 38px; width: 6px; height: 6px; background: var(--fm-plum); }
.stats-row { margin-top: 0; }
.status-actions {
  display: flex; align-items: center; gap: 8px;
  margin-top: 16px; padding-top: 14px;
  border-top: 1px dashed var(--fm-line);
}
@media (max-width: 760px) {
  .hero-card { grid-template-columns: 1fr; padding: 24px 20px; }
  .hero-art { display: none; }
  .hero-title { font-size: 25px; }
  .bind-input { width: 100%; }
}
</style>
