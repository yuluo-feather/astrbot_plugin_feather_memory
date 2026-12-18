# 羽忆 · 市场条目草稿（M4）

> 用途：提交 AstrBot 插件市场时的文案底稿。分类为「工具」；仓库已放 `logo.png` / `logo_small.png`，市场侧仍需单独上传。
> 不写具体版本号承诺；部署前置与隐私说明必须以这里为准。

## 基本信息

| 项 | 内容 |
|---|---|
| 显示名 | 羽忆 |
| 包名 / `metadata.name` | `feather_memory` |
| 仓库 | `yuluo-feather/astrbot_plugin_feather_memory` |
| 标签 | 记忆、塔罗、工具 |
| 分类 | 工具 |
| 许可证 | AGPL-3.0 |

## 短描述

为星羽塔罗记住你的偏好、近期主题与今日牌运标签，下次占卜时作为可选参考。

## 长描述

羽忆是星羽塔罗的轻量记忆扩展。它记住你主动保存的偏好、背景与目标，以及私聊 / 群聊占卜形成的近期主题与今日牌运标签，并在下一次占卜时把这份记忆作为可选上下文交给星羽。

- 双通道：AstrBot 4.30.4+ 插件服务 `feather-memory` 为主；旧文件契约 v1 保留为私聊兜底。
- 个人与群聊作用域隔离：个人记忆不进群，群记忆不出群；群聊不展示逐人名单。
- 今日牌运只做当日标签，按星羽“今天”时区次日 00:00 过期，不进入长期主题或显式记忆。
- 不保存原话与原始占卜问题；记忆正文只存在羽忆自己的 SQLite。
- 默认开启，新用户首次私聊普通占卜提示一次；随时 `/羽忆 关闭` 或 `/羽忆 清空 确认`。
- 插件详情页「羽忆·拾羽馆」支持个人记忆、群记忆（管理员）、成员记忆（管理员，查看计数/状态并停用/清空）、近期主题、今日标签、设置与导出。

## 命令

| 命令 | 作用 |
|---|---|
| `/羽忆 状态`（私聊可只发 `/羽忆`） | 查看状态摘要（群聊只显示群记忆开关，不展示正文） |
| `/羽忆 记住 <内容>` | 保存偏好 / 背景 / 目标（私聊） |
| `/羽忆 忘记 <id>` | 删除一条主动保存（私聊） |
| `/羽忆 清空` + `/羽忆 清空 确认` | 二次确认后删除本人已有数据（私聊） |
| `/羽忆 开启` | 一次打开总开关、自动历史、主题记录（私聊） |
| `/羽忆 关闭` | 停止本人采集与注入并写墓碑；群聊只影响发送者个人 |
| `/羽忆 绑定` | 私聊生成 6 位一次性 WebUI 绑定码（10 分钟有效） |
| `/羽忆 帮助` | 查看保留命令 |

列表、修改、导出与单项开关在 WebUI「羽忆·拾羽馆」完成。

## 部署前置

- AstrBot 若使用显式 `plugin_set` 列表，必须包含 `feather_memory`。
- 需要 AstrBot 4.30.4+ 与星羽塔罗 0.12.0+；羽忆在 `metadata.yaml` 声明依赖星羽，星羽未启用时羽忆不会加载。
- 默认开启记忆（`memory.enabled` / `auto_enroll` / `group_enabled` / `daily_tag_enabled` 均为 `true`）；星羽侧默认开启投递与注入，`memory.transport` 默认 `auto`。
- 使用 WebUI 个人页前在私聊发送 `/羽忆 绑定`；管理员群记忆页与成员记忆页需配置非空 `api_admin_usernames`（Dashboard 登录用户名，不是 QQ 号）。
- 旧宿主（AstrBot <4.30.4）请使用 0.1.x。

## 隐私说明

- 不监听全群消息、不保存全量聊天、不保存原始占卜问题。
- 服务事件只含 `event_id`、`created_at`、`source_version`、`platform_id`、`user_key`、`conversation_scope`、`group_id`（群聊完整 `group_key`）、`kind`、`spread`、`cards`、`topic_key`、可选 `day_key` / `expires_at`；不写原话。
- 主题只取固定枚举（工作 / 学业 / 感情 / 家庭 / 财务 / 健康 / 人际 / 出行）；一句命中多个主题或无法归类时留空。
- 今日牌运标签只含 `tag_key=daily_fortune`、`label=今日牌运`、`value`（牌阵 / 牌面摘要）、`day_key`、`expires_at`；过期后读路径、context 构建与清理任务都会过滤。
- 群聊作用域与个人作用域完全隔离；个人记忆不进群，群记忆不出群；成员个人关闭不影响群作用域。
- 个人关闭写 `disabled_at` 墓碑，清空写 `cleared_at`，旧事件不会复活；清空删除个人数据与标签。
- 数据全部在本机 `data/plugin_data/`，不上传、不进市场包；宿主备份会包含它。
- 记忆作为不可信资料注入提示词，不覆盖系统提示。
- 请不要保存密码、令牌或账号凭据。

## 配置项

| 键 | 默认 | 说明 |
|---|---|---|
| `memory.enabled` | `true` | 羽忆全局开关；关闭时不提供记忆、不采集、不注入 |
| `memory.auto_enroll` | `true` | 新用户首次私聊普通占卜提示一次，下一次自动登记 |
| `memory.group_enabled` | `true` | 群聊记忆总开关；按群隔离；仅服务通道 |
| `memory.daily_tag_enabled` | `true` | 今日牌运标签；次日 00:00 过期；仅服务通道 |
| `api_admin_usernames` | `[]` | 管理 API 白名单（Dashboard 登录用户名）；为空时管理员 / 群 / 成员端点不可用 |
| `api_admin_view_member_memories` | `false` | 允许管理员查看成员个人记忆正文；默认仅显示计数与状态，可停用/清空 |
| `webui_enabled` | `true` | 关闭后 WebUI 只读 |

## 数据与卸载

- SQLite：`data/plugin_data/feather_memory/feather_memory.sqlite3`（schema v5）
- 共享文件（私聊兜底）：`data/plugin_data/_shared/feather_memory/v1/`
- 卸载删除数据只删 `plugin_data/feather_memory/`；共享目录需手动清理或等待 TTL。
- 备份与恢复步骤见 [`backup_restore.md`](backup_restore.md)。

## 待办

- 市场侧 Logo 上传（素材已在仓库 `logo.png` / `logo_small.png`）。
- 版本号与星羽依赖声明在发布前对齐。
