"""命令层文案与开关链行为（0.2 精简命令面）。"""
from __future__ import annotations

from data.plugins.astrbot_plugin_feather_memory.app.chat import (
    GLOBAL_OFF_TEXT,
    HELP_TEXT,
    PRIVATE_ONLY_TEXT,
    REMOVED_TEXT,
    handle_command,
)
from data.plugins.astrbot_plugin_feather_memory.app.service import MemoryService
from data.plugins.astrbot_plugin_feather_memory.core.identity import user_key_hash

USER = "aiocqhttp:123456"
GROUP_KEY = "aiocqhttp:group%3A1"


def test_global_disabled_refuses_except_status(tmp_path, feed, store, clock):
    service = MemoryService(store, feed, global_enabled=False, version="0.2.0",
                            clock=clock.now)
    assert handle_command(service, USER, True, "开启") == GLOBAL_OFF_TEXT
    assert "全局：未启用" in handle_command(service, USER, True, "状态")
    assert handle_command(service, USER, True, "帮助") == HELP_TEXT


def test_full_command_flow(service):
    service.startup()
    assert "本用户：未开启" in handle_command(service, USER, True, "")
    reply = handle_command(service, USER, True, "开启")
    assert "自动历史与主题记录一并打开" in reply
    assert handle_command(service, USER, True, "记住 偏好 温柔一点").startswith("已保存 #1。")
    status = handle_command(service, USER, True, "状态")
    assert "本用户：已开启" in status
    assert "自动历史：开" in status and "主题记录：开" in status
    assert "授权文件：有效" in status
    assert "记忆上下文：有效 · revision" in status

    assert handle_command(service, USER, True, "忘记 1").startswith("已删除 #1。")
    assert handle_command(service, USER, True, "忘记 1") == "没有找到 #1。"


def test_bare_command_is_status_alias(service):
    service.startup()
    service.flavor_enabled = False
    assert handle_command(service, USER, True, "") == handle_command(
        service, USER, True, "状态")


def test_help_commands_are_executable(service):
    service.startup()
    assert handle_command(service, USER, True, "帮助") == HELP_TEXT
    commands = [
        "状态", "记住 偏好 温柔一点", "忘记 1", "清空",
        "开启", "关闭", "绑定",
    ]
    for command in commands:
        assert handle_command(service, USER, True, command) != HELP_TEXT, command


def test_removed_commands_point_to_webui(service):
    service.startup()
    for command in ("查看", "查看记忆", "列表", "修改 1 偏好 更温柔", "导出"):
        assert handle_command(service, USER, True, command) == REMOVED_TEXT
    assert handle_command(service, USER, True, "开启 自动") == (
        "用法：/羽忆 开启（单项开关已移到 WebUI 设置）。")
    assert handle_command(service, USER, True, "关闭 自动") == (
        "用法：/羽忆 关闭（不带参数；单项开关请在 WebUI 设置）。")


def test_remember_usage_includes_example(service):
    service.startup()
    reply = handle_command(service, USER, True, "记住")
    assert "示例：/羽忆 记住 偏好 温柔一点" in reply


def test_forget_usage_points_to_webui(service):
    service.startup()
    reply = handle_command(service, USER, True, "忘记 x")
    assert "羽忆·拾羽馆" in reply


def test_remember_category_prefix(service):
    service.startup()
    handle_command(service, USER, True, "开启")
    handle_command(service, USER, True, "记住 背景 我是学生")
    memories = service.list_memories_payload(USER)
    assert memories[0]["category"] == "background"
    assert memories[0]["content"] == "我是学生"


def test_remember_truncation_notice(service):
    service.startup()
    reply = handle_command(service, USER, True, "记住 " + "长" * 200)
    assert "已截取保存" in reply


def test_remember_rejects_punctuation_only(service):
    service.startup()
    reply = handle_command(service, USER, True, "记住 ！！！")
    assert "没有可记录的文字" in reply
    assert service.store.count_memories(USER) == 0


def test_clear_requires_confirmation(service, clock):
    service.startup()
    handle_command(service, USER, True, "开启")
    handle_command(service, USER, True, "记住 喜欢温柔")
    first = handle_command(service, USER, True, "清空")
    assert first.startswith("确认清空")
    reply = handle_command(service, USER, True, "清空 确认")
    assert reply.startswith("已清空你的羽忆数据。")
    assert "只删除已有数据，之后仍会继续记录" in reply


def test_clear_confirmation_expires(service, clock):
    service.startup()
    service.enable(USER)
    assert handle_command(service, USER, True, "清空").startswith("确认清空")
    clock.advance(seconds=61)
    assert handle_command(service, USER, True, "清空 确认") == (
        "没有待确认或已过期的清空请求；发送 /羽忆 清空 重新发起。")


def test_confirm_without_request(service):
    service.startup()
    assert handle_command(service, USER, True, "清空 确认") == (
        "没有待确认或已过期的清空请求；发送 /羽忆 清空 重新发起。")


def test_clear_opt_out_user_reports_no_recording(service):
    service.startup()
    assert handle_command(service, USER, True, "清空").startswith("确认清空")
    reply = handle_command(service, USER, True, "清空 确认")
    assert reply.startswith("已清空你的羽忆数据。")
    assert "当前未开启自动记录" in reply
    row = service.user_state(USER)
    assert (row["enabled"], row["auto_history"], row["store_topic"]) == (0, 0, 0)
    auth = service.feed.read_auth(user_key_hash(USER))
    assert auth is not None and auth.auto_history is False


def test_forget_accepts_hash_prefix(service):
    service.startup()
    handle_command(service, USER, True, "开启")
    handle_command(service, USER, True, "记住 喜欢温柔")
    assert handle_command(service, USER, True, "忘记 #1").startswith("已删除 #1。")


def test_disable_failure_message(service, feed, monkeypatch, enabled_user):
    def boom(auth):
        raise OSError("disk full")

    monkeypatch.setattr(feed, "write_auth", boom)
    reply = handle_command(service, enabled_user, True, "关闭")
    assert reply.startswith("已关闭，但文件清理未完成（auth")


def test_clear_failure_message(service, feed, monkeypatch, enabled_user):
    service.remember(enabled_user, "喜欢温柔")
    monkeypatch.setattr(feed, "delete_context",
                        lambda digest, timeout_ms=1000: False)
    monkeypatch.setattr(feed, "expire_context",
                        lambda digest, timeout_ms=1000: False)
    assert handle_command(service, enabled_user, True, "清空").startswith("确认清空")
    reply = handle_command(service, enabled_user, True, "清空 确认")
    assert reply.startswith("已清空，但文件清理未完成（context")


def test_status_suggests_global_switch(store, feed, clock):
    service = MemoryService(store, feed, global_enabled=False, version="0.2.0",
                            clock=clock.now)
    assert "memory.enabled" in handle_command(service, USER, True, "状态")


def test_status_suggests_lease_wait(service, feed):
    service.startup()
    feed.layout.lease_path.unlink()
    assert "5–10 秒" in handle_command(service, USER, True, "状态")


def test_status_suggests_enable_and_auto(service):
    service.startup()
    assert "/羽忆 开启 打开总开关" in handle_command(service, USER, True, "状态")
    service.enable(USER)
    service.disable_auto(USER)
    assert "WebUI" in handle_command(service, USER, True, "状态")


def test_status_suggests_auth_and_first_reading(service, feed):
    service.startup()
    service.enable(USER)
    feed.delete_auth(user_key_hash(USER))
    assert "刷新授权" in handle_command(service, USER, True, "状态")
    service.enable(USER)
    assert "私聊普通占卜" in handle_command(service, USER, True, "状态")


def test_status_suggests_pending_and_quiet_when_healthy(
        service, feed, clock, make_event):
    service.startup()
    service.enable(USER)
    feed.write_event(make_event("01J1", USER))
    assert "5 秒内" in handle_command(service, USER, True, "状态")
    service.consume_pending(clock.now())
    service.remember(USER, "喜欢温柔")
    assert "下一步：" not in handle_command(service, USER, True, "状态")


def test_global_disabled_still_allows_close_and_clear(store, feed, clock):
    service = MemoryService(store, feed, global_enabled=False, version="0.2.0",
                            clock=clock.now)
    service.store.ensure_user(USER, clock.now())
    service.store.set_user_flags(
        USER, clock.now(), enabled=1, auto_history=1, store_topic=1)
    service.refresh_auth(USER, clock.now())
    service.store.save_memory(USER, "preference", "喜欢温柔", "喜欢温柔", clock.now())
    assert "已关闭羽忆" in handle_command(service, USER, True, "关闭")
    assert service.user_state(USER)["enabled"] == 0
    auth = feed.read_auth(user_key_hash(USER))
    assert auth is not None and auth.auto_history is False
    service.store.save_memory(USER, "preference", "喜欢雨天", "喜欢雨天", clock.now())
    assert handle_command(service, USER, True, "清空").startswith("确认清空你的")
    assert handle_command(service, USER, True, "清空 确认").startswith("已清空你的")
    assert service.store.count_memories(USER) == 0


def test_group_only_allows_status_disable_and_help(service):
    service.startup()
    service.enable(USER)
    assert handle_command(service, USER, False, "") == PRIVATE_ONLY_TEXT
    assert handle_command(service, USER, False, "记住 喜欢温柔") == PRIVATE_ONLY_TEXT
    assert handle_command(service, USER, False, "关闭 自动") == PRIVATE_ONLY_TEXT
    assert handle_command(service, USER, False, "开启") == PRIVATE_ONLY_TEXT
    assert handle_command(service, USER, False, "绑定") == PRIVATE_ONLY_TEXT
    status = handle_command(service, USER, False, "状态", GROUP_KEY)
    assert "群记忆：已开启" in status
    assert "群聊不展示任何个人记忆或群记忆正文" in status
    assert handle_command(service, USER, False, "帮助") == HELP_TEXT
    reply = handle_command(service, USER, False, "关闭")
    assert "群记忆不受影响" in reply
    assert service.user_state(USER)["enabled"] == 0


def test_group_status_respects_global_group_switch(store, feed, clock):
    service = MemoryService(store, feed, global_enabled=True, version="0.2.0",
                            clock=clock.now, group_enabled=False)
    status = handle_command(service, USER, False, "状态", GROUP_KEY)
    assert "群记忆：关闭" in status


def test_group_status_rejects_group_key_without_platform(service):
    service.startup()
    for key in ("12345", ":12345", "aiocqhttp:", " aiocqhttp:1"):
        reply = handle_command(service, USER, False, "状态", key)
        assert reply == "无法识别当前群身份，羽忆没有执行任何操作。"


def test_status_tolerates_unparseable_lease_expiry(service, monkeypatch):
    from data.plugins.astrbot_plugin_feather_memory.core.contracts import Lease

    service.startup()
    info = service.status(USER)
    info["lease_valid"] = True
    info["lease"] = Lease(
        instance_id="01INSTANCE0000000000000000",
        started_at="2026-11-21T12:00:00Z",
        refreshed_at="2026-11-21T12:00:00Z",
        expires_at="not-a-time",
        source="feather_memory/0.2.0",
    )
    monkeypatch.setattr(service, "status", lambda _user_key: info)
    text = handle_command(service, USER, True, "状态")
    assert "租约：有效（到期时间不可解析）" in text


def test_bind_generates_one_time_code(service):
    service.startup()
    reply = handle_command(service, USER, True, "绑定")
    code = reply.splitlines()[0].split("：", 1)[1]
    assert len(code) == 6 and code.isdigit()
    assert service.consume_binding_code("admin", code) == "ok"
    assert service.consume_binding_code("other", code) == "invalid"
    assert handle_command(service, USER, True, "绑定 123") == (
        "用法：/羽忆 绑定（不带参数）。")


def test_unknown_subcommand_shows_help(service):
    service.startup()
    assert handle_command(service, USER, True, "随便说说") == HELP_TEXT
