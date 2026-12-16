"""羽忆插件服务契约与适配器。

只有本适配层接触 AstrBot 服务 API；core/ 与 app/ 保持纯 Python。
"""
from __future__ import annotations

import asyncio
from typing import Any, Protocol

from astrbot.api.star import service_contract

from ..app.service import MemoryService


@service_contract("feather-memory")
class FeatherMemoryService(Protocol):
    """星羽塔罗的轻量记忆扩展服务。"""

    async def get_service_state(self) -> dict:
        """返回 {"version", "auto_enroll", "group_enabled", "daily_tag_enabled"}。"""
        ...

    async def get_user_state(
        self, user_key: str, conversation_scope: str = "private",
        group_id: str | None = None,
    ) -> dict:
        """返回 {"registered", "enabled", "auto_history", "store_topic",
        "context_valid_after", "scope"}。"""
        ...

    async def submit_reading(
        self, user_key: str, event: dict, enrollment_notified: bool,
    ) -> dict:
        """返回 {"published", "notice_needed", "reason"}。"""
        ...

    async def read_context(
        self, user_key: str, conversation_scope: str = "private",
        group_id: str | None = None,
    ) -> dict | None:
        """返回 None 或 {"text", "generated_at", "expires_at", "revision",
        "scope", "tags"}。"""
        ...


class FeatherMemoryServiceAdapter:
    """把同步 MemoryService 薄封装为 async 插件服务实现。"""

    def __init__(self, service: MemoryService):
        self._service = service

    async def get_service_state(self) -> dict:
        return await asyncio.to_thread(self._service.service_state)

    async def get_user_state(
        self, user_key: str, conversation_scope: str = "private",
        group_id: str | None = None,
    ) -> dict:
        return await asyncio.to_thread(
            self._service.get_user_state_service,
            user_key, conversation_scope, group_id)

    async def submit_reading(
        self, user_key: str, event: dict, enrollment_notified: bool,
    ) -> dict:
        return await asyncio.to_thread(
            self._service.submit_reading_service,
            user_key, event, enrollment_notified)

    async def read_context(
        self, user_key: str, conversation_scope: str = "private",
        group_id: str | None = None,
    ) -> dict | None:
        return await asyncio.to_thread(
            self._service.read_context_service,
            user_key, conversation_scope, group_id)


def provide_service(context: Any, service: MemoryService) -> bool:
    """在 initialize() 内注册服务；失败只返回 False，不影响启动与文件兜底。"""
    try:
        registry = getattr(context, "service", None)
        provide = getattr(registry, "provide", None)
        if not callable(provide):
            return False
        provide((FeatherMemoryService, FeatherMemoryServiceAdapter(service)))
        return True
    except Exception:
        return False


__all__ = [
    "FeatherMemoryService",
    "FeatherMemoryServiceAdapter",
    "provide_service",
]
