<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import AppIcon from "../components/AppIcon.vue";
import { api, TopicItem } from "../api/feather";

const topics = ref<TopicItem[]>([]);
const loading = ref(true);
const error = ref("");

const maxCount = computed(() => Math.max(1, ...topics.value.map((t) => t.count)));
const totalCount = computed(() => topics.value.reduce((sum, t) => sum + t.count, 0));

onMounted(async () => {
  try {
    topics.value = (await api.topics()).items;
  } catch (err) {
    error.value = String(err);
  } finally {
    loading.value = false;
  }
});
</script>

<template>
  <div>
    <div class="page-heading">
      <div>
        <h1>近期主题 <em>脉络</em></h1>
        <p>统计最近 180 天内普通占卜的固定主题枚举，最多保留 200 条记录，不展示原始问题。</p>
      </div>
    </div>

    <v-progress-linear v-if="loading" indeterminate color="primary" class="mb-4" />
    <v-alert v-if="error" type="error" variant="tonal" rounded="xl" class="mb-4" :text="error" />

    <v-row v-if="!loading">
      <v-col cols="12" md="8">
        <v-card class="fm-panel">
          <v-card-title>
            <span class="section-mark plum"><AppIcon name="clock" :size="16" /></span>
            <span class="section-title">主题分布</span>
            <v-spacer />
            <v-chip v-if="topics.length" size="x-small" variant="tonal">
              共 {{ totalCount }} 次
            </v-chip>
          </v-card-title>
          <v-card-text>
            <div v-if="!topics.length" class="fm-empty">
              <div class="empty-art"><AppIcon name="clock" :size="25" /></div>
              <strong>还没有近期主题</strong>
              私聊里做一次普通占卜后，固定主题会慢慢沉淀在这里。
            </div>
            <div v-else class="topic-list">
              <div v-for="(topic, index) in topics" :key="topic.topic" class="topic-item">
                <div class="topic-rank">{{ String(index + 1).padStart(2, "0") }}</div>
                <div class="topic-main">
                  <div class="topic-head">
                    <span class="topic-name">{{ topic.topic }}</span>
                    <span class="topic-count">{{ topic.count }} 次</span>
                  </div>
                  <div class="fm-progress-track">
                    <div
                      class="fm-progress-fill"
                      :style="{ width: `${Math.max(6, (topic.count / maxCount) * 100)}%` }"
                    ></div>
                  </div>
                  <div class="topic-time">最近 {{ topic.last_at }}</div>
                </div>
              </div>
            </div>
          </v-card-text>
        </v-card>
      </v-col>

      <v-col cols="12" md="4">
        <v-card class="fm-panel info-card">
          <v-card-title>
            <span class="section-mark sage"><AppIcon name="shield" :size="16" /></span>
            <span class="section-title">主题是怎么来的</span>
          </v-card-title>
          <v-card-text>
            <div class="info-item">
              <strong>固定枚举</strong>
              <span>工作 / 学业 / 感情 / 家庭 / 财务 / 健康 / 人际 / 出行。</span>
            </div>
            <div class="info-item">
              <strong>宁缺毋滥</strong>
              <span>一句话命中多个主题或无法归类时留空，不做语义猜测。</span>
            </div>
            <div class="info-item">
              <strong>只记方向</strong>
              <span>不保存你问的原话，只保留主题与次数。</span>
            </div>
            <div class="info-item">
              <strong>窗口</strong>
              <span>最近 200 条 / 180 天；只影响注入上下文，不删除统计。</span>
            </div>
          </v-card-text>
        </v-card>
      </v-col>
    </v-row>
  </div>
</template>

<style scoped>
.topic-list { display: flex; flex-direction: column; gap: 16px; padding: 4px 0 2px; }
.topic-item { display: flex; align-items: flex-start; gap: 13px; }
.topic-rank {
  width: 30px; flex: 0 0 auto;
  color: var(--fm-rose);
  font-family: "Noto Serif SC", "Songti SC", Georgia, serif;
  font-size: 18px; font-weight: 700; line-height: 1.2;
  text-align: center;
  opacity: 0.8;
}
.topic-main { flex: 1; min-width: 0; }
.topic-head { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; margin-bottom: 7px; }
.topic-name { color: var(--fm-strong); font-size: 13.5px; font-weight: 700; }
.topic-count { color: var(--fm-rose-deep); font-size: 12px; font-weight: 700; }
.topic-time { margin-top: 5px; color: var(--fm-faint); font-size: 10.5px; }
.info-card :deep(.v-card-text) { padding-top: 4px; }
.info-item {
  display: flex; flex-direction: column; gap: 2px;
  padding: 10px 0; border-bottom: 1px dashed var(--fm-line);
  font-size: 12px;
}
.info-item:last-child { border-bottom: 0; }
.info-item strong { color: var(--fm-strong); font-size: 12px; font-weight: 700; }
.info-item span { color: var(--fm-muted); line-height: 1.65; }
</style>
