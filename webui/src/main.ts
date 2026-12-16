import { createApp } from "vue";
import { createVuetify } from "vuetify";
import * as components from "vuetify/components";
import * as directives from "vuetify/directives";
import "vuetify/styles";
import "./styles.css";
import App from "./App.vue";
import router from "./router";
import { isDark, onContextChange, waitReady } from "./api/bridge";

const vuetify = createVuetify({
  components,
  directives,
  theme: {
    defaultTheme: isDark() ? "dark" : "light",
    themes: {
      light: {
        dark: false,
        colors: {
          primary: "#a65e83",
          secondary: "#6d5777",
          success: "#58826b",
          info: "#5d789a",
          warning: "#b98d57",
          error: "#b25463",
          background: "#fbf6f3",
          surface: "#fffdfb",
        },
      },
      dark: {
        dark: true,
        colors: {
          primary: "#dfa3c0",
          secondary: "#c2b0dc",
          success: "#9cc7ae",
          info: "#9db4d3",
          warning: "#d8b47f",
          error: "#dd93a1",
          background: "#1f1a23",
          surface: "#2c2532",
          "on-primary": "#2a1c25",
        },
      },
    },
  },
});

onContextChange((context) => {
  vuetify.theme.global.name.value = context.isDark ? "dark" : "light";
});

async function boot(): Promise<void> {
  try {
    await waitReady();
  } catch {
    // 页面仍会渲染；API 调用会给出“从 AstrBot 打开”的提示。
  }
  createApp(App).use(router).use(vuetify).mount("#app");
}

void boot();
