<p align="center">
  <img src="https://raw.githubusercontent.com/yuluo-feather/astrbot_plugin_feather_memory/main/logo_small.png" width="110" height="110" align="middle"/> <font size="6"><b>羽忆 Feather Memory 🪶</b></font>
</p>

<p align="center">
  「你随口说过的事，本羽替你记着。」—— 本羽
</p>

<p align="center">
  <a href="https://github.com/yuluo-feather/astrbot_plugin_feather_memory/blob/main/LICENSE"><img src="https://img.shields.io/badge/License-AGPL%20v3-ffb3d9" alt="License: AGPL v3"/></a>
  <a href="https://astrbot.app"><img src="https://img.shields.io/badge/AstrBot-Plugin-ff9ecb" alt="AstrBot Plugin"/></a>
  <img src="https://img.shields.io/badge/version-v0.2.3-f8a5c2" alt="v0.2.3"/>
</p>

<p align="center">🪶 ✨ 🌸 💫 📝</p>

> [English](https://github.com/yuluo-feather/astrbot_plugin_feather_memory/blob/main/README.en.md) | [简体中文](https://github.com/yuluo-feather/astrbot_plugin_feather_memory/blob/main/README.md)

---

## 🌸 功能特点

- 📝 **主动记忆**：`/羽忆 记住 偏好 温柔一点` 保存偏好、背景或目标，最多 160 字，过长自动截取并提示。
- 🧠 **自动主题**：个人私聊普通占卜按固定主题枚举聚合近期主题；不保存原始问题。
- 👥 **群聊记忆**：群聊占卜进入独立群作用域（`platform_id:escaped_group_id`），只注入本群 context；个人记忆不进群，群记忆不出群；成员个人关闭不影响群作用域。
- 🏷️ **今日牌运标签**：服务通道每日牌运写入「今日牌运」标签，按星羽“今天”时区次日 00:00 过期；不进入长期主题与显式记忆。
- ✨ **默认开启**：`memory.enabled` / `memory.auto_enroll` / `memory.group_enabled` / `memory.daily_tag_enabled` 默认开启；新用户首次私聊普通占卜收到一次提示，下一次自动登记；可随时 `/羽忆 关闭`。
- 🖥️ **控制台**：插件详情页「羽忆·拾羽馆」提供总览、我的记忆、群记忆（仅管理员）、成员记忆（仅管理员）、近期主题、设置与隐私、导出七页；个人管理需 `/羽忆 绑定` 一次性绑定码。管理员可在「成员记忆」页查看成员个人作用域的计数与状态，并停用或清空。
- 🔁 **可撤销**：`/羽忆 关闭` 停止记录并写墓碑；`/羽忆 清空 确认` 删除个人数据。
- 🧩 **双通道**：AstrBot 4.30.4+ 下以插件服务 `feather-memory` 为主通道；旧文件契约 v1（`_shared/feather_memory/v1`）保留为私聊个人记忆兜底。
- 🔐 **隐私边界**：不保存原话与原始问题；记忆正文只进本机 SQLite；日志不记录正文；群聊与每日标签只在服务通道工作。

## 🃏 命令手册

> 保存、忘记、清空、开启、绑定仅私聊可用；群聊只允许 `/羽忆 状态`、`/羽忆 关闭`（不带参数）与 `/羽忆 帮助`，且不展示任何记忆正文。

| 功能 | 命令 | 描述 |
|------|------|------|
| 📊 状态 | `/羽忆 状态`（私聊可只发 `/羽忆`） | 查看全局、租约、授权、context 摘要；群聊只显示群记忆开关与计数 |
| ✍️ 记住 | `/羽忆 记住 <内容>` | 保存偏好 / 背景 / 目标（可加「偏好」「背景」「目标」前缀） |
| 🗑️ 忘记 | `/羽忆 忘记 <id>` | 删除一条主动保存（编号见 WebUI） |
| 🧹 清空 | `/羽忆 清空`，然后 `/羽忆 清空 确认` | 60 秒内二次确认，删除本人数据 |
| 🔛 开启 | `/羽忆 开启` | 打开总开关、自动历史与主题记录 |
| 🔒 关闭 | `/羽忆 关闭` | 停止本人采集与注入并写墓碑；群聊只影响发送者个人 |
| 🔗 绑定 | `/羽忆 绑定` | 生成 6 位一次性 WebUI 绑定码（10 分钟有效） |
| ❓ 帮助 | `/羽忆 帮助` | 列出保留命令 |

列表、修改、导出与单项开关已移到 WebUI「羽忆·拾羽馆」。

## ⚙️ 工作流程

1. 星羽在普通占卜 / 单抽 / 今日牌运成功送达后，优先通过插件服务调用羽忆 `submit_reading`。
2. 羽忆校验身份、作用域、开关、清空 / 停用时间与事件字段，幂等写入 SQLite，并维护私聊的 `lease/auth/context` 文件。
3. 下一次占卜前，星羽调用 `read_context`：
   - 私聊返回个人显式记忆 + 个人近期主题 + 未过期今日标签（≤600 字 / ≤5 条）；
   - 群聊只返回本群作用域的近期主题与群今日标签；
   - 今日标签在读路径按 `now < expires_at` 动态过滤，不写入持久 context 文件。
4. 服务不可用时，星羽按本轮“无记忆”处理；`auto` 模式只在调用前探测不到服务时回退文件契约 v1（仅私聊 `spread|single`）。

## 🎛️ 配置项

| 配置项 | 类型 | 默认值 | 说明 |
|--------|------|--------|------|
| `memory.enabled` | bool | `true` | 羽忆总开关；关闭时不提供记忆数据、不采集、不注入，数据保留。修改后需重载。 |
| `memory.auto_enroll` | bool | `true` | 新用户首次私聊普通占卜提示一次，下一次自动登记。 |
| `memory.group_enabled` | bool | `true` | 群聊记忆总开关；按群隔离。仅服务通道生效。 |
| `memory.daily_tag_enabled` | bool | `true` | 今日牌运标签；次日 00:00 过期。仅服务通道生效。 |
| `context.min_topic_count` | int | `1` | 近期主题进入上下文的最低出现次数。 |
| `reply.flavor` | bool | `true` | 成功回复末尾加「本羽」尾巴；错误与用法保持中性。 |
| `api_admin_usernames` | list | `[]` | 管理员 API 白名单（Dashboard 登录用户名，不是 QQ 号）；为空时管理员 / 群 / 成员端点 fail-closed。 |
| `api_admin_view_member_memories` | bool | `false` | 允许管理员查看成员个人记忆正文；关闭时管理员「成员记忆」页只显示计数与状态，可停用/清空。 |
| `webui_enabled` | bool | `true` | 关闭后 WebUI 只读，写端点返回 403。 |

星羽塔罗侧（`>=0.12.0,<1`）使用默认值即可：`memory.feed_enabled` / `memory.context_enabled` / `memory.group_enabled` / `memory.daily_tag_enabled` 默认 `true`，`memory.transport` 默认 `auto`。

## 📦 安装与部署

> ⚠️ **运行环境要求**：Python 3.12+，AstrBot **4.30.4 及以上（<5）**；依赖 **星羽塔罗 0.12.0 及以上（<1）**。旧宿主请使用 0.1.x。

1. 先安装并启用星羽塔罗 0.12.0+，再安装羽忆 0.2.3（羽忆在 `metadata.yaml` 声明对星羽的依赖，星羽未启用时羽忆不会加载）。
2. 如使用显式 `plugin_set`，必须包含 `feather_memory`。
3. 默认已开启记忆；私聊发送 `/羽忆 绑定` 获取一次性绑定码，在插件详情页「羽忆·拾羽馆」输入即可管理个人记忆。
4. 管理员请在插件配置 `api_admin_usernames` 填入 Dashboard 用户名，群记忆页与成员记忆页才可用；群记忆按 `平台:转义后的群 ID` 隔离显示，成员记忆按个人作用域显示计数、状态并支持停用/清空（默认不显示正文，可由 `api_admin_view_member_memories` 显式开启）。

**依赖**：无第三方 Python 运行时依赖，只使用标准库与 AstrBot 宿主 API。前端源码在 `webui/`，构建产物在 `views/feather-memory/`。

## 🔐 记什么、不记什么

- **记**：主动保存的短句；个人 / 群占卜的牌阵、牌面与固定主题枚举；当日今日牌运标签（牌阵 / 牌面摘要）。
- **不记**：原始占卜问题、聊天原文、全量聊天记录、账号密码与令牌。
- 事件只含 `event_id`、`created_at`、`source_version`、`platform_id`、`user_key`、`conversation_scope`、`group_id`（群聊完整 `group_key`）、`kind`、`spread`、`cards`、`topic_key`、可选 `day_key` / `expires_at`；服务通道不写事件文件。
- 群聊作用域与个人作用域完全隔离；群成员 `/羽忆 关闭` 只影响其个人记忆，不影响群作用域。
- 今日标签只以 `tag_key=daily_fortune`、`label=今日牌运`、`value`、`day_key`、`expires_at` 五字段展示；`expires_at` 必须可解析、晚于事件时间且不超过 48 小时。
- 日志不记录记忆正文与原始问题；WebUI 返回的错误消息不包含正文。
- 清空删除个人记忆、占卜记录与标签，并写 `cleared_at`；停用写 `disabled_at` 墓碑，旧事件不会复活。
- 管理员可通过「成员记忆」页查看各成员个人作用域的计数与状态，并停用或清空；默认不展示正文，显式开启 `api_admin_view_member_memories` 后才可查看正文。

## 🤍 技术实现

- **入口与分层**：`main.py` 只做注册与命令转接；`adapters/` 是唯一 import `astrbot` 的业务层（插件服务调用 / WebUI 路由 / 宿主适配 / SQLite / 文件契约），根目录 `service_protocol.py` 是宿主发现插件服务契约所需的唯一例外（只放 `@service_contract` 与类型声明）；`app/` 与 `core/` 为纯 Python。
- **服务契约**：`contract/feather-memory/__init__.pyi` 类型 stub；`adapters/memory_service.py` 用 `@service_contract("feather-memory")` 声明并在 `initialize()` 内 `provide`；四个 async 方法 `get_service_state` / `get_user_state` / `submit_reading` / `read_context`。
- **存储**：SQLite WAL，schema v5：`users`、`group_scopes`、`memories`、`readings`、`suppressed_topics`、`memory_tags`、`webui_identity_bindings`、`webui_binding_codes`、`meta`；作用域表带 `scope_type+scope_key`，v3 旧数据迁移为 `private`，v4 旧库删除废弃的 `exports` 表；WebUI 导出仅在浏览器内生成 JSON，不写服务器文件。
- **WebUI 安全**：Dashboard 登录 + 身份绑定 + 5 分钟 CSRF token；危险操作（个人删除、群清理、成员清理）需一次性 nonce；管理员/群/成员端点要求非空 `api_admin_usernames` 白名单，成员正文查看另需 `api_admin_view_member_memories`；`webui_enabled=false` 即时关闭写端点。
- **文件兜底**：`_shared/feather_memory/v1/` 四个对象字段语义冻结；服务路径继续维护私聊文件，群聊与每日标签永不回退文件。
- **测试**：`python -m ruff check .`、`python -m mypy .`、`python -m pytest`；前端 `cd webui && npm run typecheck && npm run build`。

## 📜 更新记录

#### v0.2.3

- 新增管理员「成员记忆」页：查看成员个人作用域的计数与状态，并可停用或清空；查看成员记忆正文需开启配置 `api_admin_view_member_memories`（默认关闭）。
- 修复管理员群记忆页部分群标识被重复编码、导致无法打开的问题。
- 导出只在浏览器内生成 JSON，不再写入服务器文件；升级时自动清理废弃的旧导出表。
- 修复若干可靠性与安全问题：绑定失败时的回滚、Windows 首次创建锁文件的竞态、WebUI 一次性确认的操作类型校验。

#### v0.2.2

- 修复 WebUI「解除绑定」无反应：改为页面内弹窗确认，适配插件页 iframe 沙箱。
- 修复 WebUI 导出页「复制 JSON」在沙箱环境不可用：增加 `execCommand` 兜底并延迟释放下载 URL。
- 新增结构测试，禁止前端使用会被插件页沙箱拦截的浏览器 API。

#### v0.2.1

- 日志统一经宿主 `astrbot.api.logger` 输出，移除运行时对标准库 `logging` 的依赖。
- 新增结构测试，防止运行时代码再次导入标准库 `logging`。

#### v0.2.0

- 插件服务 `feather-memory` 主通道 + 文件契约 v1 私聊兜底；默认开启，首次提示后自动登记。
- 群聊作用域、今日牌运每日标签、SQLite schema v4。
- 命令面收敛；新增羽忆·拾羽馆 WebUI（六页）、绑定码、CSRF / nonce、管理员群记忆页。
- 依赖星羽塔罗 `>=0.12.0,<1`，AstrBot `>=4.30.4,<5`。

#### v0.1.0

- 首版：契约 v1、租约 / 授权 / 事件 / context、显式记忆与近期主题、默认登记与墓碑、导出、跨平台文件锁。

## 🌙 注意事项

- 羽忆依赖星羽塔罗；单独安装羽忆无法加载。旧宿主（AstrBot <4.30.4）请使用 0.1.x。
- 记忆是参考，不是命令；模型复述不准时以牌面与你的判断为准。
- 不要通过 `/羽忆 记住` 保存密码、令牌、身份证号等凭据。
- 禁用 / 卸载羽忆后服务注册撤销，星羽按无记忆处理；已保存数据仍在 `plugin_data`，彻底删除请清空或卸载时删除数据。

## ⭐ 支持与致谢

感谢使用羽忆。问题与建议请提交到 GitHub Issues。

「拾羽馆」控制台的页面骨架与 WebUI 安全模式（绑定码、CSRF、一次性 nonce、管理员白名单）参考了同作者未发布的织忆插件，按其 AGPL-3.0 许可使用；羽忆侧只保留与自身场景相符的裁剪实现。插件结构遵循 [AstrBot 插件开发指南](https://docs.astrbot.app/dev/star/plugin-new.html)。
