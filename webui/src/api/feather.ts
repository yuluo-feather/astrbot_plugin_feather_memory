import { apiGet, apiPost } from "./bridge";

export interface Capabilities {
  webui: number;
  webui_enabled: boolean;
  admin: boolean;
  admin_configured: boolean;
  view_member_memories: boolean;
  bound: boolean;
  csrf_required: boolean;
  nonce_required: string[];
}

export interface TagItem {
  tag_key: string;
  label: string;
  value: string;
  day_key: string;
  expires_at: string;
}

export interface MemoryItem {
  id: number;
  category: string;
  category_label: string;
  content: string;
  updated_at: string;
  created_at?: string;
}

export interface TopicItem {
  topic: string;
  count: number;
  last_at: string;
}

export interface BindingStatus {
  bound: boolean;
  bound_at?: string;
  scope_key?: string;
}

export interface GroupItem {
  group_key: string;
  enabled: boolean;
  cleared_at: string;
  updated_at: string;
  memories: number;
  topics: number;
  tags: number;
  last_reading_at: string | null;
}

export interface MemberItem {
  user_key: string;
  enabled: boolean;
  auto_history: boolean;
  store_topic: boolean;
  memories: number;
  topics: number;
  tags: number;
  last_reading_at: string | null;
  created_at: string;
  updated_at: string;
  cleared_at: string;
  disabled_at: string;
}

let csrfToken = "";

export async function ensureCsrf(force = false): Promise<string> {
  if (!csrfToken || force) {
    const payload = (await apiGet("v1/ui/csrf")) as { csrf_token: string };
    csrfToken = payload.csrf_token;
  }
  return csrfToken;
}

async function write(
  endpoint: string,
  body: Record<string, unknown> = {},
): Promise<unknown> {
  try {
    return await apiPost(endpoint, { ...body, csrf_token: await ensureCsrf() });
  } catch (error) {
    if (String(error).includes("csrf")) {
      return await apiPost(endpoint, { ...body, csrf_token: await ensureCsrf(true) });
    }
    throw error;
  }
}

export async function requestNonce(action: string, target: string): Promise<string> {
  const payload = (await write("v1/ui/nonce", { action, target })) as { nonce: string };
  return payload.nonce;
}

export const api = {
  capabilities: () => apiGet("v1/webui/capabilities") as Promise<Capabilities>,
  overview: () => apiGet("v1/overview") as Promise<Record<string, any>>,
  bindingStatus: () => apiGet("v1/webui/binding") as Promise<BindingStatus>,
  bind: (code: string) => write("v1/webui/binding", { code }) as Promise<BindingStatus>,
  unbind: () => write("v1/webui/binding/unbind") as Promise<BindingStatus>,
  memories: () =>
    apiGet("v1/me/memories") as Promise<{ items: MemoryItem[]; total: number }>,
  memory: (id: number) => apiGet(`v1/me/memories/${id}`) as Promise<MemoryItem>,
  updateMemory: (id: number, content: string) =>
    write(`v1/me/memories/${id}/update`, { content }) as Promise<{
      memory: MemoryItem;
      truncated: boolean;
    }>,
  deleteMemory: async (id: number) => {
    const nonce = await requestNonce("me.memory.delete", String(id));
    return write(`v1/me/memories/${id}/delete`, { nonce }) as Promise<{
      id: number;
      deleted: boolean;
    }>;
  },
  topics: () => apiGet("v1/me/topics") as Promise<{ items: TopicItem[] }>,
  tags: () => apiGet("v1/me/tags") as Promise<{ items: TagItem[] }>,
  updateSettings: (body: { auto_history?: boolean; store_topic?: boolean }) =>
    write("v1/me/settings", body) as Promise<Record<string, unknown>>,
  exportData: () => apiGet("v1/me/export") as Promise<Record<string, any>>,
  adminGroups: () =>
    apiGet("v1/admin/groups") as Promise<{ items: GroupItem[] }>,
  adminGroupMemories: (key: string) =>
    // 插件页桥接层会逐段 encodeURIComponent，这里传原始 key 以免二次编码。
    apiGet(`v1/admin/groups/${key}/memories`) as Promise<{
      items: MemoryItem[];
    }>,
  adminGroupTopics: (key: string) =>
    apiGet(`v1/admin/groups/${key}/topics`) as Promise<{
      items: TopicItem[];
    }>,
  adminGroupTags: (key: string) =>
    apiGet(`v1/admin/groups/${key}/tags`) as Promise<{
      items: TagItem[];
    }>,
  adminGroupSettings: (key: string, enabled: boolean) =>
    write(`v1/admin/groups/${key}/settings`, {
      enabled,
    }) as Promise<Record<string, unknown>>,
  adminGroupClear: async (key: string) => {
    const nonce = await requestNonce("admin.group.clear", key);
    return write(`v1/admin/groups/${key}/clear`, {
      nonce,
    }) as Promise<Record<string, unknown>>;
  },
  adminMembers: () =>
    apiGet("v1/admin/members") as Promise<{ items: MemberItem[] }>,
  adminMemberMemories: (key: string) =>
    apiGet(`v1/admin/members/${key}/memories`) as Promise<{ items: MemoryItem[] }>,
  adminMemberTopics: (key: string) =>
    apiGet(`v1/admin/members/${key}/topics`) as Promise<{ items: TopicItem[] }>,
  adminMemberTags: (key: string) =>
    apiGet(`v1/admin/members/${key}/tags`) as Promise<{ items: TagItem[] }>,
  adminMemberDisable: async (key: string) => {
    const nonce = await requestNonce("admin.member.disable", key);
    return write(`v1/admin/members/${key}/disable`, {
      nonce,
    }) as Promise<Record<string, unknown>>;
  },
  adminMemberClear: async (key: string) => {
    const nonce = await requestNonce("admin.member.clear", key);
    return write(`v1/admin/members/${key}/clear`, {
      nonce,
    }) as Promise<Record<string, unknown>>;
  },
};
