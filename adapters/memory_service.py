"""羽忆插件服务适配器。

只有本模块接触 AstrBot 服务注册表；`core/` 与 `app/` 保持纯 Python。
服务契约声明位于根目录 `service_protocol.py`。
"""
from __future__ import annotations

import asyncio
from typing import Any

from ..app.service import MemoryService
from ..service_protocol import FeatherMemoryService


class FeatherMemoryServiceAdapter(FeatherMemoryService):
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
