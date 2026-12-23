<p align="center">
  <img src="https://raw.githubusercontent.com/yuluo-feather/astrbot_plugin_feather_memory/main/logo_small.png" width="110" height="110" align="middle"/> <font size="6"><b>Feather Memory 🪶</b></font>
</p>

<p align="center">
  "The things you let slip — I'll keep them." — Yuluo
</p>

<p align="center">
  <a href="https://github.com/yuluo-feather/astrbot_plugin_feather_memory/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-AGPL%20v3-ffb3d9" alt="License: AGPL v3"/></a>
  <a href="https://astrbot.app"><img src="https://img.shields.io/badge/AstrBot-Plugin-ff9ecb" alt="AstrBot Plugin"/></a>
  <img src="https://img.shields.io/badge/version-v0.2.3-f8a5c2" alt="v0.2.3"/>
</p>

<p align="center">🪶 ✨ 🌸 💫 📝</p>

> [简体中文](https://github.com/yuluo-feather/astrbot_plugin_feather_memory/blob/main/README.md) | [English](https://github.com/yuluo-feather/astrbot_plugin_feather_memory/blob/main/README.en.md)

---

## 🌸 Features

- 📝 **Explicit memory**: `/羽忆 记住 偏好 温柔一点` saves a preference, background or goal of up to 160 characters.
- 🧠 **Recent topics**: private normal readings are aggregated by a fixed topic enum; raw questions are never stored.
- 👥 **Group memory**: group readings go into an isolated group scope (`platform_id:escaped_group_id`); personal memory never enters groups and group memory never leaves its group. Personal `/羽忆 关闭` does not change group scope.
- 🏷️ **Daily fortune tag**: daily fortunes become a "今日牌运" tag that expires at the next 00:00 in Star Feather's "today" timezone; it never enters long-term topics or explicit memories.
- ✨ **Enabled by default**: `memory.enabled`, `memory.auto_enroll`, `memory.group_enabled` and `memory.daily_tag_enabled` default to `true`. A new user gets one notice on the first eligible private reading and is enrolled on the next one.
- 🖥️ **Console**: the plugin page "羽忆·拾羽馆" has Overview, My Memories, Group Memory (admin only), Member Memory (admin only), Recent Topics, Settings & Privacy and Export — seven pages. Bind with a one-time `/羽忆 绑定` code. Administrators can review member personal-scope counts and status, and disable or clear them.
- 🔁 **Revocable**: `/羽忆 关闭` stops recording and writes a tombstone; `/羽忆 清空 确认` deletes personal data.
- 🧩 **Dual channel**: AstrBot 4.30.4+ uses the `feather-memory` plugin service as the primary channel; the v1 file contract (`_shared/feather_memory/v1`) remains as the private personal-memory fallback.
- 🔐 **Privacy**: no raw questions; memory bodies only in local SQLite; logs never contain content; group memory and daily tags work only over the service channel.

## 🃏 Commands

> Save, forget, clear, enable and bind are private-chat only. In group chats only `/羽忆 状态`, `/羽忆 关闭` (no arguments) and `/羽忆 帮助` are accepted; no memory content is shown there.

| Feature | Command | Description |
|---------|---------|-------------|
| 📊 Status | `/羽忆 状态` (`/羽忆` alone in private chats) | Summary of global switch, lease, auth and context; in groups only group switch and counts |
| ✍️ Remember | `/羽忆 记住 <content>` | Save a preference / background / goal |
| 🗑️ Forget | `/羽忆 忘记 <id>` | Delete one explicit memory (ids visible in the WebUI) |
| 🧹 Clear | `/羽忆 清空`, then `/羽忆 清空 确认` | Two-step confirmation within 60 s; deletes personal data |
| 🔛 Enable | `/羽忆 开启` | Turn on master switch, auto history and topic recording |
| 🔒 Disable | `/羽忆 关闭` | Stop personal recording/injection and write a tombstone; in groups affects only the sender |
| 🔗 Bind | `/羽忆 绑定` | Generate a 6-digit one-time WebUI binding code (10 minutes) |
| ❓ Help | `/羽忆 帮助` | List retained commands |

List, edit, export and single switches have moved to the WebUI console.

## ⚙️ How It Works

1. After a successful normal / single / daily reading, Star Feather calls `submit_reading` on the `feather-memory` service.
2. Feather Memory validates identity, scope, switches, clear/disable cutoffs and event fields, writes idempotently to SQLite, and keeps private `lease/auth/context` files up to date.
3. Before the next reading, Star Feather calls `read_context`:
   - private: explicit memories + personal topics + unexpired daily tag (≤600 chars / ≤5 items);
   - group: only the group's topics and group daily tag;
   - the daily tag is filtered at read time by `now < expires_at` and is never persisted into the context file.
4. If the service is unavailable, that call behaves as "no memory"; in `auto` mode, the file fallback v1 is used only when the service cannot be probed and only for private `spread|single`.

## 🎛️ Configuration

| Key | Type | Default | Description |
|-----|------|---------|-------------|
| `memory.enabled` | bool | `true` | Master switch. Reload after changing. |
| `memory.auto_enroll` | bool | `true` | One-time notice on the first eligible private reading; enroll on the next. |
| `memory.group_enabled` | bool | `true` | Group memory master switch; service channel only. |
| `memory.daily_tag_enabled` | bool | `true` | Daily fortune tag; expires at next local 00:00; service channel only. |
| `context.min_topic_count` | int | `1` | Minimum occurrences for a topic to enter context. |
| `reply.flavor` | bool | `true` | Add a "本羽" flavor line to successful replies. |
| `api_admin_usernames` | list | `[]` | Admin API whitelist (Dashboard usernames, not QQ IDs); empty keeps admin/group/member endpoints fail-closed. |
| `api_admin_view_member_memories` | bool | `false` | Allow admins to view member personal memory contents; when false the Member Memory page shows counts and status only, with disable/clear actions. |
| `webui_enabled` | bool | `true` | When false, WebUI write endpoints return 403 (read-only). |

Star Feather (`>=0.12.0,<1`) defaults work out of the box: `memory.feed_enabled`, `memory.context_enabled`, `memory.group_enabled`, `memory.daily_tag_enabled` default to `true`, and `memory.transport` defaults to `auto`.

## 📦 Installation & Deployment

> ⚠️ **Requirements**: Python 3.12+, AstrBot **4.30.4 or later (<5)**, and **Star Feather Tarot 0.12.0 or later (<1)**. Use 0.1.x on older hosts.

1. Install and enable Star Feather Tarot 0.12.0+ first, then Feather Memory 0.2.3 (Feather Memory depends on Star Feather and will not load if Star Feather is disabled).
2. If an explicit `plugin_set` is used, it must include `feather_memory`.
3. Memory is on by default. Send `/羽忆 绑定` in private chat and enter the code in the "羽忆·拾羽馆" plugin page.
4. Administrators should set `api_admin_usernames` to their Dashboard username to use the Group Memory and Member Memory pages; group memory is isolated by `platform:escaped_group_id`, and member memory lists personal-scope counts/status with disable and clear actions (contents are hidden by default until `api_admin_view_member_memories` is enabled).

**Dependencies**: no third-party Python runtime dependencies; standard library and AstrBot host APIs only. Frontend source lives in `webui/`, built assets in `views/feather-memory/`.

## 🔐 What Is Stored

- **Stored**: explicit short memories; spread/card/topic enum for personal and group readings; daily fortune tag (spread/card summary).
- **Not stored**: raw questions, chat transcripts, full chat logs, credentials.
- Events contain only `event_id`, `created_at`, `source_version`, `platform_id`, `user_key`, `conversation_scope`, `group_id` (full group key for groups), `kind`, `spread`, `cards`, `topic_key` and optional `day_key` / `expires_at`; the service channel writes no event files.
- Group and personal scopes are fully isolated; a member's `/羽忆 关闭` affects only their personal memory.
- Daily tags have five fields: `tag_key=daily_fortune`, `label=今日牌运`, `value`, `day_key`, `expires_at`; `expires_at` must parse, be after the event time and within 48 hours.
- Logs never record memory content or raw questions; WebUI error messages contain no content.
- Clear deletes personal memories, readings and tags and writes `cleared_at`; disable writes a `disabled_at` tombstone so old events never revive.
- Admins can review member personal-scope counts and status on the Member Memory page and disable or clear them; contents stay hidden unless `api_admin_view_member_memories` is explicitly enabled.

## 🤍 Technical Details

- **Layers**: `main.py` only wires registration and commands; `adapters/` is the only business layer importing `astrbot` (service adapter/WebUI/host/SQLite/file contract); the root `service_protocol.py` is the sole exception required for host contract discovery (`@service_contract` and type declarations only); `app/` and `core/` are pure Python.
- **Service contract**: `contract/feather-memory/__init__.pyi` type stub; `adapters/memory_service.py` declares `@service_contract("feather-memory")` and provides it during `initialize()`; four async methods: `get_service_state`, `get_user_state`, `submit_reading`, `read_context`.
- **Storage**: SQLite WAL, schema v5: `users`, `group_scopes`, `memories`, `readings`, `suppressed_topics`, `memory_tags`, `webui_identity_bindings`, `webui_binding_codes`, `meta`; scoped tables carry `scope_type+scope_key`; v3 data migrates as `private`, v4 databases drop the retired `exports` table; WebUI export produces JSON in the browser only and writes no server files.
- **WebUI security**: Dashboard login + identity binding + 5-minute CSRF token; dangerous operations (personal delete, group clear, member clear) need a one-time nonce; admin/group/member endpoints require a non-empty `api_admin_usernames` whitelist, and member content viewing additionally requires `api_admin_view_member_memories`; `webui_enabled=false` disables writes immediately.
- **File fallback**: the four v1 objects remain frozen; the service path keeps private files updated; group memory and daily tags never fall back to files.
- **Tests**: `python -m ruff check .`, `python -m mypy .`, `python -m pytest`; frontend `cd webui && npm run typecheck && npm run build`.

## 📜 Changelog

#### v0.2.3

- Added the admin "Member Memories" page: view member personal scope counts and status, and disable or clear them; viewing member memory content requires enabling the new `api_admin_view_member_memories` option (off by default).
- Fixed some group keys being double-encoded in the admin group memory page, which prevented those groups from opening.
- Export now produces JSON in the browser only and no longer writes server files; the retired export table is removed automatically on upgrade.
- Fixed several reliability and security issues: rollback when binding fails, a Windows race on first lock-file creation, and action validation for one-time WebUI confirmations.

#### v0.2.2

- Fixed the WebUI "Unbind" button doing nothing: it now uses an in-page confirmation dialog compatible with the plugin-page iframe sandbox.
- Fixed "Copy JSON" on the WebUI export page in sandboxed environments: added an `execCommand` fallback and delayed releasing the download URL.
- Added structure tests banning browser APIs that the plugin-page sandbox blocks.

#### v0.2.1

- Logs now go through the host `astrbot.api.logger`; runtime code no longer depends on the standard library `logging` module.
- Added a structure test preventing runtime code from importing standard library `logging` again.

#### v0.2.0

- `feather-memory` plugin service primary channel + v1 file fallback for private personal memory; enabled by default with one-time notice then auto-enrollment.
- Group scope, daily fortune tags, SQLite schema v4.
- Slimmed command surface; Feather Memory console WebUI (six pages), binding codes, CSRF/nonce, admin group page.
- Requires Star Feather `>=0.12.0,<1`, AstrBot `>=4.30.4,<5`.

#### v0.1.0

- First release: contract v1, lease/auth/event/context, explicit memories and recent topics, default enrollment and tombstones, export, cross-platform file locks.

## 🌙 Notes

- Feather Memory depends on Star Feather; it will not load standalone. Use 0.1.x on AstrBot <4.30.4.
- Memory is reference material, not a command.
- Never store passwords, tokens or credentials with `/羽忆 记住`.
- Disabling/uninstalling Feather Memory revokes its service; Star Feather treats it as no memory. Data remains in `plugin_data` until cleared or removed during uninstall.

## ⭐ Support & Thanks

Thanks for using Feather Memory. Please report issues on GitHub Issues.

The "拾羽馆" console page skeleton and WebUI security model (binding codes, CSRF, one-time nonces, admin whitelist) are adapted from the same author's unreleased Weave Memory plugin under its AGPL-3.0 license; Feather Memory keeps only the trimmed implementation needed for its scope. Plugin layout follows the [AstrBot plugin development guide](https://docs.astrbot.app/dev/star/plugin-new.html).
