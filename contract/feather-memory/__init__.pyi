"""`feather-memory` 插件服务契约类型 stub（供宿主发现与消费方参考）。"""
from typing import Any, Protocol

class FeatherMemoryService(Protocol):
    async def get_service_state(self) -> dict[str, Any]: ...
    async def get_user_state(
        self, user_key: str, conversation_scope: str = "private",
        group_id: str | None = None,
    ) -> dict[str, Any]: ...
    async def submit_reading(
        self, user_key: str, event: dict[str, Any], enrollment_notified: bool,
    ) -> dict[str, Any]: ...
    async def read_context(
        self, user_key: str, conversation_scope: str = "private",
        group_id: str | None = None,
    ) -> dict[str, Any] | None: ...
