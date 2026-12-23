"""WebUI 后端：鉴权、绑定、CSRF/nonce、管理员群页与前端契约。"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from urllib.parse import quote

import pytest
from data.plugins.astrbot_plugin_feather_memory.adapters.web_api import (
    FeatherMemoryWebApi,
)
from data.plugins.astrbot_plugin_feather_memory.app.service import MemoryService

ROOT = Path(__file__).resolve().parents[1]
USER = "aiocqhttp:123456"
OTHER = "aiocqhttp:999"
GROUP = "aiocqhttp:group%3A1"


class FakeRequest:
    def __init__(self, username: str | None = "alice"):
        self.username = username
        self.query: dict[str, object] = {}
        self._body: object = {}

    async def json(self, default=None):
        return self._body if self._body is not None else default


class FakeContext:
    def __init__(self):
        self.routes: list[tuple] = []

    def register_web_api(self, route, handler, methods, desc):
        self.routes.append((route, handler, methods, desc))


class Harness:
    def __init__(self, service: MemoryService, username: str | None = "alice", *,
                 admin_usernames: tuple[str, ...] = (),
                 webui_enabled=None,
                 view_member_memories: bool | None = None):
        self.request = FakeRequest(username)
        self.api = FeatherMemoryWebApi(
            service,
            admin_usernames=admin_usernames,
            webui_enabled=webui_enabled,
            view_member_memories=(
                (lambda: view_member_memories)
                if view_member_memories is not None else None),
            request_provider=lambda: self.request,
        )

    def call(self, fn, *args, body: object = None):
        self.request._body = {} if body is None else body
        result = asyncio.run(fn(*args))
        if isinstance(result, tuple):
            payload, status = result[0], result[1]
            return status, payload
        return "ok", result

    def csrf(self, username: str | None = None) -> str:
        if username is not None:
            self.request.username = username
        status, data = self.call(self.api.h_csrf)
        assert status == "ok", data
        return data["data"]["csrf_token"]

    def bind_alice(self, user_key: str = USER) -> str:
        code = service_code = self.api._service.create_binding_code(user_key)
        assert service_code
        token = self.csrf()
        result = self.call(self.api.h_bind, body={"code": code, "csrf_token": token})
        assert result[0] == "ok", result
        return token


@pytest.fixture
def active_service(service, clock):
    service.startup()
    service.enable(USER)
    service.remember(USER, "偏好 温柔一点")
    return service


def test_register_registers_expected_routes(active_service):
    harness = Harness(active_service)
    ctx = FakeContext()
    assert harness.api.register(ctx) is True
    routes = {route for route, *_ in ctx.routes}
    for expected in (
        "/feather_memory/v1/overview",
        "/feather_memory/v1/me/memories",
        "/feather_memory/v1/me/memories/<memory_id>/delete",
        "/feather_memory/v1/me/settings",
        "/feather_memory/v1/me/export",
        "/feather_memory/v1/admin/groups",
        "/feather_memory/v1/admin/groups/<group_key>/clear",
        "/feather_memory/v1/admin/members",
        "/feather_memory/v1/admin/members/<user_key>/memories",
        "/feather_memory/v1/admin/members/<user_key>/topics",
        "/feather_memory/v1/admin/members/<user_key>/tags",
        "/feather_memory/v1/admin/members/<user_key>/disable",
        "/feather_memory/v1/admin/members/<user_key>/clear",
        "/feather_memory/v1/webui/binding",
        "/feather_memory/v1/webui/binding/unbind",
        "/feather_memory/v1/ui/csrf",
        "/feather_memory/v1/ui/nonce",
    ):
        assert expected in routes
    assert harness.api.register(object()) is False


def test_login_and_binding_required(active_service):
    anon = Harness(active_service, username=None)
    status, payload = anon.call(anon.api.h_overview)
    assert status == 401 and payload["error"] == "Unauthorized"

    alice = Harness(active_service)
    status, payload = alice.call(alice.api.h_overview)
    assert status == 403 and payload["error"] == "Forbidden"
    status, payload = alice.call(alice.api.h_me_memories)
    assert status == 403
    status, payload = alice.call(alice.api.h_me_export)
    assert status == 403


def test_bind_flow_and_unbind(active_service):
    alice = Harness(active_service)
    code = active_service.create_binding_code(USER)
    token = alice.csrf()
    status, payload = alice.call(
        alice.api.h_bind, body={"code": "000000" if code != "000000" else "111111",
                                "csrf_token": token})
    assert status == 400

    status, payload = alice.call(
        alice.api.h_bind, body={"code": code, "csrf_token": token})
    assert status == "ok", payload
    assert payload["data"]["bound"] is True
    assert payload["data"]["scope_key"] == USER

    status, payload = alice.call(alice.api.h_binding_status)
    assert status == "ok" and payload["data"]["bound"] is True

    status, payload = alice.call(alice.api.h_overview)
    assert status == "ok"
    data = payload["data"]
    assert data["memory_count"] == 1
    assert data["bound"] is True
    assert data["enabled"] is True

    status, payload = alice.call(
        alice.api.h_unbind, body={"csrf_token": token})
    assert status == "ok"
    assert alice.call(alice.api.h_binding_status)[1]["data"]["bound"] is False
    assert alice.call(alice.api.h_overview)[0] == 403


def test_csrf_required_and_bound_to_username(active_service):
    alice = Harness(active_service)
    token = alice.csrf()
    # 无 CSRF token 的写请求被拒。
    status, payload = alice.call(alice.api.h_me_settings,
                                 body={"auto_history": False})
    assert status == 403
    # 其他用户名的 token 不可用。
    status, payload = alice.call(
        alice.api.h_me_settings,
        body={"auto_history": False, "csrf_token": token})
    assert status == 403  # 未绑定

    alice2 = Harness(active_service, username="bob")
    code = active_service.create_binding_code(OTHER)
    bob_token = alice2.csrf()
    status, _ = alice2.call(
        alice2.api.h_bind, body={"code": code, "csrf_token": bob_token})
    assert status == "ok"
    status, payload = alice2.call(
        alice2.api.h_me_settings,
        body={"auto_history": False, "csrf_token": token})
    assert status == 403


def test_nonce_rejects_unknown_action(active_service):
    alice = Harness(active_service)
    alice.bind_alice(USER)
    token = alice.csrf()
    status, payload = alice.call(
        alice.api.h_nonce,
        body={"action": "other.action", "target": "1", "csrf_token": token})
    assert status == 400
    assert payload["error"] == "ValidationError"


def test_identity_binding_conflicts(active_service):
    alice = Harness(active_service)
    alice.bind_alice(USER)
    bob = Harness(active_service, username="bob")
    code = active_service.create_binding_code(USER)
    token = bob.csrf()
    status, payload = bob.call(
        bob.api.h_bind, body={"code": code, "csrf_token": token})
    assert status == 409

    # 同一 Dashboard 账号已绑定其他身份时不能改绑。
    code2 = active_service.create_binding_code(OTHER)
    token = alice.csrf()
    status, payload = alice.call(
        alice.api.h_bind, body={"code": code2, "csrf_token": token})
    assert status == 409


def test_personal_memory_endpoints_and_cross_user_isolation(active_service):
    alice = Harness(active_service)
    alice.bind_alice(USER)
    bob = Harness(active_service, username="bob")
    code = active_service.create_binding_code(OTHER)
    bob_token = bob.csrf()
    assert bob.call(bob.api.h_bind, body={"code": code, "csrf_token": bob_token})[0] == "ok"

    status, payload = alice.call(alice.api.h_me_memories)
    assert status == "ok"
    items = payload["data"]["items"]
    assert len(items) == 1 and items[0]["content"] == "温柔一点"
    memory_id = items[0]["id"]

    # bob 看不到 alice 的编号对应内容。
    status, payload = bob.call(bob.api.h_me_memories)
    assert payload["data"]["items"] == []
    status, payload = bob.call(bob.api.h_me_memory, str(memory_id))
    assert status == 404

    token = alice.csrf()
    status, payload = alice.call(
        alice.api.h_me_update, str(memory_id),
        body={"content": "偏好 更温柔", "csrf_token": token})
    assert status == "ok"
    assert payload["data"]["memory"]["content"] == "更温柔"

    # 删除需要一次性 nonce；错误 target 不消耗 nonce。
    status, payload = alice.call(
        alice.api.h_me_delete, str(memory_id), body={"csrf_token": token})
    assert status == 403
    status, payload = alice.call(
        alice.api.h_nonce,
        body={"action": "me.memory.delete", "target": "999", "csrf_token": token})
    assert status == "ok"
    wrong_nonce = payload["data"]["nonce"]
    status, _ = alice.call(
        alice.api.h_me_delete, str(memory_id),
        body={"csrf_token": token, "nonce": wrong_nonce})
    assert status == 403
    status, payload = alice.call(
        alice.api.h_nonce,
        body={"action": "me.memory.delete", "target": str(memory_id),
              "csrf_token": token})
    nonce = payload["data"]["nonce"]
    status, payload = alice.call(
        alice.api.h_me_delete, str(memory_id),
        body={"csrf_token": token, "nonce": nonce})
    assert status == "ok"
    # 同一个 nonce 不能复用。
    status, _ = alice.call(
        alice.api.h_me_delete, str(memory_id),
        body={"csrf_token": token, "nonce": nonce})
    assert status == 403


def test_personal_topics_tags_settings_export(active_service, clock):
    alice = Harness(active_service)
    alice.bind_alice(USER)
    active_service.submit_reading_service(
        USER,
        {
            "event_id": "01JW1",
            "created_at": "2026-11-21T11:00:00Z",
            "source_version": "0.12.0",
            "platform_id": "aiocqhttp",
            "user_key": USER,
            "conversation_scope": "private",
            "kind": "daily",
            "spread": "羽时三刻",
            "cards": [{"id": "swords_03", "upright": True}],
            "topic_key": "",
            "day_key": "20261121",
            "expires_at": "2026-11-21T16:00:00Z",
        },
        True,
    )
    status, payload = alice.call(alice.api.h_me_tags)
    assert status == "ok"
    assert payload["data"]["items"][0]["label"] == "今日牌运"
    status, payload = alice.call(alice.api.h_me_topics)
    assert status == "ok" and payload["data"]["items"] == []
    status, payload = alice.call(alice.api.h_me_export)
    assert status == "ok"
    assert payload["data"]["data_version"] == 2
    assert payload["data"]["memories"][0]["content"] == "温柔一点"
    assert payload["data"]["tags"][0]["tag_key"] == "daily_fortune"

    token = alice.csrf()
    status, payload = alice.call(
        alice.api.h_me_settings,
        body={"auto_history": False, "csrf_token": token})
    assert status == "ok"
    assert payload["data"]["auto_history"] is False
    status, payload = alice.call(alice.api.h_overview)
    assert payload["data"]["auto_history"] is False
    assert payload["data"]["tag_count"] == 1


def test_webui_enabled_false_blocks_writes(active_service):
    code = active_service.create_binding_code(USER)
    assert active_service.consume_binding_code("alice", code) == "ok"
    alice = Harness(active_service, webui_enabled=lambda: False)
    token = alice.csrf()
    status, _ = alice.call(
        alice.api.h_me_settings,
        body={"auto_history": False, "csrf_token": token})
    assert status == 403
    status, payload = alice.call(alice.api.h_me_memories)
    assert status == "ok"


def test_admin_endpoints_fail_closed_without_whitelist(active_service):
    service = active_service
    service.submit_reading_service(
        USER,
        {
            "event_id": "01JG1",
            "created_at": "2026-11-21T11:00:00Z",
            "source_version": "0.12.0",
            "platform_id": "aiocqhttp",
            "user_key": USER,
            "conversation_scope": "group",
            "group_id": GROUP,
            "kind": "spread",
            "spread": "羽时三刻",
            "cards": [{"id": "swords_03", "upright": True}],
            "topic_key": "工作",
        },
        False,
    )
    no_admin = Harness(service)
    status, payload = no_admin.call(no_admin.api.h_admin_groups)
    assert status == 403
    assert payload["error"] == "Forbidden"

    non_admin = Harness(service, username="alice", admin_usernames=("root",))
    status, payload = non_admin.call(non_admin.api.h_admin_groups)
    assert status == 403

    admin = Harness(service, username="root", admin_usernames=("root",))
    status, payload = admin.call(admin.api.h_admin_groups)
    assert status == "ok"
    groups = payload["data"]["items"]
    assert len(groups) == 1 and groups[0]["group_key"] == GROUP

    status, payload = admin.call(admin.api.h_admin_group_topics, GROUP)
    assert payload["data"]["items"][0]["topic"] == "工作"
    for bad_key in (":12345", "aiocqhttp:", "no-platform"):
        status, _ = admin.call(admin.api.h_admin_group_topics, bad_key)
        assert status == 400
    encoded = quote(GROUP, safe="")
    status, payload = admin.call(admin.api.h_admin_group_topics, encoded)
    assert status == "ok"
    assert payload["data"]["items"][0]["topic"] == "工作"
    status, payload = admin.call(admin.api.h_admin_group_memories, GROUP)
    assert payload["data"]["items"] == []

    token = admin.csrf("root")
    status, payload = admin.call(
        admin.api.h_admin_group_settings, GROUP,
        body={"enabled": False, "csrf_token": token})
    assert status == "ok" and payload["data"]["enabled"] is False
    assert service.get_user_state_service(USER, "group", GROUP)["enabled"] is False

    status, payload = admin.call(
        admin.api.h_admin_group_settings, GROUP,
        body={"enabled": True, "csrf_token": token})
    assert status == "ok"

    status, payload = admin.call(
        admin.api.h_nonce,
        body={"action": "admin.group.clear", "target": GROUP,
              "csrf_token": token})
    nonce = payload["data"]["nonce"]
    status, payload = admin.call(
        admin.api.h_admin_group_clear, GROUP,
        body={"csrf_token": token, "nonce": nonce})
    assert status == "ok" and payload["data"]["cleared"] is True
    assert service.read_context_service(USER, "group", GROUP) is None


def test_admin_member_governance_and_view_gate(active_service):
    service = active_service
    service.enable(OTHER)
    service.remember(OTHER, "偏好 简洁")

    no_admin = Harness(service, username="root")
    status, _ = no_admin.call(no_admin.api.h_admin_members)
    assert status == 403
    non_admin = Harness(service, username="alice", admin_usernames=("root",))
    status, _ = non_admin.call(non_admin.api.h_admin_members)
    assert status == 403

    admin = Harness(service, username="root", admin_usernames=("root",))
    status, payload = admin.call(admin.api.h_capabilities)
    assert status == "ok"
    assert payload["data"]["view_member_memories"] is False
    assert "admin.member.clear" in payload["data"]["nonce_required"]
    assert "admin.member.disable" in payload["data"]["nonce_required"]
    status, payload = admin.call(admin.api.h_admin_members)
    assert status == "ok"
    items = {item["user_key"]: item for item in payload["data"]["items"]}
    assert items[USER]["memories"] == 1
    assert items[OTHER]["memories"] == 1

    # 默认关闭正文查看：管理员只能看计数，内容端点返回 403。
    status, payload = admin.call(admin.api.h_admin_member_memories, USER)
    assert status == 403 and payload["error"] == "Forbidden"

    viewer = Harness(service, username="root", admin_usernames=("root",),
                     view_member_memories=True)
    status, payload = viewer.call(viewer.api.h_capabilities)
    assert status == "ok"
    assert payload["data"]["view_member_memories"] is True
    status, payload = viewer.call(viewer.api.h_admin_member_memories, USER)
    assert status == "ok"
    assert payload["data"]["items"][0]["content"] == "温柔一点"
    status, payload = viewer.call(
        viewer.api.h_admin_member_memories, quote(USER, safe=""))
    assert status == "ok"
    assert payload["data"]["items"][0]["content"] == "温柔一点"
    status, payload = viewer.call(viewer.api.h_admin_member_topics, USER)
    assert status == "ok" and payload["data"]["items"] == []
    status, payload = viewer.call(viewer.api.h_admin_member_tags, USER)
    assert status == "ok" and payload["data"]["items"] == []
    status, _ = viewer.call(viewer.api.h_admin_member_topics, "aiocqhttp:none")
    assert status == 404

    token = viewer.csrf("root")
    status, _ = viewer.call(viewer.api.h_admin_member_disable, OTHER)
    assert status == 403
    blocked = Harness(service, username="root", admin_usernames=("root",),
                      view_member_memories=True, webui_enabled=lambda: False)
    status, _ = blocked.call(
        blocked.api.h_admin_member_disable, OTHER,
        body={"csrf_token": blocked.csrf("root")})
    assert status == 403

    # 停用需要一次性 nonce：缺 nonce 或 target 不匹配都拒绝。
    status, _ = viewer.call(
        viewer.api.h_admin_member_disable, OTHER,
        body={"csrf_token": token})
    assert status == 403
    status, payload = viewer.call(
        viewer.api.h_nonce,
        body={"action": "admin.member.disable", "target": USER,
              "csrf_token": token})
    wrong_nonce = payload["data"]["nonce"]
    status, _ = viewer.call(
        viewer.api.h_admin_member_disable, OTHER,
        body={"csrf_token": token, "nonce": wrong_nonce})
    assert status == 403
    status, payload = viewer.call(
        viewer.api.h_nonce,
        body={"action": "admin.member.disable", "target": OTHER,
              "csrf_token": token})
    nonce = payload["data"]["nonce"]
    status, payload = viewer.call(
        viewer.api.h_admin_member_disable, OTHER,
        body={"csrf_token": token, "nonce": nonce})
    assert status == "ok", payload
    assert payload["data"]["disabled"] is True
    assert payload["data"]["failures"] == []
    assert service.user_state(OTHER)["enabled"] == 0
    status, _ = viewer.call(
        viewer.api.h_admin_member_disable, OTHER,
        body={"csrf_token": token, "nonce": nonce})
    assert status == 403

    status, _ = viewer.call(
        viewer.api.h_admin_member_clear, USER, body={"csrf_token": token})
    assert status == 403
    status, payload = viewer.call(
        viewer.api.h_nonce,
        body={"action": "admin.member.clear", "target": USER,
              "csrf_token": token})
    nonce = payload["data"]["nonce"]
    status, payload = viewer.call(
        viewer.api.h_admin_member_clear, USER,
        body={"csrf_token": token, "nonce": nonce})
    assert status == "ok", payload
    assert payload["data"]["cleared"] is True
    assert service.user_state(USER)["cleared_at"]
    assert service.store.count_memories(USER) == 0


def test_bad_inputs_validation(active_service):
    alice = Harness(active_service)
    alice.bind_alice(USER)
    token = alice.csrf()
    status, _ = alice.call(alice.api.h_me_memory, "abc")
    assert status == 400
    status, _ = alice.call(
        alice.api.h_me_settings, body={"csrf_token": token})
    assert status == 400
    status, _ = alice.call(
        alice.api.h_me_settings,
        body={"auto_history": "yes", "csrf_token": token})
    assert status == 400


def test_frontend_page_contract():
    page = ROOT / "views" / "feather-memory"
    assert (page / "index.html").is_file()
    html = (page / "index.html").read_text(encoding="utf-8")
    assert "./assets/" in html
    assets = list((page / "assets").glob("*.js"))
    assert assets, "Vite 构建产物缺失"
    bridge = (ROOT / "webui" / "src" / "api" / "bridge.ts").read_text(
        encoding="utf-8")
    assert "window.AstrBotPluginView" in bridge
    assert "apiGet" in bridge and "apiPost" in bridge
    sources = list((ROOT / "webui" / "src").rglob("*.vue"))
    assert len(sources) >= 6
    for source in sources:
        text = source.read_text(encoding="utf-8")
        assert "v-html" not in text
        assert "innerHTML" not in text
        # 插件页 iframe 沙箱没有 allow-modals / allow-popups / allow-same-origin，
        # 这些浏览器 API 会被静默拦截或抛错。
        for forbidden in ("window.confirm", "window.alert", "window.prompt",
                          "window.open", "target=\"_blank\""):
            assert forbidden not in text
    router = (ROOT / "webui" / "src" / "router.ts").read_text(encoding="utf-8")
    for path in ("/overview", "/memories", "/groups", "/members", "/topics",
                 "/settings", "/export"):
        assert path in router
    assert "createWebHashHistory" in router
    feather = (ROOT / "webui" / "src" / "api" / "feather.ts").read_text(
        encoding="utf-8")
    # 插件页桥接层会逐段编码，前端不得再对群键 encodeURIComponent。
    assert "encodeURIComponent(" not in feather
    assert "v1/admin/groups/${key}/" in feather
    assert "v1/admin/members/${key}/" in feather

    # 前端 JSON 输出不接触 cookies/localStorage。
    for source in (ROOT / "webui" / "src").rglob("*.ts"):
        text = source.read_text(encoding="utf-8")
        assert "localStorage" not in text
        assert "document.cookie" not in text
        for forbidden in ("window.confirm", "window.alert", "window.prompt",
                          "window.open"):
            assert forbidden not in text


def test_index_json_build_artifacts_parse():
    payload = json.loads((ROOT / "_conf_schema.json").read_text(encoding="utf-8"))
    assert payload["api_admin_usernames"]["type"] == "list"


def test_main_initialize_provides_service_and_web_routes(tmp_path, monkeypatch):
    import logging

    from data.plugins.astrbot_plugin_feather_memory import main
    from data.plugins.astrbot_plugin_feather_memory.adapters.host import StarTools
    from data.plugins.astrbot_plugin_feather_memory.adapters.memory_service import (
        FeatherMemoryService,
    )

    class Registry:
        def __init__(self):
            self.calls = []

        def provide(self, registrations):
            self.calls.append(registrations)

    class Ctx:
        def __init__(self):
            self.service = Registry()
            self.routes = []

        def register_web_api(self, route, handler, methods, desc):
            self.routes.append(route)

    monkeypatch.setattr(StarTools, "data_dir", tmp_path / "plugin_data" / "feather_memory")
    ctx = Ctx()
    plugin = main.FeatherMemoryPlugin(ctx, {"memory": {"enabled": True}})
    plugin.service.log = logging.getLogger("feather_memory.test_main")

    async def scenario():
        await plugin.initialize()
        try:
            assert ctx.service.calls
            contract, impl = ctx.service.calls[0]
            assert contract is FeatherMemoryService
            assert impl is not None
            assert "/feather_memory/v1/overview" in ctx.routes
            assert "/feather_memory/v1/me/export" in ctx.routes
        finally:
            await plugin.terminate()

    asyncio.run(scenario())
