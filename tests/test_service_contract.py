"""插件服务契约：默认登记、群聊作用域、每日标签与双通道兼容。"""
from __future__ import annotations

import asyncio
import logging

from data.plugins.astrbot_plugin_feather_memory.adapters.memory_service import (
    FeatherMemoryService,
    FeatherMemoryServiceAdapter,
    provide_service,
)
from data.plugins.astrbot_plugin_feather_memory.app.service import MemoryService
from data.plugins.astrbot_plugin_feather_memory.core.identity import user_key_hash

USER = "aiocqhttp:123456"
OTHER = "aiocqhttp:999"
GROUP_A = "aiocqhttp:group%3A1"
GROUP_B = "aiocqhttp:group%3A2"


def _event(event_id: str = "01JSVC0000000000000000001", user_key: str = USER, *,
           scope: str = "private", kind: str = "spread", topic_key: str = "工作",
           created_at: str = "2026-11-21T11:00:00Z",
           group_id: str = "", day_key: str = "",
           expires_at: str = "") -> dict:
    payload = {
        "schema": "star_feather.reading_event.v1",
        "event_id": event_id,
        "created_at": created_at,
        "source_version": "0.12.0",
        "platform_id": user_key.split(":", 1)[0],
        "user_key": user_key,
        "conversation_scope": scope,
        "kind": kind,
        "spread": "羽时三刻",
        "cards": [{"id": "swords_03", "upright": True}],
        "topic_key": topic_key,
        "spirit_line_present": True,
    }
    if group_id:
        payload["group_id"] = group_id
    if day_key:
        payload["day_key"] = day_key
    if expires_at:
        payload["expires_at"] = expires_at
    return payload


def _daily(event_id: str = "01JDAILY00000000000000001", user_key: str = USER, *,
           scope: str = "private", group_id: str = "",
           day_key: str = "20261121",
           created_at: str = "2026-11-21T11:00:00Z",
           expires_at: str = "2026-11-21T16:00:00Z") -> dict:
    return _event(event_id, user_key, scope=scope, kind="daily", topic_key="",
                  created_at=created_at, group_id=group_id, day_key=day_key,
                  expires_at=expires_at)


def _activate(service: MemoryService, user_key: str = USER) -> None:
    service.startup()
    service.enable(user_key)


def test_service_state_fields(service):
    assert service.service_state() == {
        "version": "0.1.0",
        "auto_enroll": True,
        "group_enabled": True,
        "daily_tag_enabled": True,
    }


def test_get_user_state_unknown_and_registered(service):
    service.startup()
    state = service.get_user_state_service(USER)
    assert state == {
        "registered": False,
        "enabled": False,
        "auto_history": False,
        "store_topic": False,
        "context_valid_after": None,
        "scope": "private",
    }
    service.enable(USER)
    state = service.get_user_state_service(USER)
    assert state["registered"] is True
    assert state["enabled"] is True
    assert state["auto_history"] is True
    assert state["store_topic"] is True
    assert state["scope"] == "private"


def test_submit_private_first_reading_requires_notice_then_enrolls(service, feed):
    service.startup()
    first = service.submit_reading_service(USER, _event("01J1"), False)
    assert first == {"published": False, "notice_needed": True,
                     "reason": "notice_needed"}
    assert service.user_state(USER) is None
    assert feed.read_auth(user_key_hash(USER)) is None

    second = service.submit_reading_service(USER, _event("01J2"), True)
    assert second["published"] is True
    assert second["notice_needed"] is False
    row = service.user_state(USER)
    assert row is not None
    assert (row["enabled"], row["auto_history"], row["store_topic"]) == (1, 1, 1)
    assert feed.read_auth(user_key_hash(USER)) is not None
    context = service.read_context_service(USER)
    assert context is not None
    assert context["scope"] == "private"
    assert "工作" in context["text"]
    assert context["tags"] == []


def test_submit_private_duplicate_event_is_idempotent(service, clock):
    _activate(service)
    assert service.submit_reading_service(USER, _event("01J1"), True)["published"]
    duplicate = service.submit_reading_service(USER, _event("01J1"), True)
    assert duplicate["published"] is True
    assert duplicate["reason"] == "duplicate"
    assert len(service.store.topic_stats(USER, clock.now())) == 1
    stats = service.store.topic_stats(USER, clock.now())
    assert stats[0].count == 1


def test_submit_private_auto_enroll_off(store, feed, clock):
    service = MemoryService(store, feed, global_enabled=True, version="0.2.0",
                            clock=clock.now, auto_enroll=False)
    service.startup()
    result = service.submit_reading_service(USER, _event("01J1"), True)
    assert result == {"published": False, "notice_needed": False,
                      "reason": "auto_enroll_off"}
    assert service.user_state(USER) is None


def test_submit_private_disabled_and_stale(service, clock):
    _activate(service)
    service.disable(USER)
    clock.advance(minutes=1)
    after_disable = _event("01J1", created_at="2026-11-21T12:01:00Z")
    assert service.submit_reading_service(USER, after_disable, True)["reason"] == "disabled"
    service.enable(USER)
    clock.advance(minutes=1)
    service.clear(USER)
    # clear 在 12:02；事件 created_at 12:01:30 早于清空时间。
    old_event = _event("01J2", created_at="2026-11-21T12:01:30Z")
    assert service.submit_reading_service(USER, old_event, True)["reason"] == "stale"


def test_submit_private_topic_respects_store_topic(service, clock):
    _activate(service)
    service.disable_topic(USER)
    assert service.submit_reading_service(USER, _event("01J1"), True)["published"]
    assert service.store.topic_stats(USER, clock.now()) == []


def test_daily_tag_unregistered_user_never_prompts(service):
    service.startup()
    result = service.submit_reading_service(USER, _daily(), False)
    assert result == {"published": False, "notice_needed": False,
                      "reason": "not_registered"}
    assert service.user_state(USER) is None


def test_daily_tag_stored_read_dynamically_and_expires(service, clock):
    _activate(service)
    result = service.submit_reading_service(USER, _daily(), True)
    assert result == {"published": True, "notice_needed": False, "reason": "stored"}
    # 不进入长期主题与显式记忆。
    assert service.store.topic_stats(USER, clock.now()) == []
    assert service.store.list_memories(USER, clock.now()) == []
    assert service.store.count_readings_all() == 0

    context = service.read_context_service(USER)
    assert context is not None
    assert "今日牌运" in context["text"]
    assert "羽时三刻" in context["text"]
    assert context["tags"] == [{
        "tag_key": "daily_fortune",
        "label": "今日牌运",
        "value": "羽时三刻：swords_03正位",
        "day_key": "20261121",
        "expires_at": "2026-11-21T16:00:00Z",
    }]
    assert len(context["text"]) <= 600

    # 文件兜底 context 不写入 daily 标签。
    persisted = service.feed.read_context(user_key_hash(USER))
    assert persisted is None or "今日牌运" not in persisted.text

    clock.advance(seconds=4 * 3600)  # 2026-11-21T16:00:00Z，正好次日 00:00（UTC+8）
    assert service.read_context_service(USER) is None
    service.cleanup(clock.now())
    assert service.store.active_tags("private", USER, clock.now()) == []


def test_daily_tag_expired_at_delivery_rejected(service, clock):
    _activate(service)
    clock.advance(seconds=5 * 3600)  # 17:00 UTC > expires_at 16:00
    result = service.submit_reading_service(USER, _daily(), True)
    assert result == {"published": False, "notice_needed": False,
                      "reason": "expired"}


def test_daily_tag_horizon_and_day_key_validation(service):
    _activate(service)
    too_far = _daily(expires_at="2026-11-24T16:00:00Z")
    assert service.submit_reading_service(USER, too_far, True)["reason"] == "invalid_event"
    bad_day = _daily(day_key="2026-11-21")
    assert service.submit_reading_service(USER, bad_day, True)["reason"] == "invalid_event"


def test_daily_tag_disabled_switch(store, feed, clock):
    service = MemoryService(store, feed, global_enabled=True, version="0.2.0",
                            clock=clock.now, daily_tag_enabled=False)
    _activate(service)
    result = service.submit_reading_service(USER, _daily(), True)
    assert result["published"] is False
    assert result["reason"] == "daily_disabled"
    assert service.read_context_service(USER) is None


def test_daily_tag_budget_with_many_explicit_memories(service):
    _activate(service)
    for index in range(1, 6):
        service.remember(USER, f"偏好{index}")
    service.submit_reading_service(USER, _daily(), True)
    context = service.read_context_service(USER)
    assert context is not None
    assert "今日牌运" not in context["text"]
    assert len(context["tags"]) == 1


def test_group_scope_isolated_from_personal_and_other_groups(
        service, clock):
    _activate(service)
    service.remember(USER, "偏好 只给私聊的秘密")
    group_event = _event("01JG1", USER, scope="group", topic_key="感情",
                         group_id=GROUP_A)
    result = service.submit_reading_service(USER, group_event, False)
    assert result == {"published": True, "notice_needed": False,
                      "reason": "published"}
    group_context = service.read_context_service(USER, "group", GROUP_A)
    assert group_context is not None
    assert group_context["scope"] == "group"
    assert "感情" in group_context["text"]
    assert "只给私聊的秘密" not in group_context["text"]
    assert service.read_context_service(USER, "group", GROUP_B) is None
    personal = service.read_context_service(USER)
    assert personal is not None
    assert "感情" not in personal["text"]

    # 群事件不写个人 readings。
    assert service.store.topic_stats(USER, clock.now()) == []


def test_group_scope_state_and_switches(service, clock):
    service.startup()
    state = service.get_user_state_service(USER, "group", GROUP_A)
    assert state["registered"] is False
    assert state["enabled"] is True
    assert state["scope"] == "group"

    submit = service.submit_reading_service(
        USER, _event("01JG1", USER, scope="group", group_id=GROUP_A), False)
    assert submit["published"] is True
    state = service.get_user_state_service(USER, "group", GROUP_A)
    assert state["registered"] is True
    assert state["enabled"] is True

    assert service.admin_set_group_enabled(GROUP_A, False) is True
    assert service.submit_reading_service(
        USER, _event("01JG2", USER, scope="group", group_id=GROUP_A), False
    )["reason"] == "group_disabled"
    assert service.read_context_service(USER, "group", GROUP_A) is None
    assert service.admin_set_group_enabled(GROUP_A, True) is True

    assert service.admin_clear_group(GROUP_A) is True
    assert service.read_context_service(USER, "group", GROUP_A) is None
    clock.advance(minutes=1)
    stale = service.submit_reading_service(
        USER, _event("01JG3", USER, scope="group", group_id=GROUP_A,
                     created_at="2026-11-21T11:00:00Z"), False)
    assert stale["reason"] == "stale"


def test_group_global_switch_off(store, feed, clock):
    service = MemoryService(store, feed, global_enabled=True, version="0.2.0",
                            clock=clock.now, group_enabled=False)
    service.startup()
    result = service.submit_reading_service(
        USER, _event("01JG1", USER, scope="group", group_id=GROUP_A), False)
    assert result == {"published": False, "notice_needed": False,
                      "reason": "group_disabled"}
    assert service.store.get_group_scope(GROUP_A) is None
    assert service.read_context_service(USER, "group", GROUP_A) is None


def test_group_daily_tag_is_group_scoped_and_expires(service, clock):
    service.startup()
    daily = _daily("01JGD1", scope="group", group_id=GROUP_A)
    result = service.submit_reading_service(USER, daily, False)
    assert result["published"] is True
    context = service.read_context_service(USER, "group", GROUP_A)
    assert context is not None
    assert "今日牌运" in context["text"]
    assert context["tags"][0]["day_key"] == "20261121"
    assert service.read_context_service(USER) is None
    assert service.store.active_tags("private", USER, clock.now()) == []
    clock.advance(seconds=4 * 3600)
    assert service.read_context_service(USER, "group", GROUP_A) is None


def test_group_event_validation(service):
    service.startup()
    missing_group = _event("01JG1", USER, scope="group")
    assert service.submit_reading_service(USER, missing_group, False)["reason"] == "invalid_event"
    for bad_group in (":12345", "aiocqhttp:", " aiocqhttp:1"):
        bad = _event("01JG1", USER, scope="group", group_id=bad_group)
        assert service.submit_reading_service(USER, bad, False)["reason"] == "invalid_event"
    mismatch = _event("01JG2", OTHER, scope="private")
    assert service.submit_reading_service(USER, mismatch, True)["reason"] == "invalid_identity"
    bad_topic = _event("01JG3", USER, topic_key="随便猜的主题")
    assert service.submit_reading_service(USER, bad_topic, True)["reason"] == "invalid_event"
    bad_cards = _event("01JG4", USER)
    bad_cards["cards"] = [{"id": "", "upright": True}]
    assert service.submit_reading_service(USER, bad_cards, True)["reason"] == "invalid_event"


def test_group_clear_and_exports_admin_payloads(service, clock):
    _activate(service)
    service.submit_reading_service(
        USER, _event("01JG1", USER, scope="group", topic_key="工作",
                     group_id=GROUP_A), False)
    service.remember(USER, "偏好 温柔")
    service.submit_reading_service(USER, _daily(), True)
    groups = service.admin_groups_payload()
    assert len(groups) == 1
    assert groups[0]["group_key"] == GROUP_A
    assert groups[0]["topics"] == 1
    assert service.admin_group_topics(GROUP_A)[0]["topic"] == "工作"
    assert service.admin_group_memories(GROUP_A) == []
    payload = service.export_payload(USER)
    assert payload is not None
    assert payload["data_version"] == 2
    assert len(payload["memories"]) == 1
    assert payload["tags"][0]["tag_key"] == "daily_fortune"


def test_admin_member_governance_payload_disable_and_clear(service, clock):
    _activate(service)
    service.enable(OTHER)
    service.submit_reading_service(USER, _event("01JADM1", USER, topic_key="工作"), True)
    service.submit_reading_service(OTHER, _event("01JADM2", OTHER, topic_key="感情"), True)
    service.submit_reading_service(
        USER, _event("01JADMG", USER, scope="group", topic_key="工作",
                     group_id=GROUP_A), False)
    service.remember(USER, "偏好 温柔")
    service.remember(OTHER, "偏好 简洁")
    service.submit_reading_service(USER, _daily(), True)

    members = {item["user_key"]: item for item in service.admin_members_payload()}
    assert set(members) >= {USER, OTHER}
    assert members[USER]["memories"] == 1
    assert members[USER]["topics"] == 1
    assert members[USER]["tags"] == 1
    assert members[OTHER]["memories"] == 1
    assert members[OTHER]["topics"] == 1
    assert members[OTHER]["tags"] == 0
    assert service.admin_member_memories(USER)[0]["content"] == "温柔"
    assert service.admin_member_topics(USER)[0]["topic"] == "工作"
    assert service.admin_member_tags(USER)[0]["tag_key"] == "daily_fortune"

    disabled = service.admin_disable_member(OTHER)
    assert disabled is not None and disabled[1] == []
    assert service.get_user_state_service(OTHER)["enabled"] is False
    assert service.store.count_memories(OTHER) == 1
    assert service.read_context_service(OTHER) is None
    assert service.submit_reading_service(
        OTHER, _event("01JADM3", OTHER), True)["reason"] in ("disabled", "stale")

    cleared = service.admin_clear_member(USER)
    assert cleared is not None and cleared[1] == []
    assert service.store.count_memories(USER) == 0
    assert service.admin_member_topics(USER) == []
    assert service.admin_member_tags(USER) == []
    assert service.store.get_user(USER)["cleared_at"]
    groups = service.admin_groups_payload()
    assert len(groups) == 1 and groups[0]["group_key"] == GROUP_A
    assert groups[0]["topics"] == 1
    assert service.admin_disable_member("aiocqhttp:missing") is None
    assert service.admin_clear_member("aiocqhttp:missing") is None


def test_update_user_settings(service):
    _activate(service)
    result = service.update_user_settings(USER, auto_history=False)
    assert result["ok"] is True
    assert result["auto_history"] is False
    result = service.update_user_settings(USER, store_topic=True)
    assert result["ok"] is False
    assert result["code"] == "auto_required"
    assert service.update_user_settings(USER, auto_history=True)["ok"] is True
    assert service.update_user_settings(USER, store_topic=True)["ok"] is True
    service.disable_auto(USER)
    result = service.update_user_settings(USER, store_topic=True)
    assert result["ok"] is False
    assert result["code"] == "auth_failed" or result["code"] == "auto_required"


def test_binding_codes_one_time_expiry_and_conflicts(service, clock):
    _activate(service)
    code = service.create_binding_code(USER)
    assert len(code) == 6 and code.isdigit()
    assert service.consume_binding_code("alice", code) == "ok"
    assert service.binding_status("alice")["bound"] is True
    assert service.consume_binding_code("bob", code) == "invalid"

    code2 = service.create_binding_code(OTHER)
    assert service.consume_binding_code("bob", code2) == "ok"
    conflict = service.create_binding_code(USER)
    # 同一平台身份已绑定到 alice，不能再绑定给新账号 charlie。
    assert service.consume_binding_code("charlie", conflict) == "identity_bound"
    assert service.consume_binding_code("charlie", conflict) == "invalid"
    # 已绑定账号 bob 不能改绑到另一身份。
    other_code = service.create_binding_code("aiocqhttp:888")
    assert service.consume_binding_code("bob", other_code) == "already_bound"
    assert service.consume_binding_code("bob", other_code) == "invalid"

    expired = service.create_binding_code("aiocqhttp:777")
    clock.advance(minutes=11)
    assert service.consume_binding_code("carol", expired) == "invalid"
    assert service.unbind_identity("alice") is True
    assert service.binding_status("alice") == {"bound": False}


def test_service_adapter_methods_async(service):
    service.startup()

    async def scenario():
        adapter = FeatherMemoryServiceAdapter(service)
        state = await adapter.get_service_state()
        assert state["version"] == "0.1.0"
        assert (await adapter.get_user_state(USER))["registered"] is False
        result = await adapter.submit_reading(USER, _event("01J1"), False)
        assert result["notice_needed"] is True
        result = await adapter.submit_reading(USER, _event("01J2"), True)
        assert result["published"] is True
        context = await adapter.read_context(USER)
        assert context is not None and "工作" in context["text"]

    asyncio.run(scenario())


def test_provide_service_registers_protocol(service):
    class Registry:
        def __init__(self):
            self.calls = []

        def provide(self, registrations):
            self.calls.append(registrations)

    class Ctx:
        service = Registry()

    ctx = Ctx()
    assert provide_service(ctx, service) is True
    contract, impl = ctx.service.calls[0]
    assert contract is FeatherMemoryService
    assert isinstance(impl, FeatherMemoryServiceAdapter)
    assert provide_service(object(), service) is False

    class Broken:
        class service:
            @staticmethod
            def provide(_):
                raise RuntimeError("denied")

    assert provide_service(Broken(), service) is False


def test_file_channel_still_only_accepts_private_and_drops_group_daily(
        service, feed, clock, make_event, enabled_user):
    feed.write_event(make_event("01J1", enabled_user, scope="group"))
    feed.write_event(make_event("01J2", enabled_user, kind="daily"))
    assert service.consume_pending(clock.now()) == 0
    assert service.store.count_readings_all() == 0


def test_service_and_file_channel_share_sqlite(service, feed, clock,
                                               make_event, enabled_user):
    service.startup()
    service.enable(enabled_user)
    feed.write_event(make_event("01JFILE", enabled_user, topic_key="工作"))
    assert service.consume_pending(clock.now()) == 1
    service.submit_reading_service(
        enabled_user, _event("01JSVC", enabled_user, topic_key="工作"), True)
    assert service.store.topic_stats(enabled_user, clock.now())[0].count == 2
    duplicate_file = make_event("01JSVC", enabled_user, topic_key="工作")
    feed.write_event(duplicate_file)
    assert service.consume_pending(clock.now()) == 0
    assert service.store.topic_stats(enabled_user, clock.now())[0].count == 2


def test_service_logger_does_not_leak_content(caplog, service):
    _activate(service)
    with caplog.at_level(logging.DEBUG):
        service.submit_reading_service(USER, _event("01J1"), True)
        service.remember(USER, "偏好 超机密内容")
    assert "超机密内容" not in caplog.text
