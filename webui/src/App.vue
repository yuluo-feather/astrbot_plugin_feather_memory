<script setup lang="ts">
import { computed, onMounted } from "vue";
import { useRoute } from "vue-router";
import { useDisplay } from "vuetify";
import AppIcon from "./components/AppIcon.vue";
import { routes } from "./router";
import { loadBase, state, toast } from "./store";

const route = useRoute();
const { smAndDown } = useDisplay();
const navItems = routes.filter((item) => item.meta);
const pageTitle = computed(() => String(route.meta.title ?? "拾羽馆"));
const pageHint = computed(() => String(route.meta.hint ?? ""));

async function refresh(): Promise<void> {
  await loadBase();
}

onMounted(refresh);
</script>

<template>
  <v-app>
    <v-navigation-drawer
      permanent
      width="248"
      :rail="smAndDown"
      :rail-width="78"
      class="fm-drawer"
    >
      <div class="brand-block">
        <div class="brand-mark">
          <AppIcon name="feather" :size="23" />
          <i aria-hidden="true"></i>
        </div>
        <div v-if="!smAndDown" class="brand-copy">
          <div class="brand-name">羽忆 <span>拾羽馆</span></div>
          <div class="brand-caption">把愿意留下的，轻轻收好</div>
        </div>
      </div>

      <div v-if="!smAndDown" class="nav-caption">馆内陈列</div>
      <v-list nav class="fm-nav">
        <v-list-item
          v-for="item in navItems"
          :key="item.path"
          :to="item.path"
          :aria-label="String(item.meta?.title)"
          rounded="xl"
          class="fm-nav-item"
        >
          <template #prepend>
            <span class="nav-symbol">
              <AppIcon :name="String(item.meta?.icon)" :size="18" />
            </span>
          </template>
          <v-list-item-title>{{ item.meta?.title }}</v-list-item-title>
          <v-list-item-subtitle v-if="!smAndDown">{{ item.meta?.hint }}</v-list-item-subtitle>
        </v-list-item>
      </v-list>

      <div v-if="!smAndDown" class="drawer-foot">
        <div class="foot-card">
          <span class="foot-icon"><AppIcon name="shield" :size="17" /></span>
          <div>
            <div class="foot-title">只留在本机</div>
            <div class="foot-text">不保存原话，正文只进羽忆自己的 SQLite。</div>
          </div>
        </div>
        <div class="drawer-version">FEATHER MEMORY · 0.2</div>
      </div>
    </v-navigation-drawer>

    <v-app-bar flat class="fm-topbar">
      <div class="topbar-copy">
        <div class="topbar-eyebrow">羽忆 · 拾羽馆</div>
        <div class="topbar-title-row">
          <span class="topbar-title">{{ pageTitle }}</span>
          <span v-if="pageHint" class="topbar-hint">{{ pageHint }}</span>
        </div>
      </div>
      <v-spacer />
      <div v-if="state.capabilities" class="topbar-status">
        <v-chip
          size="small"
          variant="tonal"
          :color="state.capabilities.bound ? 'success' : undefined"
          class="status-chip"
        >
          <span v-if="state.capabilities.bound" class="status-dot" aria-hidden="true"></span>
          {{ state.capabilities.bound ? "已绑定" : "未绑定" }}
        </v-chip>
        <v-chip
          v-if="state.capabilities.admin"
          size="small"
          variant="tonal"
          color="primary"
          class="status-chip"
        >
          管理员
        </v-chip>
      </div>
      <v-btn class="refresh-button ml-3" variant="tonal" @click="refresh">
        <AppIcon name="refresh" :size="16" />
        <span class="ml-1">刷新</span>
      </v-btn>
    </v-app-bar>

    <v-main class="fm-main">
      <v-container fluid class="fm-content">
        <v-alert
          v-if="state.error"
          type="error"
          variant="tonal"
          rounded="xl"
          class="mb-5"
          :text="state.error"
        />
        <v-alert
          v-if="state.capabilities && !state.capabilities.webui_enabled"
          type="info"
          variant="tonal"
          rounded="xl"
          class="mb-5"
          text="写操作已关闭（webui_enabled=false），当前为只读浏览。"
        />
        <router-view />
      </v-container>
    </v-main>

    <v-snackbar
      v-model="toast.show"
      :color="toast.color"
      timeout="2800"
      location="bottom right"
      rounded="pill"
    >
      {{ toast.text }}
    </v-snackbar>
  </v-app>
</template>
