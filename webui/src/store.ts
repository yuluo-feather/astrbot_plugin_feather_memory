import { reactive } from "vue";
import { api, Capabilities } from "./api/feather";

export const state = reactive({
  capabilities: null as Capabilities | null,
  error: "",
  loaded: false,
});

export const toast = reactive({
  show: false,
  text: "",
  color: "primary",
  timer: 0 as ReturnType<typeof setTimeout> | 0,
});

export function notify(text: string, color = "primary"): void {
  toast.text = text;
  toast.color = color;
  toast.show = true;
  if (toast.timer) clearTimeout(toast.timer);
  toast.timer = setTimeout(() => {
    toast.show = false;
    toast.timer = 0;
  }, 2800);
}

export async function loadBase(): Promise<void> {
  state.error = "";
  try {
    state.capabilities = await api.capabilities();
  } catch (error) {
    state.error = String(error);
  }
  state.loaded = true;
}
