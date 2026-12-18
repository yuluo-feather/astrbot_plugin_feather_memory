"""命令层：把 `/羽忆 …` 的文本解析成服务调用，并生成回复文案（纯 Python）。"""
from __future__ import annotations

import random

from ..core.identity import is_valid_group_key
from ..core.timeutil import parse_ts
from .service import MemoryService

HELP_TEXT = (
    "羽忆命令：\n"
    "/羽忆 状态（查看状态摘要；私聊可只发 /羽忆；群聊只显示群记忆开关，不展示正文）\n"
    "/羽忆 记住 <内容>（私聊；可用「偏好 …」「背景 …」「目标 …」）\n"
    "/羽忆 忘记 <id>（私聊）\n"
    "/羽忆 清空（先发起确认，60 秒内发送 /羽忆 清空 确认 执行；私聊）\n"
    "/羽忆 开启（私聊；打开总开关、自动历史与主题记录）\n"
    "/羽忆 关闭（私聊或群聊；只影响发送者本人，群聊不提供参数）\n"
    "/羽忆 绑定（私聊；生成 6 位一次性 WebUI 绑定码，10 分钟有效）\n"
    "/羽忆 帮助\n"
    "列表、修改、导出与单项开关请在 WebUI「羽忆·拾羽馆」完成。\n"
    "请不要保存密码、令牌或账号凭据。"
)

GLOBAL_OFF_TEXT = "羽忆未启用：请管理员在 AstrBot 插件配置里打开「羽忆 → 启用」。"
PRIVATE_ONLY_TEXT = (
    "羽忆的该命令只能在私聊里使用；群聊可用 /羽忆 状态、"
    "/羽忆 关闭（不带参数）与 /羽忆 帮助。")
REMOVED_TEXT = (
    "该命令已移除；列表、修改、导出与单项开关请在 WebUI「羽忆·拾羽馆」完成，"
    "或发送 /羽忆 帮助 查看保留命令。")

FLAVOR_POOLS = {
    "remember": (
        "记下了，第 #{id} 条。你说的，我都记着呢。",
        "好，#{id}。本羽记性很好。",
    ),
    "modify": (
        "改好了，#{id} 现在是这个样子。",
        "嗯，改过来了。",
    ),
    "forget": (
        "忘掉了 #{id}。往事如烟。",
        "好，忘了。",
    ),
    "enable": (
        "好，本羽开始替你记着了。",
        "本子打开了，之后的事我都会记着。",
    ),
    "enable_auto": (
        "好，之后你私聊里的占卜，我会留意的。",
        "自动历史开了，本羽开始记着了。",
    ),
    "enable_topic": (
        "主题也记上了。",
        "好，本羽知道该记哪些了。",
    ),
    "disable": (
        "好，本羽先合上本子。已存的记忆还在。",
        "先停在这儿，本羽不看了。",
    ),
    "disable_auto": (
        "好，自动历史先停了。",
        "本羽不记新的了，旧的还在。",
    ),
    "disable_topic": (
        "主题先不记了。",
        "好，只留已经记下的。",
    ),
    "clear": (
        "本羽都删干净了。",
        "清干净了，还有需要本羽的地方吗？",
    ),
    "export": (
        "拿去吧，这是本羽替你记下的全部。",
        "本羽都收拾好放在这儿了，别弄丢。",
    ),
    "generic": (
        "本羽不替你做决定，只会陪你记着。",
        "想不起来的时候，来问本羽。",
        "说过的，都算数。",
    ),
}

_last_flavor: dict[str, str] = {}


def _pick_flavor(action: str) -> str:
    pool = FLAVOR_POOLS[action]
    last = _last_flavor.get(action)
    candidates = [line for line in pool if line != last] or list(pool)
    choice = random.choice(candidates)
    _last_flavor[action] = choice
    return choice


def _with_flavor(service: MemoryService, action: str, text: str,
                 *, memory_id: int | None = None) -> str:
    if not getattr(service, "flavor_enabled", True):
        return text
    flavor = _pick_flavor(action)
    if memory_id is not None:
        flavor = flavor.format(id=memory_id)
    return f"{text}\n{flavor}" if text else flavor


def _short_ts(value: str | None) -> str:
    if not value:
        return "未知"
    try:
        return parse_ts(value).strftime("%Y-%m-%d %H:%M") + " UTC"
    except (TypeError, ValueError):
        return value


def _last_reading_text(value: str | None) -> str:
    return _short_ts(value) if value else "还没有"


def _clear_effect_text(service: MemoryService, user_key: str) -> str:
    user = service.user_state(user_key)
    if user is not None and user["enabled"] and user["auto_history"]:
        return "只删除已有数据，之后仍会继续记录；要停止请发送 /羽忆 关闭。"
    return "只删除已有数据；当前未开启自动记录，之后不会继续记录；要开启请发送 /羽忆 开启。"


def _status_text(service: MemoryService, user_key: str) -> str:
    info = service.status(user_key)
    lines = ["羽忆状态"]
    lines.append("全局：" + ("已启用" if info["global_enabled"] else "未启用"))
    lease = info["lease"]
    if info["lease_valid"] and lease is not None and lease.expires_at:
        try:
            remaining = max(
                0, int((parse_ts(lease.expires_at) - service.clock()).total_seconds()))
        except (TypeError, ValueError):
            lines.append("租约：有效（到期时间不可解析）")
        else:
            lines.append(
                f"租约：有效（剩余 {remaining // 60} 分 {remaining % 60} 秒，"
                f"实例 {lease.instance_id[:8]}）")
    else:
        lines.append("租约：无 / 已过期")

    def _finish() -> str:
        text = "\n".join(lines)
        return _with_flavor(service, "generic", text) if info["global_enabled"] else text

    user = info["user"]
    context = info["context"]
    context_usable = context is not None and context.is_usable(service.clock())
    if user is None or not user["enabled"]:
        lines.append("本用户：未开启")
        lines.append(f"待处理事件：{info['pending_events']} 条")
        lines.append("最近消费：" + _last_reading_text(info.get("last_reading_at")))
        _append_suggestions(lines, info, user, context_usable)
        return _finish()

    lines.append("本用户：已开启")
    lines.append("自动历史：" + ("开" if user["auto_history"] else "关"))
    lines.append("主题记录：" + ("开" if user["store_topic"] else "关"))
    if info["auth_valid"]:
        lines.append("授权文件：有效")
    elif info["auth"] is not None:
        lines.append("授权文件：已过期")
    else:
        lines.append("授权文件：无")
    dirty = "是" if user["context_dirty"] else "否"
    if context is None:
        lines.append(f"记忆上下文：无（dirty={dirty}）")
    elif context_usable:
        lines.append(
            f"记忆上下文：有效 · revision {context.revision} · "
            f"{len(context.items)} 条 / {len(context.text)} 字 · "
            f"生成于 {_short_ts(context.generated_at)}（dirty={dirty}）")
    else:
        lines.append(
            f"记忆上下文：已过期 · revision {context.revision} · "
            f"生成于 {_short_ts(context.generated_at)}（dirty={dirty}）")
    lines.append("最近消费：" + _last_reading_text(info.get("last_reading_at")))
    lines.append(f"待处理事件：{info['pending_events']} 条")
    _append_suggestions(lines, info, user, context_usable)
    return _finish()


def _group_status_text(service: MemoryService, group_key: str) -> str:
    if not is_valid_group_key(group_key):
        return "无法识别当前群身份，羽忆没有执行任何操作。"
    info = service.group_status(group_key)
    lines = ["羽忆状态（群聊）"]
    lines.append("全局：" + ("已启用" if info["global_enabled"] else "未启用"))
    if not info["global_enabled"]:
        lines.append("群记忆：未启用")
    elif not info["group_enabled"]:
        lines.append("群记忆：关闭（管理员关闭了群聊记忆）")
    elif info["registered"] and not info["enabled"]:
        lines.append("群记忆：已关闭（管理员关闭了本群记忆）")
    else:
        lines.append("群记忆：已开启")
    lines.append("今日牌运标签：" + ("开" if info["daily_tag_enabled"] else "关"))
    if info["registered"]:
        lines.append(f"本群主动记忆：{info['memories']} 条")
        lines.append("最近群占卜：" + _last_reading_text(info.get("last_reading_at")))
    lines.append("群聊不展示任何个人记忆或群记忆正文。")
    return "\n".join(lines)


def _append_suggestions(lines: list[str], info: dict, user: dict | None,
                        context_usable: bool) -> None:
    items: list[str] = []
    if not info["global_enabled"]:
        items.append("请管理员在羽忆插件配置打开 memory.enabled。")
    elif not info["lease_valid"]:
        items.append("确认羽忆已启用；启动后等 5–10 秒再看租约。")
    elif user is None or not user["enabled"]:
        items.append("发送 /羽忆 开启 打开总开关，或等待下一次私聊占卜自动登记。")
    elif not user["auto_history"]:
        items.append("自动历史已关闭；可在 WebUI 设置或发送 /羽忆 开启 恢复。")
    elif not info["auth_valid"]:
        items.append("发送 /羽忆 开启 刷新授权。")
    elif not context_usable:
        items.append("先做一次私聊普通占卜；仍没有可检查星羽侧 "
                     "memory.feed_enabled / context_enabled。")
    if info["pending_events"] > 0:
        items.append("待处理事件会在 5 秒内被消费，稍等再看。")
    if items:
        lines.append("下一步：")
        lines.extend(f"  - {item}" for item in items)


def handle_command(service: MemoryService, user_key: str,
                   is_private: bool, raw_text: str,
                   group_key: str = "") -> str:
    text = (raw_text or "").strip()
    head, _, rest = text.partition(" ")
    sub = head.strip()
    arg = rest.strip()

    removed_commands = {"查看", "查看记忆", "列表", "修改", "导出"}
    if sub in removed_commands:
        return REMOVED_TEXT if is_private else PRIVATE_ONLY_TEXT

    if not is_private:
        if sub in ("状态", ""):
            if sub == "":
                return PRIVATE_ONLY_TEXT
            return _group_status_text(service, group_key)
        if sub == "帮助":
            return HELP_TEXT
        if sub == "关闭" and arg == "":
            pass
        else:
            return PRIVATE_ONLY_TEXT

    def _close() -> str:
        if arg != "":
            return "用法：/羽忆 关闭（不带参数；单项开关请在 WebUI 设置）。"
        _, failures = service.disable(user_key)
        if failures:
            return ("已关闭，但文件清理未完成（"
                    + "/".join(failures)
                    + "），已标记待重试，请稍后再试或查看日志。")
        if not is_private:
            return "已关闭你的个人羽忆：之后不再记录或注入你的个人记忆；群记忆不受影响。"
        return _with_flavor(
            service, "disable",
            "已关闭羽忆：记忆上下文与待处理事件已清除，授权已标记为不可投递；"
            "已保存的记忆仍保留，发送 /羽忆 清空 可彻底删除。")

    def _clear() -> str:
        if arg == "确认":
            failures = service.confirm_clear(user_key)
            if failures is None:
                return "没有待确认或已过期的清空请求；发送 /羽忆 清空 重新发起。"
            if failures:
                return ("已清空，但文件清理未完成（"
                        + "/".join(failures)
                        + "），已标记待重试，请稍后再试或查看日志。")
            return _with_flavor(
                service, "clear",
                "已清空你的羽忆数据。" + _clear_effect_text(service, user_key))
        if arg != "":
            return "用法：/羽忆 清空（随后发送 /羽忆 清空 确认 执行）。"
        service.request_clear(user_key)
        return ("确认清空你的全部羽忆数据？60 秒内发送 /羽忆 清空 确认 执行。"
                + _clear_effect_text(service, user_key))

    if sub == "帮助":
        return HELP_TEXT

    if not service.global_enabled:
        if sub == "状态":
            return _status_text(service, user_key)
        if sub == "关闭":
            return _close()
        if sub == "清空":
            return _clear()
        return GLOBAL_OFF_TEXT

    if sub == "" or sub == "状态":
        return _status_text(service, user_key)

    if sub == "绑定":
        if arg:
            return "用法：/羽忆 绑定（不带参数）。"
        try:
            code = service.create_binding_code(user_key)
        except Exception:
            return "绑定码生成失败，请稍后再试或查看日志。"
        return ("一次性绑定码：" + code + "\n"
                "10 分钟内有效，请在「羽忆·拾羽馆」总览页输入；仅可使用一次。"
                "不要把绑定码发给别人。")

    if sub == "记住":
        if not arg:
            return ("用法：/羽忆 记住 <内容>（可加「偏好」「背景」「目标」前缀）。"
                    "示例：/羽忆 记住 偏好 温柔一点。"
                    "请不要保存密码、令牌或账号凭据。")
        memory_id, truncated = service.remember(user_key, arg)
        if not memory_id:
            return "内容为空或没有可记录的文字，没有保存。"
        suffix = "（内容过长，已截取保存）" if truncated else ""
        return _with_flavor(service, "remember", f"已保存 #{memory_id}{suffix}。",
                            memory_id=memory_id)

    if sub == "忘记":
        digits = arg.lstrip("#")
        if not digits.isdigit():
            return "用法：/羽忆 忘记 <id>（编号可在「羽忆·拾羽馆」查看）。"
        memory_id = int(digits)
        if service.forget(user_key, memory_id):
            return _with_flavor(service, "forget", f"已删除 #{memory_id}。",
                                memory_id=memory_id)
        return f"没有找到 #{memory_id}。"

    if sub == "清空":
        return _clear()

    if sub == "开启":
        if arg != "":
            return ("用法：/羽忆 开启（单项开关已移到 WebUI 设置）。")
        result = service.enable(user_key)
        if not result.get("auth_ok", True):
            return "羽忆已开启，但授权文件写入失败；请重试或查看日志。"
        return _with_flavor(
            service, "enable",
            "羽忆已开启：自动历史与主题记录一并打开。"
            "单项开关可在 WebUI 设置里调整。")

    if sub == "关闭":
        return _close()

    return HELP_TEXT
