"""羽忆插件服务契约：`feather-memory`。

供星羽塔罗通过 AstrBot `ctx.service` 调用；参数与返回值均为 JSON 可序列化类型。

本文件位于插件根目录、直接 import `astrbot`，是「只有 adapters/ 可以 import
astrbot」分层原则的唯一例外：AstrBot 按官方布局从插件根目录发现服务契约，
这里只放 `@service_contract` 与类型声明，不参与 core/app 运行时。
"""
from __future__ import annotations

from typing import Protocol

from astrbot.api.star import service_contract


@service_contract("feather-memory")
class FeatherMemoryService(Protocol):
    """羽忆为星羽塔罗提供的轻量记忆服务。"""

    async def get_service_state(self) -> dict:
        """返回服务状态与默认开关。

        Returns:
            含 `version`（字符串）、`auto_enroll`、`group_enabled`、
            `daily_tag_enabled`（布尔值）的字典。
        """
        ...

    async def get_user_state(
        self, user_key: str, conversation_scope: str = "private",
        group_id: str | None = None,
    ) -> dict:
        """返回指定作用域的用户或群聊注册状态。

        Args:
            user_key: 私聊用户键；群聊时为发言者用户键。
            conversation_scope: `private` 或 `group`。
            group_id: 群聊必填，传完整 `group_key`（`platform_id:escaped_group_id`）。

        Returns:
            含 `registered`、`enabled`、`auto_history`、`store_topic`（布尔值）、
            `context_valid_after`（UTC 时间戳或 `None`）、`scope` 的字典。
        """
        ...

    async def submit_reading(
        self, user_key: str, event: dict, enrollment_notified: bool,
    ) -> dict:
        """提交一次占卜事件并按作用域幂等写入。

        Args:
            user_key: 当前用户键（必须与 `event["user_key"]` 一致）。
            event: `reading_event` 字典形态；群聊事件带完整 `group_key` 的
                `group_id`，每日牌运事件带 `day_key` / `expires_at`。
            enrollment_notified: 首次私聊提示是否已由星羽成功发送并落账。

        Returns:
            含 `published`、`notice_needed`（布尔值）与 `reason`（字符串）的字典。
        """
        ...

    async def read_context(
        self, user_key: str, conversation_scope: str = "private",
        group_id: str | None = None,
    ) -> dict | None:
        """读取指定作用域的有效记忆上下文。

        Args:
            user_key: 私聊用户键；群聊时为发言者用户键（仅用于接口一致性）。
            conversation_scope: `private` 或 `group`。
            group_id: 群聊必填，传完整 `group_key`。

        Returns:
            无可用上下文时返回 `None`；否则返回含 `text`、`generated_at`、
            `expires_at`、`revision`、`scope`、`tags` 的字典。
        """
        ...
