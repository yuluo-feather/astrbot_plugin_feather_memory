"""羽忆 WebUI 后端的 AstrBot 路由适配层。

个人端点要求 Dashboard 登录 + 平台身份绑定 + CSRF；
管理员/群端点要求非空 `api_admin_usernames` 白名单 + CSRF，危险操作另需一次性 nonce。
"""
from __future__ import annotations

import inspect
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import unquote

from ..app.service import MemoryService
from ..app.webui_security import WebUIError, WebUISecurity
from ..core.identity import is_valid_group_key
from .host import PLUGIN_NAME, logger

NONCE_ACTIONS = (
    "me.memory.delete",
    "admin.group.clear",
    "admin.member.clear",
    "admin.member.disable",
)


def _required_text(value: object, name: str, *, limit: int = 256) -> str:
    if not isinstance(value, str) or not value.strip():
        raise WebUIError(400, "ValidationError", f"{name} is required")
    text = value.strip()
    if len(text) > limit:
        raise WebUIError(
            400, "ValidationError", f"{name} must be at most {limit} characters")
    return text


def _positive_int(value: object, name: str) -> int:
    if isinstance(value, bool):
        raise WebUIError(400, "ValidationError", f"{name} must be a positive integer")
    try:
        parsed = int(str(value))
    except (TypeError, ValueError):
        raise WebUIError(
            400, "ValidationError", f"{name} must be a positive integer") from None
    if parsed < 1:
        raise WebUIError(400, "ValidationError", f"{name} must be a positive integer")
    return parsed


def _optional_bool(value: object, name: str) -> bool | None:
    if value is None:
        return None
    if not isinstance(value, bool):
        raise WebUIError(400, "ValidationError", f"{name} must be a boolean")
    return value


class FeatherMemoryWebApi:
    def __init__(self, service: MemoryService, *,
                 admin_usernames: tuple[str, ...] = (),
                 webui_enabled: Callable[[], bool] | None = None,
                 view_member_memories: Callable[[], bool] | None = None,
                 security: WebUISecurity | None = None,
                 request_provider: Callable[[], Any] | None = None) -> None:
        self._service = service
        self._admin_usernames = tuple(admin_usernames)
        self._webui_enabled = webui_enabled or (lambda: True)
        self._view_member_memories = view_member_memories or (lambda: False)
        self._security = security or WebUISecurity(service.clock)
        self._request_provider = request_provider

    # ---- host plumbing -------------------------------------------------

    def _proxy(self) -> Any:
        if self._request_provider is not None:
            return self._request_provider()
        from astrbot.api.web import request
        return request

    def _username(self) -> str:
        username = getattr(self._proxy(), "username", None)
        if not isinstance(username, str) or not username.strip():
            raise WebUIError(401, "Unauthorized", "dashboard login required")
        return username.strip()

    def _is_admin(self, username: str) -> bool:
        return bool(self._admin_usernames) and username in self._admin_usernames

    def _require_admin(self, username: str) -> None:
        if not self._admin_usernames:
            raise WebUIError(
                403, "Forbidden", "admin endpoints require api_admin_usernames")
        if not self._is_admin(username):
            raise WebUIError(
                403, "Forbidden", "dashboard user is not in api_admin_usernames")

    def _require_webui(self) -> None:
        if not self._webui_enabled():
            raise WebUIError(403, "Forbidden", "webui writes are disabled")

    def _require_view_member_memories(self) -> None:
        if not self._view_member_memories():
            raise WebUIError(
                403, "Forbidden", "viewing member memories is disabled")

    async def _body(self) -> Mapping[str, object]:
        body = await self._proxy().json(default={})
        if body is None:
            return {}
        if not isinstance(body, Mapping):
            raise WebUIError(400, "ValidationError", "request body must be a JSON object")
        return body

    def _require_csrf(self, username: str, body: Mapping[str, object]) -> None:
        self._security.require_token(username, body.get("csrf_token"))

    def _require_binding(self, username: str) -> str:
        binding = self._service.binding_status(username)
        if not binding.get("bound"):
            raise WebUIError(
                403, "Forbidden", "identity binding is required")
        return str(binding["scope_key"])

    async def _run(self, operation: Callable[[], object]) -> object:
        try:
            result = operation()
            if inspect.isawaitable(result):
                result = await result
        except WebUIError as exc:
            return {
                "status": "error",
                "error": exc.error,
                "message": exc.message,
            }, exc.status
        except Exception as exc:
            logger.error(f"[羽忆 WebUI] 处理失败：{type(exc).__name__}")
            return {
                "status": "error",
                "error": "InternalError",
                "message": "internal error",
            }, 500
        return {"status": "ok", "data": result}

    # ---- registration --------------------------------------------------

    def register(self, context: object) -> bool:
        register = getattr(context, "register_web_api", None)
        if not callable(register):
            return False
        prefix = f"/{PLUGIN_NAME}/v1"
        routes = [
            (f"{prefix}/webui/capabilities", self.h_capabilities, ["GET"],
             "Feather Memory WebUI capabilities"),
            (f"{prefix}/ui/csrf", self.h_csrf, ["GET"],
             "Feather Memory CSRF token"),
            (f"{prefix}/ui/nonce", self.h_nonce, ["POST"],
             "Feather Memory confirmation nonce"),
            (f"{prefix}/overview", self.h_overview, ["GET"],
             "Feather Memory overview"),
            (f"{prefix}/me/memories", self.h_me_memories, ["GET"],
             "Feather Memory personal memories"),
            (f"{prefix}/me/memories/<memory_id>", self.h_me_memory, ["GET"],
             "Feather Memory personal memory detail"),
            (f"{prefix}/me/memories/<memory_id>/update", self.h_me_update, ["POST"],
             "Feather Memory update personal memory"),
            (f"{prefix}/me/memories/<memory_id>/delete", self.h_me_delete, ["POST"],
             "Feather Memory delete personal memory"),
            (f"{prefix}/me/topics", self.h_me_topics, ["GET"],
             "Feather Memory personal topics"),
            (f"{prefix}/me/tags", self.h_me_tags, ["GET"],
             "Feather Memory personal tags"),
            (f"{prefix}/me/settings", self.h_me_settings, ["POST"],
             "Feather Memory personal settings"),
            (f"{prefix}/me/export", self.h_me_export, ["GET"],
             "Feather Memory personal export"),
            (f"{prefix}/admin/groups", self.h_admin_groups, ["GET"],
             "Feather Memory admin groups"),
            (f"{prefix}/admin/groups/<group_key>/memories",
             self.h_admin_group_memories, ["GET"],
             "Feather Memory admin group memories"),
            (f"{prefix}/admin/groups/<group_key>/topics",
             self.h_admin_group_topics, ["GET"],
             "Feather Memory admin group topics"),
            (f"{prefix}/admin/groups/<group_key>/tags",
             self.h_admin_group_tags, ["GET"],
             "Feather Memory admin group tags"),
            (f"{prefix}/admin/groups/<group_key>/settings",
             self.h_admin_group_settings, ["POST"],
             "Feather Memory admin group settings"),
            (f"{prefix}/admin/groups/<group_key>/clear",
             self.h_admin_group_clear, ["POST"],
             "Feather Memory admin clear group"),
            (f"{prefix}/admin/members", self.h_admin_members, ["GET"],
             "Feather Memory admin members"),
            (f"{prefix}/admin/members/<user_key>/memories",
             self.h_admin_member_memories, ["GET"],
             "Feather Memory admin member memories"),
            (f"{prefix}/admin/members/<user_key>/topics",
             self.h_admin_member_topics, ["GET"],
             "Feather Memory admin member topics"),
            (f"{prefix}/admin/members/<user_key>/tags",
             self.h_admin_member_tags, ["GET"],
             "Feather Memory admin member tags"),
            (f"{prefix}/admin/members/<user_key>/disable",
             self.h_admin_member_disable, ["POST"],
             "Feather Memory admin disable member"),
            (f"{prefix}/admin/members/<user_key>/clear",
             self.h_admin_member_clear, ["POST"],
             "Feather Memory admin clear member"),
            (f"{prefix}/webui/binding", self.h_binding_status, ["GET"],
             "Feather Memory binding status"),
            (f"{prefix}/webui/binding", self.h_bind, ["POST"],
             "Feather Memory bind identity"),
            (f"{prefix}/webui/binding/unbind", self.h_unbind, ["POST"],
             "Feather Memory unbind identity"),
        ]
        for route, handler, methods, desc in routes:
            register(route, handler, methods, desc)
        return True

    # ---- common endpoints ---------------------------------------------

    async def h_capabilities(self) -> object:
        def operation() -> object:
            username = self._username()
            binding = self._service.binding_status(username)
            return {
                "webui": 1,
                "webui_enabled": bool(self._webui_enabled()),
                "admin": self._is_admin(username),
                "admin_configured": bool(self._admin_usernames),
                "view_member_memories": bool(
                    self._is_admin(username) and self._view_member_memories()),
                "bound": bool(binding.get("bound")),
                "csrf_required": True,
                "nonce_required": list(NONCE_ACTIONS),
            }
        return await self._run(operation)

    async def h_csrf(self) -> object:
        def operation() -> object:
            username = self._username()
            return self._security.issue_token(username)
        return await self._run(operation)

    async def h_nonce(self) -> object:
        async def operation() -> object:
            username = self._username()
            self._require_webui()
            body = await self._body()
            self._require_csrf(username, body)
            action = _required_text(body.get("action"), "action", limit=64)
            if action not in NONCE_ACTIONS:
                raise WebUIError(400, "ValidationError", "action is not supported")
            target = _required_text(body.get("target"), "target", limit=512)
            return self._security.issue_nonce(
                username, action=action, target=target)
        return await self._run(operation)

    async def h_binding_status(self) -> object:
        def operation() -> object:
            username = self._username()
            return self._service.binding_status(username)
        return await self._run(operation)

    async def h_bind(self) -> object:
        async def operation() -> object:
            username = self._username()
            self._require_webui()
            body = await self._body()
            self._require_csrf(username, body)
            code = _required_text(body.get("code"), "code", limit=16)
            result = self._service.consume_binding_code(username, code)
            if result == "invalid":
                raise WebUIError(
                    400, "ValidationError", "binding code is invalid or expired")
            if result in ("identity_bound", "already_bound"):
                raise WebUIError(409, "Conflict", "identity is already bound")
            return self._service.binding_status(username)
        return await self._run(operation)

    async def h_unbind(self) -> object:
        async def operation() -> object:
            username = self._username()
            self._require_webui()
            body = await self._body()
            self._require_csrf(username, body)
            self._service.unbind_identity(username)
            return {"bound": False}
        return await self._run(operation)

    # ---- personal endpoints -------------------------------------------

    async def h_overview(self) -> object:
        def operation() -> object:
            username = self._username()
            scope_key = self._require_binding(username)
            state = self._service.get_user_state_service(scope_key)
            topics = self._service.list_topics_payload(scope_key)
            tags = self._service.list_tags_payload(scope_key)
            data: dict[str, object] = {
                "bound": True,
                "bound_at": self._service.binding_status(username).get("bound_at"),
                "plugin_version": self._service.version,
                "enabled": state["enabled"],
                "auto_history": state["auto_history"],
                "store_topic": state["store_topic"],
                "memory_count": self._service.store.count_memories(scope_key),
                "topic_count": len(topics),
                "tag_count": len(tags),
                "tags": tags,
                "admin": self._is_admin(username),
            }
            if self._is_admin(username):
                data["group_count"] = len(self._service.admin_groups_payload())
            return data
        return await self._run(operation)

    async def h_me_memories(self) -> object:
        def operation() -> object:
            username = self._username()
            scope_key = self._require_binding(username)
            items = self._service.list_memories_payload(scope_key)
            return {"items": items, "total": len(items)}
        return await self._run(operation)

    async def h_me_memory(self, memory_id: str) -> object:
        def operation() -> object:
            username = self._username()
            scope_key = self._require_binding(username)
            parsed = _positive_int(memory_id, "memory_id")
            item = self._service.get_memory_payload(scope_key, parsed)
            if item is None:
                raise WebUIError(404, "NotFound", "memory not found")
            return item
        return await self._run(operation)

    async def h_me_update(self, memory_id: str) -> object:
        async def operation() -> object:
            username = self._username()
            self._require_webui()
            body = await self._body()
            self._require_csrf(username, body)
            scope_key = self._require_binding(username)
            parsed = _positive_int(memory_id, "memory_id")
            content = _required_text(body.get("content"), "content", limit=4000)
            code, truncated = self._service.update_memory(scope_key, parsed, content)
            if code == "missing":
                raise WebUIError(404, "NotFound", "memory not found")
            if code == "duplicate":
                raise WebUIError(409, "Conflict", "duplicate memory")
            if code == "empty":
                raise WebUIError(400, "ValidationError", "content is empty")
            item = self._service.get_memory_payload(scope_key, parsed)
            return {"memory": item, "truncated": truncated}
        return await self._run(operation)

    async def h_me_delete(self, memory_id: str) -> object:
        async def operation() -> object:
            username = self._username()
            self._require_webui()
            body = await self._body()
            self._require_csrf(username, body)
            scope_key = self._require_binding(username)
            parsed = _positive_int(memory_id, "memory_id")
            self._security.consume_nonce(
                username, action="me.memory.delete", target=str(parsed),
                nonce=body.get("nonce"))
            if not self._service.forget(scope_key, parsed):
                raise WebUIError(404, "NotFound", "memory not found")
            return {"id": parsed, "deleted": True}
        return await self._run(operation)

    async def h_me_topics(self) -> object:
        def operation() -> object:
            username = self._username()
            scope_key = self._require_binding(username)
            return {"items": self._service.list_topics_payload(scope_key)}
        return await self._run(operation)

    async def h_me_tags(self) -> object:
        def operation() -> object:
            username = self._username()
            scope_key = self._require_binding(username)
            return {"items": self._service.list_tags_payload(scope_key)}
        return await self._run(operation)

    async def h_me_settings(self) -> object:
        async def operation() -> object:
            username = self._username()
            self._require_webui()
            body = await self._body()
            self._require_csrf(username, body)
            scope_key = self._require_binding(username)
            auto_history = _optional_bool(body.get("auto_history"), "auto_history")
            store_topic = _optional_bool(body.get("store_topic"), "store_topic")
            if auto_history is None and store_topic is None:
                raise WebUIError(
                    400, "ValidationError", "auto_history or store_topic is required")
            result = self._service.update_user_settings(
                scope_key, auto_history=auto_history, store_topic=store_topic)
            if not result.get("ok"):
                code = str(result.get("code") or "error")
                if code == "auth_failed":
                    raise WebUIError(503, "StorageError", "auth refresh failed")
                raise WebUIError(409, "Conflict", code)
            return result
        return await self._run(operation)

    async def h_me_export(self) -> object:
        def operation() -> object:
            username = self._username()
            scope_key = self._require_binding(username)
            payload = self._service.export_payload(scope_key)
            if payload is None:
                raise WebUIError(404, "NotFound", "no memory data")
            return payload
        return await self._run(operation)

    # ---- admin group endpoints ----------------------------------------

    async def h_admin_groups(self) -> object:
        def operation() -> object:
            username = self._username()
            self._require_admin(username)
            return {"items": self._service.admin_groups_payload()}
        return await self._run(operation)

    @staticmethod
    def _group_key(group_key: str) -> str:
        key = _required_text(group_key, "group_key", limit=512)
        if not is_valid_group_key(key):
            decoded = unquote(key)
            if not is_valid_group_key(decoded):
                raise WebUIError(400, "ValidationError", "group_key is invalid")
            key = decoded
        return key

    async def h_admin_group_memories(self, group_key: str) -> object:
        def operation() -> object:
            username = self._username()
            self._require_admin(username)
            key = self._group_key(group_key)
            return {"items": self._service.admin_group_memories(key)}
        return await self._run(operation)

    async def h_admin_group_topics(self, group_key: str) -> object:
        def operation() -> object:
            username = self._username()
            self._require_admin(username)
            key = self._group_key(group_key)
            return {"items": self._service.admin_group_topics(key)}
        return await self._run(operation)

    async def h_admin_group_tags(self, group_key: str) -> object:
        def operation() -> object:
            username = self._username()
            self._require_admin(username)
            key = self._group_key(group_key)
            return {"items": self._service.admin_group_tags(key)}
        return await self._run(operation)

    async def h_admin_group_settings(self, group_key: str) -> object:
        async def operation() -> object:
            username = self._username()
            self._require_admin(username)
            self._require_webui()
            body = await self._body()
            self._require_csrf(username, body)
            key = self._group_key(group_key)
            enabled = _optional_bool(body.get("enabled"), "enabled")
            if enabled is None:
                raise WebUIError(400, "ValidationError", "enabled is required")
            if not self._service.admin_set_group_enabled(key, enabled):
                raise WebUIError(404, "NotFound", "group not found")
            return {"group_key": key, "enabled": enabled}
        return await self._run(operation)

    async def h_admin_group_clear(self, group_key: str) -> object:
        async def operation() -> object:
            username = self._username()
            self._require_admin(username)
            self._require_webui()
            body = await self._body()
            self._require_csrf(username, body)
            key = self._group_key(group_key)
            self._security.consume_nonce(
                username, action="admin.group.clear", target=key,
                nonce=body.get("nonce"))
            if not self._service.admin_clear_group(key):
                raise WebUIError(404, "NotFound", "group not found")
            return {"group_key": key, "cleared": True}
        return await self._run(operation)

    # ---- admin member endpoints ---------------------------------------

    @staticmethod
    def _member_key(user_key: str, service: MemoryService) -> str:
        key = _required_text(user_key, "user_key", limit=512)
        if not service.admin_member_exists(key):
            decoded = unquote(key)
            if decoded != key and service.admin_member_exists(decoded):
                key = decoded
        return key

    def _require_member(self, user_key: str) -> str:
        key = self._member_key(user_key, self._service)
        if not self._service.admin_member_exists(key):
            raise WebUIError(404, "NotFound", "member not found")
        return key

    async def h_admin_members(self) -> object:
        def operation() -> object:
            username = self._username()
            self._require_admin(username)
            return {"items": self._service.admin_members_payload()}
        return await self._run(operation)

    async def h_admin_member_memories(self, user_key: str) -> object:
        def operation() -> object:
            username = self._username()
            self._require_admin(username)
            self._require_view_member_memories()
            key = self._require_member(user_key)
            return {"items": self._service.admin_member_memories(key)}
        return await self._run(operation)

    async def h_admin_member_topics(self, user_key: str) -> object:
        def operation() -> object:
            username = self._username()
            self._require_admin(username)
            self._require_view_member_memories()
            key = self._require_member(user_key)
            return {"items": self._service.admin_member_topics(key)}
        return await self._run(operation)

    async def h_admin_member_tags(self, user_key: str) -> object:
        def operation() -> object:
            username = self._username()
            self._require_admin(username)
            self._require_view_member_memories()
            key = self._require_member(user_key)
            return {"items": self._service.admin_member_tags(key)}
        return await self._run(operation)

    async def h_admin_member_disable(self, user_key: str) -> object:
        async def operation() -> object:
            username = self._username()
            self._require_admin(username)
            self._require_webui()
            body = await self._body()
            self._require_csrf(username, body)
            key = self._require_member(user_key)
            self._security.consume_nonce(
                username, action="admin.member.disable", target=key,
                nonce=body.get("nonce"))
            result = self._service.admin_disable_member(key)
            if result is None:
                raise WebUIError(404, "NotFound", "member not found")
            removed, failures = result
            return {
                "user_key": key,
                "disabled": True,
                "removed_events": removed,
                "failures": failures,
            }
        return await self._run(operation)

    async def h_admin_member_clear(self, user_key: str) -> object:
        async def operation() -> object:
            username = self._username()
            self._require_admin(username)
            self._require_webui()
            body = await self._body()
            self._require_csrf(username, body)
            key = self._require_member(user_key)
            self._security.consume_nonce(
                username, action="admin.member.clear", target=key,
                nonce=body.get("nonce"))
            result = self._service.admin_clear_member(key)
            if result is None:
                raise WebUIError(404, "NotFound", "member not found")
            removed, failures = result
            return {
                "user_key": key,
                "cleared": True,
                "removed_events": removed,
                "failures": failures,
            }
        return await self._run(operation)


__all__ = ["FeatherMemoryWebApi"]
