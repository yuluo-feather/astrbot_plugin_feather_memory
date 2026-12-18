import { createRouter, createWebHashHistory } from "vue-router";
import Overview from "./views/Overview.vue";
import Memories from "./views/Memories.vue";
import Groups from "./views/Groups.vue";
import Members from "./views/Members.vue";
import Topics from "./views/Topics.vue";
import Settings from "./views/Settings.vue";
import Export from "./views/Export.vue";

export const routes = [
  { path: "/", redirect: "/overview" },
  { path: "/overview", component: Overview, meta: { title: "总览", icon: "spark", hint: "拾羽馆的今日状态" } },
  { path: "/memories", component: Memories, meta: { title: "我的记忆", icon: "book", hint: "被你允许留下的片段" } },
  { path: "/groups", component: Groups, meta: { title: "群记忆", icon: "users", hint: "按群隔离的共享记忆" } },
  { path: "/members", component: Members, meta: { title: "成员记忆", icon: "heart", hint: "成员个人作用域的治理" } },
  { path: "/topics", component: Topics, meta: { title: "近期主题", icon: "clock", hint: "占卜沉淀出的关注方向" } },
  { path: "/settings", component: Settings, meta: { title: "设置与隐私", icon: "sliders", hint: "开关与边界" } },
  { path: "/export", component: Export, meta: { title: "导出", icon: "download", hint: "带走属于你的那一份" } },
];

export default createRouter({
  history: createWebHashHistory(),
  routes,
});
