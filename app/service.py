"""羽忆业务编排：服务租约、事件消费、context 重建、开关状态转换。

所有方法都是同步的，由宿主侧用 `asyncio.to_thread` 调用；
`core/` 与 `app/` 都不 import astrbot。
"""
from __future__ import annotations

import json
import os
import secrets
import threading
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from ..adapters.file_lock import LockTimeout
from ..adapters.memory_feed import (
    WRITE_ERROR,
    WRITE_TIMEOUT,
    WRITE_TOO_LARGE,
    WRITE_WRITTEN,
    MemoryFeed,
)
from ..adapters.sqlite_store import SqliteStore
from ..core.contracts import (
    ALLOWED_EVENT_KINDS,
    ALLOWED_SCOPES,
    AUTH_TTL_DAYS,
    CONTEXT_TTL_DAYS,
    LEASE_REFRESH_SECONDS,
    LEASE_TTL_SECONDS,
    SERVICE_EVENT_KINDS,
    SOURCE,
    Auth,
    Card,
    ContractError,
    Lease,
    MemoryContext,
    MemoryItem,
    ReadingEvent,
)
from ..core.export import build_export
from ..core.identity import escape_identity_part, hash_binding_code, user_key_hash
from ..core.ids import new_ulid
from ..core.merge import (
    EXPLICIT_LIMIT,
    DailyTagEntry,
    ExplicitEntry,
    TopicStat,
    compose_context,
)
from ..core.timeutil import add_days, add_seconds, format_ts, now_utc, parse_ts
from ..core.topics import TOPIC_KEYS

MAX_MEMORY_CHARS = 160
CLEAR_CONFIRM_SECONDS = 60
CLEANUP_INTERVAL_SECONDS = 3600
AUTH_REFRESH_INTERVAL_SECONDS = 86400
EXPORT_KEEP_COUNT = 5
BINDING_CODE_TTL_SECONDS = 600
DAILY_TAG_KEY = "daily_fortune"
DAILY_TAG_LABEL = "今日牌运"
DAILY_VALUE_MAX_CHARS = 120
DAILY_MAX_HORIZON_SECONDS = 48 * 3600

_CATEGORY_PREFIXES = (
    ("偏好", "preference"),
    ("背景", "background"),
    ("目标", "goal"),
)
_PREFIX_SEPARATORS = " ：:，,"


def _split_category_prefix(text: str) -> tuple[str | None, str]:
    """只有前缀后紧跟分隔符才算分类；否则整段都是内容。"""
    for prefix, category in _CATEGORY_PREFIXES:
        if not text.startswith(prefix) or len(text) == len(prefix):
            continue
        if text[len(prefix)] not in _PREFIX_SEPARATORS:
            continue
        rest = text[len(prefix) + 1:].lstrip(" ：:，,")
        return category, rest
    return None, text


def parse_memory_input(raw: str) -> tuple[str, str]:
    text = " ".join((raw or "").split())
    if not text:
        return "preference", ""
    category, content = _split_category_prefix(text)
    return (category or "preference"), content


def _service_str(data: dict, key: str, *, allow_empty: bool = False,
                 limit: int = 512) -> str:
    value = data.get(key)
    if value is None and allow_empty:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"event.{key} must be a string")
    if len(value) > limit:
        raise ValueError(f"event.{key} is too long")
    if not allow_empty and not value.strip():
        raise ValueError(f"event.{key} must not be empty")
    return value


def parse_service_event(payload: object) -> ReadingEvent:
    """解析服务通道事件；失败抛 ValueError，由调用方折叠为 published=false。"""
    if not isinstance(payload, dict):
        raise ValueError("event must be an object")
    platform_id = _service_str(payload, "platform_id", allow_empty=True, limit=128)
    user_key = _service_str(payload, "user_key", limit=512)
    if ":" in user_key:
        prefix = user_key.split(":", 1)[0]
        if prefix != escape_identity_part(platform_id):
            raise ValueError("event.user_key platform does not match platform_id")
    elif platform_id:
        raise ValueError("event.user_key must be 'platform:id'")
    scope = _service_str(payload, "conversation_scope", limit=16)
    if scope not in ALLOWED_SCOPES:
        raise ValueError(f"event.conversation_scope must be one of {ALLOWED_SCOPES}")
    kind = _service_str(payload, "kind", limit=16)
    if kind not in SERVICE_EVENT_KINDS:
        raise ValueError(f"event.kind must be one of {SERVICE_EVENT_KINDS}")
    created_at = _service_str(payload, "created_at", limit=64)
    created_moment = parse_ts(created_at)
    topic_key = _service_str(payload, "topic_key", allow_empty=True, limit=32)
    if topic_key and topic_key not in TOPIC_KEYS:
        raise ValueError("event.topic_key must be a fixed enum value")
    cards_raw = payload.get("cards")
    if not isinstance(cards_raw, list) or len(cards_raw) > 32:
        raise ValueError("event.cards must be a list of at most 32 cards")
    cards = []
    for card in cards_raw:
        if not isinstance(card, dict):
            raise ValueError("event.cards entries must be objects")
        card_id = _service_str(card, "id", limit=100)
        upright = card.get("upright")
        if not isinstance(upright, bool):
            raise ValueError("event.cards[].upright must be a boolean")
        cards.append(Card(id=card_id, upright=upright))
    group_id = _service_str(payload, "group_id", allow_empty=True, limit=512)
    day_key = _service_str(payload, "day_key", allow_empty=True, limit=16)
    expires_at = _service_str(payload, "expires_at", allow_empty=True, limit=64)
    if scope == "group":
        if not group_id or ":" not in group_id or group_id != group_id.strip():
            raise ValueError("group events require full group_key in group_id")
    if kind == "daily":
        if len(day_key) != 8 or not day_key.isdigit():
            raise ValueError("daily events require day_key YYYYMMDD")
        if not expires_at:
            raise ValueError("daily events require expires_at")
        expires_moment = parse_ts(expires_at)
        if expires_moment <= created_moment:
            raise ValueError("daily expires_at must be after created_at")
        if (expires_moment - created_moment).total_seconds() > DAILY_MAX_HORIZON_SECONDS:
            raise ValueError("daily expires_at horizon is too far")
    spirit_line_present = payload.get("spirit_line_present", False)
    if not isinstance(spirit_line_present, bool):
        raise ValueError("event.spirit_line_present must be a boolean")
    return ReadingEvent(
        event_id=_service_str(payload, "event_id", limit=200),
        created_at=created_at,
        source_version=_service_str(payload, "source_version", limit=100),
        platform_id=platform_id,
        user_key=user_key,
        conversation_scope=scope,
        kind=kind,
        spread=_service_str(payload, "spread", limit=100),
        cards=tuple(cards),
        topic_key=topic_key if kind != "daily" else "",
        spirit_line_present=spirit_line_present,
        group_id=group_id if scope == "group" else "",
        day_key=day_key if kind == "daily" else "",
        expires_at=expires_at if kind == "daily" else "",
    )


def normalize_content(content: str) -> str:
    """去重键与渲染清洗保持一致：折叠空白，并去掉句末的「。；; 」。"""
    return " ".join(content.split()).rstrip("。；; ")


def has_meaningful_text(content: str) -> bool:
    """至少一个字母 / 数字 / 汉字；纯标点或纯符号不算可记录内容。"""
    return any(char.isalnum() for char in content)


def prepare_memory_text(content: str) -> tuple[str, bool, bool]:
    """折叠空白并截到 160 字；前导符号吃满窗口时从第一个有效字符开始。

    返回 (存库文本, 是否截断, 是否有可记录文字)。
    """
    text = " ".join((content or "").split())
    if not text:
        return "", False, False
    truncated = len(text) > MAX_MEMORY_CHARS
    window = text[:MAX_MEMORY_CHARS]
    if not has_meaningful_text(window):
        first = next((index for index, char in enumerate(text) if char.isalnum()), None)
        if first is None:
            return "", truncated, False
        window = text[first:first + MAX_MEMORY_CHARS]
    return window, truncated, True


class _NullLog:
    """没有注入宿主 logger 时的静默兜底；运行时代码不依赖标准库 logging。"""

    def info(self, template: str, *args: object) -> None:
        return None

    def warning(self, template: str, *args: object) -> None:
        return None

    def error(self, template: str, *args: object) -> None:
        return None

    def exception(self, template: str, *args: object) -> None:
        return None


class MemoryService:
    def __init__(self, store: SqliteStore, feed: MemoryFeed, *,
                 global_enabled: bool, version: str,
                 clock: Callable[[], datetime] = now_utc,
                 log: Any = None,
                 instance_id: str | None = None,
                 min_topic_count: int = 1,
                 auto_enroll: bool = True,
                 flavor_enabled: bool = True,
                 group_enabled: bool = True,
                 daily_tag_enabled: bool = True):
        self.store = store
        self.feed = feed
        self.global_enabled = global_enabled
        self.version = version
        self.min_topic_count = 2 if int(min_topic_count) >= 2 else 1
        self.auto_enroll = bool(auto_enroll)
        self.flavor_enabled = bool(flavor_enabled)
        self.group_enabled = bool(group_enabled)
        self.daily_tag_enabled = bool(daily_tag_enabled)
        self.clock = clock
        self.log = log if log is not None else _NullLog()
        self.instance_id = instance_id or new_ulid(clock())
        self.started_at = format_ts(clock())
        self._state = "new"
        self._lifecycle_lock = threading.Lock()
        self._state_lock = threading.RLock()
        self._transition_hook: Callable[[], None] | None = None
        self._last_lease: datetime | None = None
        self._last_cleanup: datetime | None = None
        self._last_auth_refresh: datetime | None = None
        self._last_stats: dict | None = None
        self._clear_pending: dict[str, datetime] = {}

    @property
    def source(self) -> str:
        return f"{SOURCE}/{self.version}"

    @staticmethod
    def _tag(user_key: str) -> str:
        """日志只留身份摘要前 8 位，不打完整 uid。"""
        return user_key_hash(user_key)[:8]

    @staticmethod
    def _context_cutoff(user: dict) -> str:
        """授权里的 context 时间门槛：清空 / 停用中较晚的一个，精确到秒。"""
        latest: datetime | None = None
        for key in ("cleared_at", "disabled_at"):
            value = user.get(key) or ""
            if not value:
                continue
            try:
                moment = parse_ts(value)
            except ValueError:
                continue
            if latest is None or moment > latest:
                latest = moment
        return format_ts(latest) if latest is not None else ""

    @contextmanager
    def _state_transition(self):
        """进程内 RLock + 跨进程 state.lock；锁序 state → context。"""
        with self._state_lock:
            with self.feed.state_lock():
                if self._transition_hook is not None:
                    self._transition_hook()
                yield

    # ---- lifecycle -----------------------------------------------------

    def startup(self) -> None:
        self.store.initialize()
        now = self.clock()
        if self.global_enabled:
            # 先对账授权（含墓碑），再暴露租约的 auto_enroll，避免旧停用用户被误提示。
            self.refresh_auth_all(now)
            self._refresh_lease(now)
            self.consume_pending(now)
            self.rebuild_all_contexts(now)
        self.cleanup(now)
        self._state = "started"
        self.log.info(
            "启动完成：全局=%s，用户=%d，待处理事件=%d，租约=%s，实例=%s",
            "开" if self.global_enabled else "关",
            len(self.store.all_users()),
            len(self.feed.iter_events()),
            "有效" if self.global_enabled and self._lease_ok(now) else "无",
            self.instance_id[:8],
        )

    def shutdown(self) -> None:
        with self._lifecycle_lock:
            self._state = "stopped"
            try:
                self.feed.delete_lease(self.instance_id)
            except (OSError, LockTimeout) as exc:
                self.log.warning("租约删除失败：%s", exc)

    def tick(self) -> None:
        if self._state != "started":
            return
        now = self.clock()
        if self.global_enabled:
            if (self._last_lease is None
                    or (now - self._last_lease).total_seconds() >= LEASE_REFRESH_SECONDS):
                self._refresh_lease(now)
            self.consume_pending(now)
            if (self._last_auth_refresh is None
                    or (now - self._last_auth_refresh).total_seconds()
                    >= AUTH_REFRESH_INTERVAL_SECONDS):
                self.refresh_auth_all(now)
        if (self._last_cleanup is None
                or (now - self._last_cleanup).total_seconds() >= CLEANUP_INTERVAL_SECONDS):
            self.cleanup(now)

    # ---- lease ---------------------------------------------------------

    def _refresh_lease(self, now: datetime) -> None:
        lease = Lease(
            instance_id=self.instance_id,
            started_at=self.started_at,
            refreshed_at=format_ts(now),
            expires_at=format_ts(add_seconds(now, LEASE_TTL_SECONDS)),
            source=self.source,
            auto_enroll=self.auto_enroll,
        )
        with self._lifecycle_lock:
            # 关闭与刷新互斥：已经进入线程池的 tick 不得在 shutdown 删租约后写回。
            if self._state == "stopped":
                return
            try:
                self.feed.write_lease(lease)
            except (OSError, ContractError, LockTimeout) as exc:
                self.log.warning("羽忆租约写入失败：%s", exc)
                return
        self._last_lease = now

    def _lease_ok(self, now: datetime) -> bool:
        lease = self.feed.read_lease()
        return lease is not None and lease.is_valid(now)

    # ---- event consumption --------------------------------------------

    def consume_pending(self, now: datetime | None = None) -> int:
        now = now or self.clock()
        if not self._lease_ok(now):
            return 0
        affected: set[str] = set()
        consumed = 0
        for path in self.feed.iter_events():
            try:
                event = self.feed.read_event(path)
            except ContractError as exc:
                self.log.warning("丢弃损坏事件 %s：%s", path.name, exc)
                self._delete_event(path)
                continue
            except OSError as exc:
                self.log.warning("读取事件 %s 失败：%s", path.name, exc)
                continue

            try:
                event = self._check_event(event, now)
            except Exception as exc:  # 校验/登记故障：保留文件，下次重试
                self.log.error("校验事件 %s 失败：%s", event.event_id, exc)
                continue
            if event is None:
                self._delete_event(path)
                continue

            try:
                result = self.store.insert_reading_guarded(event, now)
            except Exception as exc:  # SQLite 故障：保留文件，下次重试
                self.log.error("写入事件 %s 失败：%s", event.event_id, exc)
                continue

            if result == "stale":
                self.log.info("丢弃事件 %s：用户已关闭或在清空之前", event.event_id)
                self._delete_event(path)
                continue
            if result == "inserted":
                consumed += 1
                affected.add(event.user_key)
                try:
                    self.store.purge_readings(event.user_key, now)
                except Exception as exc:
                    self.log.warning("清理旧占卜记录失败：%s", exc)
            else:
                self.log.info("重复事件 %s：已入库，直接删除文件", event.event_id)
            self._delete_event(path)

        if consumed:
            self.log.info("消费事件 %d 条，涉及用户 %d 个", consumed, len(affected))
        for user_key in sorted(affected):
            self.rebuild_context(user_key, now)
        return consumed

    def _check_event(self, event: ReadingEvent, now: datetime) -> ReadingEvent | None:
        if event.conversation_scope != "private":
            self.log.info("丢弃非私聊事件 %s", event.event_id)
            return None
        if event.kind not in ALLOWED_EVENT_KINDS:
            self.log.info("丢弃不支持的事件类型 %s：%s", event.event_id, event.kind)
            return None
        user = self.store.get_user(event.user_key)
        if user is None:
            if not self.auto_enroll:
                self.log.info("丢弃事件 %s：用户无记录且未启用自动登记", event.event_id)
                return None
            enrolled = self.store.enroll_user(event.user_key, now)
            user = self.store.get_user(event.user_key)
            if user is None:
                self.log.info("丢弃事件 %s：用户无记录", event.event_id)
                return None
            if enrolled:
                self._try_refresh_auth(event.user_key, now)
                self.log.info("首次事件登记：user=%s", self._tag(event.user_key))
        if not user["enabled"]:
            auth = self.feed.read_auth(user_key_hash(event.user_key))
            if auth is None or auth.auto_history or auth.store_topic:
                self._try_refresh_auth(event.user_key, now)
            self.log.info("丢弃事件 %s：用户总开关关闭", event.event_id)
            return None
        if not user["auto_history"]:
            self.log.info("丢弃事件 %s：自动历史关闭（数据库）", event.event_id)
            return None
        digest = user_key_hash(event.user_key)
        auth = self.feed.read_auth(digest)
        if auth is None:
            # 授权文件可再生成；启动对账之外的单次丢失在这里补一次。
            self._try_refresh_auth(event.user_key, now)
            auth = self.feed.read_auth(digest)
        if auth is None:
            self.log.info("丢弃事件 %s：授权缺失或损坏", event.event_id)
            return None
        if not auth.is_valid(now):
            self.log.info("丢弃事件 %s：授权已过期", event.event_id)
            return None
        if not auth.auto_history:
            self.log.info("丢弃事件 %s：自动历史关闭（授权）", event.event_id)
            return None
        if auth.user_key_hash != digest:
            self.log.info("丢弃事件 %s：授权身份不匹配", event.event_id)
            return None
        for cutoff in (user.get("cleared_at") or "", user.get("disabled_at") or ""):
            if not cutoff:
                continue
            try:
                if parse_ts(event.created_at) <= parse_ts(cutoff):
                    self.log.info("丢弃事件 %s：早于清空或停用时间", event.event_id)
                    return None
            except ValueError:
                self.log.info("丢弃事件 %s：清空/停用时间不可解析", event.event_id)
                return None
        if not user["store_topic"] and event.topic_key:
            return replace(event, topic_key="")
        return event

    def _delete_event(self, path) -> None:
        try:
            self.feed.delete_event(path)
        except OSError as exc:
            self.log.warning("删除事件文件 %s 失败：%s", path.name, exc)

    # ---- context -------------------------------------------------------

    def _drop_context(self, user_key: str, now: datetime) -> bool:
        """删除 context；删不掉就改写成已过期，仍不行才置 dirty。"""
        digest = user_key_hash(user_key)
        if self.feed.delete_context(digest):
            return True
        if self.feed.expire_context(digest):
            self.store.set_context_dirty(user_key, True, now)
            self.log.warning("context 删除失败（已改写为过期）：user=%s", user_key)
            return True
        self.store.set_context_dirty(user_key, True, now)
        self.log.warning("context 删除失败（已置 dirty）：user=%s", user_key)
        return False

    def _drop_context_guarded(self, user_key: str, now: datetime,
                              guard: Callable[[], bool]) -> str:
        """锁内复查 guard 后再删；guard 失败时不动新 context。"""
        status = self.feed.delete_context_if(user_key_hash(user_key), guard)
        if status in ("deleted", "skipped"):
            return status
        self.store.set_context_dirty(user_key, True, now)
        self.log.warning("context 删除失败（已置 dirty）：user=%s", user_key)
        return "error"

    def rebuild_context(self, user_key: str, now: datetime | None = None) -> str:
        now = now or self.clock()
        digest = user_key_hash(user_key)
        user = self.store.get_user(user_key)
        if user is None:
            return "missing"
        snapshot = int(user["context_revision"])
        if not user["enabled"]:
            def still_disabled() -> bool:
                fresh = self.store.get_user(user_key)
                return bool(fresh and not fresh["enabled"]
                            and int(fresh["context_revision"]) == snapshot)

            status = self._drop_context_guarded(user_key, now, still_disabled)
            if status == "skipped":
                return "superseded"
            if status == "deleted":
                if not self.store.clear_dirty_if_revision(
                        user_key, snapshot, now, require_enabled=False):
                    self.store.set_context_dirty(user_key, True, now)
                    return "superseded"
            return "disabled"

        explicit = self.store.list_memories(user_key, now, limit=EXPLICIT_LIMIT)
        stats = self.store.topic_stats(user_key, now)
        suppressed = self.store.suppressed_topics(user_key)
        stats = [topic for topic in stats if topic.topic_key not in suppressed
                 and topic.count >= self.min_topic_count]
        items, text = compose_context(explicit, stats)

        if not items:
            def still_empty() -> bool:
                fresh = self.store.get_user(user_key)
                return bool(fresh and fresh["enabled"]
                            and int(fresh["context_revision"]) == snapshot)

            status = self._drop_context_guarded(user_key, now, still_empty)
            if status == "skipped":
                return "superseded"
            if status == "deleted":
                if not self.store.clear_dirty_if_revision(user_key, snapshot, now):
                    self.store.set_context_dirty(user_key, True, now)
                    return "superseded"
            return "empty"

        context = MemoryContext(
            revision=int(user["context_revision"]),
            generated_at=format_ts(now),
            expires_at=format_ts(add_days(now, CONTEXT_TTL_DAYS)),
            source=self.source,
            scope="private",
            items=tuple(MemoryItem(kind=item.kind, text=item.text) for item in items),
            text=text,
        )

        def still_current() -> bool:
            # 锁内复查：关闭 / 清空 / 新数据变更后，旧快照不得把 context 写回来。
            fresh = self.store.get_user(user_key)
            return bool(fresh and fresh["enabled"]
                        and int(fresh["context_revision"]) == context.revision)

        try:
            result = self.feed.write_context(digest, context, guard=still_current)
        except OSError as exc:
            self.log.warning("context 写入异常：%s", exc)
            result = WRITE_ERROR
        if result == WRITE_WRITTEN:
            if self.store.clear_dirty_if_revision(user_key, context.revision, now):
                if user.get("context_dirty"):
                    self.log.info("重建 dirty context(%s) revision=%d",
                                  self._tag(user_key), context.revision)
            else:
                result = "superseded"
                self.log.info("context 写入被新 revision 超越(%s) revision=%d",
                              self._tag(user_key), context.revision)
        elif result in (WRITE_TIMEOUT, WRITE_ERROR, WRITE_TOO_LARGE):
            self.store.set_context_dirty(user_key, True, now)
            self.log.warning("context 写入失败（%s）：user=%s", result, user_key)
        return result

    def rebuild_all_contexts(self, now: datetime | None = None) -> None:
        now = now or self.clock()
        seen: set[str] = set()
        for user in self.store.all_users(enabled_only=True) + self.store.dirty_users():
            user_key = user["user_key"]
            if user_key in seen:
                continue
            seen.add(user_key)
            self.rebuild_context(user_key, now)

    # ---- auth ----------------------------------------------------------

    def refresh_auth(self, user_key: str, now: datetime | None = None) -> bool:
        with self._state_transition():
            return self._refresh_auth_impl(user_key, now or self.clock())

    def _try_refresh_auth(self, user_key: str, now: datetime) -> bool:
        try:
            return self.refresh_auth(user_key, now)
        except (LockTimeout, OSError):
            self.log.warning("授权刷新跳过：状态锁不可用 user=%s", self._tag(user_key))
            return False

    def _refresh_auth_impl(self, user_key: str, now: datetime) -> bool:
        # 调用方必须已持有状态转换锁。停用用户写「墓碑」而不是删除授权文件：
        # 文件存在但两个开关都为 false，星羽据此不投递，也不会触发首次提示。
        digest = user_key_hash(user_key)
        user = self.store.get_user(user_key)
        if user is None:
            return False
        enabled = bool(user["enabled"])
        auth = Auth(
            user_key_hash=digest,
            generated_at=format_ts(now),
            expires_at=format_ts(add_days(now, AUTH_TTL_DAYS)),
            auto_history=bool(user["auto_history"]) if enabled else False,
            store_topic=bool(user["store_topic"]) if enabled else False,
            source=self.source,
            context_valid_after=self._context_cutoff(user),
        )
        try:
            self.feed.write_auth(auth)
        except (OSError, ContractError, LockTimeout) as exc:
            self.log.warning("授权文件写入失败：%s", exc)
            return False
        return True

    def refresh_auth_all(self, now: datetime | None = None) -> None:
        now = now or self.clock()
        for user in self.store.all_users():
            self._try_refresh_auth(user["user_key"], now)
        self._last_auth_refresh = now

    # ---- cleanup -------------------------------------------------------

    def cleanup(self, now: datetime | None = None) -> None:
        now = now or self.clock()
        try:
            removed = self.feed.cleanup(now)
            if any(removed.values()):
                self.log.info("清扫：%s", removed)
        except Exception as exc:
            self.log.warning("共享目录清扫失败：%s", exc)
        for user in self.store.all_users():
            try:
                self.store.purge_readings(user["user_key"], now)
            except Exception as exc:
                self.log.warning("清理占卜记录失败：%s", exc)
            if not user["enabled"]:
                # 停用用户只补墓碑，不删授权；缺文件时由每小时维护补写。
                digest = user_key_hash(user["user_key"])
                if self.feed.read_auth(digest) is None:
                    if not self._try_refresh_auth(user["user_key"], now):
                        self.log.warning("补写授权墓碑失败：user=%s",
                                         self._tag(user["user_key"]))
                try:
                    self.feed.remove_events_for_user(user["user_key"])
                except OSError as exc:
                    self.log.warning("重试清理事件失败：%s", exc)
        if self.global_enabled:
            for user in self.store.dirty_users():
                self.rebuild_context(user["user_key"], now)
        try:
            removed_tags = self.store.delete_expired_tags(now)
            if removed_tags:
                self.log.info("清理过期标签 %d 条", removed_tags)
            self.store.prune_binding_codes(now)
        except Exception as exc:
            self.log.warning("清理标签或绑定码失败：%s", exc)
        self._last_cleanup = now
        stats = self.stats()
        if stats != self._last_stats:
            self.log.info("统计：%s", stats)
            self._last_stats = stats

    def stats(self) -> dict:
        """只读统计，不设上限、不影响行为。"""
        users = self.store.all_users()
        return {
            "users": len(users),
            "enabled": sum(1 for user in users if user["enabled"]),
            "dirty": len(self.store.dirty_users()),
            "memories": self.store.count_memories_all(),
            "readings": self.store.count_readings_all(),
            **{f"files_{key}": value for key, value in self.feed.counts().items()},
        }

    # ---- state transitions --------------------------------------------

    def user_state(self, user_key: str) -> dict | None:
        return self.store.get_user(user_key)

    def enable(self, user_key: str) -> dict:
        """一键开启：总开关 + 自动历史 + 主题记录，只写一次授权。"""
        with self._state_transition():
            now = self.clock()
            user = self.store.ensure_user(user_key, now)
            self.store.set_user_flags(
                user_key, now, enabled=1, auto_history=1, store_topic=1)
            auth_ok = self._refresh_auth_impl(user_key, now)
            self.rebuild_context(user_key, now)
            self.log.info("开关：enable-all(%s)", self._tag(user_key))
            result = dict(self.store.get_user(user_key) or user)
            result["auth_ok"] = auth_ok
            return result

    def enable_auto(self, user_key: str) -> str:
        with self._state_transition():
            now = self.clock()
            code = self.store.set_flag_if_enabled(user_key, now, auto_history=1)
            if code != "ok":
                return code
            if not self._refresh_auth_impl(user_key, now):
                return "auth_failed"
            self.rebuild_context(user_key, now)
            self.log.info("开关：auto(%s)=1", self._tag(user_key))
            return "ok"

    def enable_topic(self, user_key: str) -> str:
        with self._state_transition():
            now = self.clock()
            code = self.store.set_flag_if_enabled(
                user_key, now, store_topic=1, require_auto=True)
            if code != "ok":
                return code
            if not self._refresh_auth_impl(user_key, now):
                return "auth_failed"
            self.rebuild_context(user_key, now)
            self.log.info("开关：topic(%s)=1", self._tag(user_key))
            return "ok"

    def disable_auto(self, user_key: str) -> str:
        """只关自动历史；主题记录与已存数据不动。"""
        with self._state_transition():
            now = self.clock()
            user = self.store.get_user(user_key)
            if user is None:
                return "missing"
            self.store.set_user_flags(user_key, now, auto_history=0)
            auth_ok = True
            if user["enabled"]:
                auth_ok = self._refresh_auth_impl(user_key, now)
            self.log.info("开关：auto(%s)=0", self._tag(user_key))
            return "ok" if auth_ok else "auth_failed"

    def disable_topic(self, user_key: str) -> str:
        """只关主题记录；自动历史与已存数据不动。"""
        with self._state_transition():
            now = self.clock()
            user = self.store.get_user(user_key)
            if user is None:
                return "missing"
            self.store.set_user_flags(user_key, now, store_topic=0)
            auth_ok = True
            if user["enabled"]:
                auth_ok = self._refresh_auth_impl(user_key, now)
            self.log.info("开关：topic(%s)=0", self._tag(user_key))
            return "ok" if auth_ok else "auth_failed"

    def _cleanup_context_and_events(self, user_key: str,
                                    now: datetime) -> tuple[int, list[str]]:
        """删除 context 与待处理事件；授权由调用方决定写墓碑或保持原状。"""
        failures: list[str] = []
        context_ok = False
        for _ in range(2):
            if self._drop_context(user_key, now):
                context_ok = True
                break
        if not context_ok:
            failures.append("context")

        removed = 0
        try:
            removed = self.feed.remove_events_for_user(user_key)
        except OSError as exc:
            self.log.warning("清理待处理事件失败：%s", exc)
            failures.append("events")

        if failures:
            self.log.warning("共享文件清理未完成：%s user=%s",
                             failures, self._tag(user_key))
        return removed, failures

    def _remove_export_row(self, user_key: str, name: str) -> None:
        try:
            self.store.remove_export(user_key, name)
        except Exception as exc:
            self.log.warning("删除导出索引失败：%s", exc)

    def _delete_export_file(self, directory: Path, name: str) -> bool:
        """删文件成功或本就不存在返回 True；IO 失败返回 False 并保留索引行。"""
        if Path(name).name != name:
            return True
        try:
            (directory / name).unlink()
        except FileNotFoundError:
            return True
        except OSError as exc:
            self.log.warning("删除导出文件失败：%s", exc)
            return False
        return True

    def _cleanup_exports(self, user_key: str, failures: list[str]) -> None:
        """清空时一并删除该用户导出到 exports/ 的副本。"""
        try:
            names = self.store.list_exports(user_key)
        except Exception as exc:
            self.log.warning("导出索引读取失败：%s", exc)
            failures.append("exports")
            return
        directory = self.store.path.parent / "exports"
        failed = False
        for name in names:
            if self._delete_export_file(directory, name):
                self._remove_export_row(user_key, name)
            else:
                failed = True
        if failed:
            failures.append("exports")

    def disable(self, user_key: str) -> tuple[int, list[str]]:
        with self._state_transition():
            now = self.clock()
            self.store.ensure_user(user_key, now)
            self.store.disable_user(user_key, now)
            removed, failures = self._cleanup_context_and_events(user_key, now)
            if not self._refresh_auth_impl(user_key, now):
                failures.append("auth")
            self.log.info("开关：disable(%s)，清理事件 %d 条",
                          self._tag(user_key), removed)
            return removed, failures

    def clear(self, user_key: str) -> tuple[int, list[str]]:
        with self._state_transition():
            now = self.clock()
            self.store.ensure_user(user_key, now)
            self.store.clear_user_data(user_key, now)
            removed, failures = self._cleanup_context_and_events(user_key, now)
            self._cleanup_exports(user_key, failures)
            # 清空后刷新一次授权并写入 context 时间门槛；开关与启用状态保持原值。
            if not self._refresh_auth_impl(user_key, now):
                failures.append("auth")
            self._clear_pending.pop(user_key, None)
            self.log.info("开关：clear(%s)，清理事件 %d 条",
                          self._tag(user_key), removed)
            return removed, failures

    def request_clear(self, user_key: str) -> None:
        self._clear_pending[user_key] = self.clock()

    def confirm_clear(self, user_key: str) -> list[str] | None:
        started = self._clear_pending.pop(user_key, None)
        if started is None:
            return None
        if (self.clock() - started).total_seconds() > CLEAR_CONFIRM_SECONDS:
            return None
        _, failures = self.clear(user_key)
        return failures

    def remember(self, user_key: str, raw: str) -> tuple[int, bool]:
        category, content = parse_memory_input(raw)
        content, truncated, meaningful = prepare_memory_text(content)
        if not meaningful:
            return 0, False
        with self._state_transition():
            now = self.clock()
            user = self.store.ensure_user(user_key, now)
            if not user["enabled"]:
                self.store.set_user_flags(user_key, now, enabled=1)
            self._refresh_auth_impl(user_key, now)
            memory_id = self.store.save_memory(
                user_key, category, content, normalize_content(content), now)
            self.rebuild_context(user_key, now)
            self.log.info("记忆：save(%s) #%d", self._tag(user_key), memory_id)
            return memory_id, truncated

    def forget(self, user_key: str, memory_id: int) -> bool:
        with self._state_transition():
            now = self.clock()
            if not self.store.remove_memory(user_key, memory_id, now):
                return False
            self._refresh_auth_impl(user_key, now)
            self._drop_context(user_key, now)
            self.rebuild_context(user_key, now)
            self.log.info("记忆：forget(%s) #%d", self._tag(user_key), memory_id)
            return True

    def update_memory(self, user_key: str, memory_id: int,
                      raw: str) -> tuple[str, bool]:
        text = " ".join((raw or "").split())
        category_hint, text = _split_category_prefix(text)
        text, truncated, meaningful = prepare_memory_text(text)
        if not meaningful:
            return "empty", False
        with self._state_transition():
            now = self.clock()
            old = self.store.get_memory(user_key, memory_id)
            if old is None:
                return "missing", False
            category = category_hint or old["category"]
            code = self.store.update_memory(
                user_key, memory_id, category, text,
                normalize_content(text), now)
            if code != "ok":
                return code, False
            self._drop_context(user_key, now)
            self.rebuild_context(user_key, now)
            self.log.info("记忆：update(%s) #%d", self._tag(user_key), memory_id)
            return "ok", truncated

    # ---- read models ---------------------------------------------------

    def list_display(self, user_key: str) -> tuple[list[ExplicitEntry], list[TopicStat]]:
        now = self.clock()
        if self.store.get_user(user_key) is None:
            return [], []
        memories = self.store.list_memories(user_key, now, limit=10)
        stats = self.store.topic_stats(user_key, now)
        suppressed = self.store.suppressed_topics(user_key)
        return memories, [topic for topic in stats if topic.topic_key not in suppressed]

    def export_data(self, user_key: str) -> tuple[Path, dict] | None:
        """把本人数据写到 plugin_data/feather_memory/exports/；无记录返回 None。"""
        now = self.clock()
        with self._state_transition():
            user = self.store.get_user(user_key)
            if user is None:
                return None
            memories = self.store.list_memories(user_key, now, limit=None)
            suppressed = self.store.suppressed_topics(user_key)
            topics = [topic for topic in self.store.topic_stats(user_key, now)
                      if topic.topic_key not in suppressed]
            tags = self._tags_for_export("private", user_key, now)
            payload = build_export(
                exported_at=format_ts(now),
                plugin_version=self.version,
                enabled=bool(user["enabled"]),
                auto_history=bool(user["auto_history"]),
                store_topic=bool(user["store_topic"]),
                memories=memories,
                topics=topics,
                tags=tags,
            )
            directory = self.store.path.parent / "exports"
            directory.mkdir(parents=True, exist_ok=True)
            filename = f"{secrets.token_hex(6)}-{now.strftime('%Y%m%dT%H%M%SZ')}.json"
            path = directory / filename
            data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
            tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}")
            try:
                fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as handle:
                    handle.write(data)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(tmp, path)
                self.store.add_export(user_key, filename, now)
            except Exception:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
            finally:
                if tmp.exists():
                    try:
                        tmp.unlink()
                    except OSError:
                        pass
            self._trim_exports(user_key, directory)
        self.log.info("导出：user=%s 记忆=%d 主题=%d",
                      self._tag(user_key), len(memories), len(topics))
        return path, payload

    # ---- daily tags & scope contexts ----------------------------------

    @staticmethod
    def _tag_public(row: dict) -> dict:
        return {
            "tag_key": row["tag_key"],
            "label": row["label"],
            "value": row["value"],
            "day_key": row["day_key"],
            "expires_at": row["expires_at"],
        }

    def _tags_for_export(self, scope_type: str, scope_key: str,
                         now: datetime) -> list[dict]:
        if not self.daily_tag_enabled:
            return []
        return [self._tag_public(row)
                for row in self.store.active_tags(scope_type, scope_key, now)]

    def _daily_tag_entry(self, scope_type: str, scope_key: str,
                         now: datetime) -> DailyTagEntry | None:
        if not self.daily_tag_enabled:
            return None
        rows = self.store.active_tags(scope_type, scope_key, now,
                                      tag_key=DAILY_TAG_KEY)
        if not rows:
            return None
        row = rows[0]
        return DailyTagEntry(
            tag_key=row["tag_key"],
            label=row["label"],
            value=row["value"],
            day_key=row["day_key"],
            expires_at=row["expires_at"],
        )

    @staticmethod
    def _daily_value(event: ReadingEvent) -> str:
        cards = "、".join(
            f"{card.id}{'正位' if card.upright else '逆位'}" for card in event.cards)
        value = f"{event.spread}：{cards}" if cards else event.spread
        return value[:DAILY_VALUE_MAX_CHARS]

    def _compose_scope(self, scope_type: str, scope_key: str, now: datetime,
                       *, user_key: str | None = None) -> tuple[list, str, list[dict]]:
        owner_key = scope_key if user_key is None else user_key
        explicit = self.store.list_memories(
            owner_key, now, limit=EXPLICIT_LIMIT,
            scope_type=scope_type, scope_key=scope_key)
        stats = self.store.topic_stats(
            owner_key, now, scope_type=scope_type, scope_key=scope_key)
        suppressed = self.store.suppressed_topics(
            owner_key, scope_type=scope_type, scope_key=scope_key)
        stats = [topic for topic in stats if topic.topic_key not in suppressed
                 and topic.count >= self.min_topic_count]
        subject = "这位用户" if scope_type == "private" else "本群"
        daily_tag = self._daily_tag_entry(scope_type, scope_key, now)
        items, text = compose_context(
            explicit, stats, subject=subject, daily_tag=daily_tag)
        tags = self._tags_for_export(scope_type, scope_key, now)
        return items, text, tags

    # ---- plugin service methods ---------------------------------------

    def service_state(self) -> dict:
        return {
            "version": self.version,
            "auto_enroll": self.auto_enroll,
            "group_enabled": self.group_enabled,
            "daily_tag_enabled": self.daily_tag_enabled,
        }

    def _empty_user_state(self, scope: str) -> dict:
        return {
            "registered": False,
            "enabled": False,
            "auto_history": False,
            "store_topic": False,
            "context_valid_after": None,
            "scope": scope,
        }

    def get_user_state_service(self, user_key: str,
                               conversation_scope: str = "private",
                               group_id: str | None = None) -> dict:
        if conversation_scope == "group":
            if not group_id:
                return self._empty_user_state("group")
            row = self.store.get_group_scope(group_id)
            active = self.global_enabled and self.group_enabled
            if row is None:
                state = self._empty_user_state("group")
                state["enabled"] = active
                state["auto_history"] = active
                state["store_topic"] = active
                return state
            enabled = active and bool(row["enabled"])
            cutoff = self._context_cutoff(row)
            return {
                "registered": True,
                "enabled": enabled,
                "auto_history": enabled,
                "store_topic": enabled,
                "context_valid_after": cutoff or None,
                "scope": "group",
            }
        user = self.store.get_user(user_key) if user_key else None
        if user is None:
            return self._empty_user_state("private")
        enabled = self.global_enabled and bool(user["enabled"])
        cutoff = self._context_cutoff(user)
        return {
            "registered": True,
            "enabled": enabled,
            "auto_history": enabled and bool(user["auto_history"]),
            "store_topic": enabled and bool(user["store_topic"]),
            "context_valid_after": cutoff or None,
            "scope": "private",
        }

    @staticmethod
    def _stale_for_cutoffs(event_moment: datetime, *cutoffs: str) -> bool:
        for cutoff in cutoffs:
            if not cutoff:
                continue
            try:
                if event_moment <= parse_ts(cutoff):
                    return True
            except ValueError:
                return True
        return False

    def _refresh_auth_if_needed(self, user_key: str, now: datetime) -> None:
        auth = self.feed.read_auth(user_key_hash(user_key))
        if auth is None or not auth.is_valid(now):
            self._refresh_auth_impl(user_key, now)

    def _submit_private(self, event: ReadingEvent, enrollment_notified: bool,
                        now: datetime) -> dict:
        user_key = event.user_key
        user = self.store.get_user(user_key)
        if user is None:
            if not self.auto_enroll:
                return {"published": False, "notice_needed": False,
                        "reason": "auto_enroll_off"}
            if event.kind == "daily":
                return {"published": False, "notice_needed": False,
                        "reason": "not_registered"}
            if not enrollment_notified:
                return {"published": False, "notice_needed": True,
                        "reason": "notice_needed"}
            enrolled = self.store.enroll_user(user_key, now)
            user = self.store.get_user(user_key)
            if user is None:
                return {"published": False, "notice_needed": False,
                        "reason": "enroll_failed"}
            if enrolled:
                self._refresh_auth_impl(user_key, now)
                self.log.info("首次事件登记：user=%s", self._tag(user_key))
        else:
            if self._stale_for_cutoffs(
                    parse_ts(event.created_at), user.get("cleared_at") or "",
                    user.get("disabled_at") or ""):
                return {"published": False, "notice_needed": False,
                        "reason": "stale"}
            if not user["enabled"]:
                return {"published": False, "notice_needed": False,
                        "reason": "disabled"}

        if event.kind == "daily":
            if not self.daily_tag_enabled:
                return {"published": False, "notice_needed": False,
                        "reason": "daily_disabled"}
            if not user["auto_history"]:
                return {"published": False, "notice_needed": False,
                        "reason": "auto_history_off"}
            if now >= parse_ts(event.expires_at):
                return {"published": False, "notice_needed": False,
                        "reason": "expired"}
            try:
                changed = self.store.upsert_memory_tag(
                    "private", user_key, DAILY_TAG_KEY, event.day_key,
                    DAILY_TAG_LABEL, self._daily_value(event),
                    format_ts(parse_ts(event.created_at)),
                    format_ts(parse_ts(event.expires_at)), now)
            except Exception as exc:
                self.log.error("写入每日标签失败：%s", type(exc).__name__)
                return {"published": False, "notice_needed": False,
                        "reason": "error"}
            if changed:
                self._refresh_auth_if_needed(user_key, now)
                self.rebuild_context(user_key, now)
                self.log.info("每日标签：user=%s day=%s",
                              self._tag(user_key), event.day_key)
            return {"published": True, "notice_needed": False,
                    "reason": "stored" if changed else "duplicate"}

        if not user["auto_history"]:
            return {"published": False, "notice_needed": False,
                    "reason": "auto_history_off"}
        if event.topic_key and not user["store_topic"]:
            event = replace(event, topic_key="")
        result = self.store.insert_reading_guarded(event, now)
        if result == "stale":
            return {"published": False, "notice_needed": False,
                    "reason": "stale"}
        if result == "duplicate":
            return {"published": True, "notice_needed": False,
                    "reason": "duplicate"}
        self.store.purge_readings(user_key, now)
        self._refresh_auth_if_needed(user_key, now)
        self.rebuild_context(user_key, now)
        return {"published": True, "notice_needed": False,
                "reason": "published"}

    def _submit_group(self, event: ReadingEvent, now: datetime) -> dict:
        group_key = event.group_id
        if not self.group_enabled:
            return {"published": False, "notice_needed": False,
                    "reason": "group_disabled"}
        row = self.store.get_group_scope(group_key)
        if row is None:
            row = self.store.ensure_group_scope(group_key, now)
        if self._stale_for_cutoffs(
                parse_ts(event.created_at), row.get("cleared_at") or "",
                row.get("disabled_at") or ""):
            return {"published": False, "notice_needed": False,
                    "reason": "stale"}
        if not row["enabled"]:
            return {"published": False, "notice_needed": False,
                    "reason": "group_disabled"}
        if event.kind == "daily":
            if not self.daily_tag_enabled:
                return {"published": False, "notice_needed": False,
                        "reason": "daily_disabled"}
            if now >= parse_ts(event.expires_at):
                return {"published": False, "notice_needed": False,
                        "reason": "expired"}
            try:
                changed = self.store.upsert_memory_tag(
                    "group", group_key, DAILY_TAG_KEY, event.day_key,
                    DAILY_TAG_LABEL, self._daily_value(event),
                    format_ts(parse_ts(event.created_at)),
                    format_ts(parse_ts(event.expires_at)), now)
            except Exception as exc:
                self.log.error("写入群每日标签失败：%s", type(exc).__name__)
                return {"published": False, "notice_needed": False,
                        "reason": "error"}
            if changed:
                self.log.info("每日标签：group=%s day=%s",
                              user_key_hash(group_key)[:8], event.day_key)
            return {"published": True, "notice_needed": False,
                    "reason": "stored" if changed else "duplicate"}
        result = self.store.insert_group_reading_guarded(group_key, event, now)
        if result == "stale":
            return {"published": False, "notice_needed": False,
                    "reason": "stale"}
        if result == "duplicate":
            return {"published": True, "notice_needed": False,
                    "reason": "duplicate"}
        self.store.purge_readings(
            group_key, now, scope_type="group", scope_key=group_key)
        return {"published": True, "notice_needed": False,
                "reason": "published"}

    def submit_reading_service(self, user_key: str, event: dict,
                               enrollment_notified: bool) -> dict:
        if not isinstance(event, dict):
            return {"published": False, "notice_needed": False,
                    "reason": "invalid_event"}
        try:
            parsed = parse_service_event(event)
        except (ValueError, TypeError):
            return {"published": False, "notice_needed": False,
                    "reason": "invalid_event"}
        if parsed.user_key != user_key:
            return {"published": False, "notice_needed": False,
                    "reason": "invalid_identity"}
        if not self.global_enabled:
            return {"published": False, "notice_needed": False,
                    "reason": "disabled"}
        notice = enrollment_notified if isinstance(enrollment_notified, bool) else False
        with self._state_transition():
            now = self.clock()
            try:
                if parsed.conversation_scope == "group":
                    return self._submit_group(parsed, now)
                return self._submit_private(parsed, notice, now)
            except Exception as exc:
                self.log.error("服务事件处理失败：%s", type(exc).__name__)
                return {"published": False, "notice_needed": False,
                        "reason": "error"}

    def read_context_service(self, user_key: str,
                             conversation_scope: str = "private",
                             group_id: str | None = None) -> dict | None:
        now = self.clock()
        try:
            if not self.global_enabled:
                return None
            if conversation_scope == "group":
                if not self.group_enabled or not group_id:
                    return None
                row = self.store.get_group_scope(group_id)
                if row is None or not row["enabled"]:
                    return None
                cutoff = self._context_cutoff(row)
                if cutoff and now < parse_ts(cutoff):
                    return None
                items, text, tags = self._compose_scope(
                    "group", group_id, now, user_key=group_id)
                if not items or not text:
                    return None
                return {
                    "text": text,
                    "generated_at": format_ts(now),
                    "expires_at": format_ts(add_days(now, CONTEXT_TTL_DAYS)),
                    "revision": int(row["context_revision"]),
                    "scope": "group",
                    "tags": tags,
                }
            if conversation_scope != "private" or not user_key:
                return None
            user = self.store.get_user(user_key)
            if user is None or not user["enabled"]:
                return None
            cutoff = self._context_cutoff(user)
            if cutoff and now < parse_ts(cutoff):
                return None
            items, text, tags = self._compose_scope(
                "private", user_key, now, user_key=user_key)
            if not items or not text:
                return None
            return {
                "text": text,
                "generated_at": format_ts(now),
                "expires_at": format_ts(add_days(now, CONTEXT_TTL_DAYS)),
                "revision": int(user["context_revision"]),
                "scope": "private",
                "tags": tags,
            }
        except Exception as exc:
            self.log.error("读取 context 失败：%s", type(exc).__name__)
            return None

    # ---- group / webui read models ------------------------------------

    def group_status(self, group_key: str) -> dict:
        now = self.clock()
        row = self.store.get_group_scope(group_key)
        return {
            "global_enabled": self.global_enabled,
            "group_enabled": self.group_enabled,
            "daily_tag_enabled": self.daily_tag_enabled,
            "registered": row is not None,
            "enabled": bool(
                self.global_enabled and self.group_enabled
                and (row is None or row["enabled"])),
            "memories": self.store.count_memories(
                group_key, scope_type="group", scope_key=group_key)
            if row is not None else 0,
            "last_reading_at": self.store.last_reading_at(
                group_key, scope_type="group", scope_key=group_key)
            if row is not None else None,
            "active_tags": len(self._tags_for_export("group", group_key, now))
            if row is not None else 0,
        }

    def list_memories_payload(self, user_key: str,
                              limit: int | None = None) -> list[dict]:
        now = self.clock()
        from ..core.categories import category_label
        entries = self.store.list_memories(user_key, now, limit=limit)
        return [
            {
                "id": entry.memory_id,
                "category": entry.category,
                "category_label": category_label(entry.category),
                "content": entry.content,
                "updated_at": entry.updated_at,
            }
            for entry in entries
        ]

    def get_memory_payload(self, user_key: str, memory_id: int) -> dict | None:
        from ..core.categories import category_label
        row = self.store.get_memory(user_key, memory_id)
        if row is None:
            return None
        return {
            "id": int(row["id"]),
            "category": row["category"],
            "category_label": category_label(row["category"]),
            "content": row["content"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_topics_payload(self, user_key: str) -> list[dict]:
        now = self.clock()
        suppressed = self.store.suppressed_topics(user_key)
        return [
            {"topic": topic.topic_key, "count": topic.count,
             "last_at": topic.last_at}
            for topic in self.store.topic_stats(user_key, now)
            if topic.topic_key not in suppressed
        ]

    def list_tags_payload(self, user_key: str) -> list[dict]:
        return self._tags_for_export("private", user_key, self.clock())

    def export_payload(self, user_key: str) -> dict | None:
        now = self.clock()
        user = self.store.get_user(user_key)
        if user is None:
            return build_export(
                exported_at=format_ts(now),
                plugin_version=self.version,
                enabled=False,
                auto_history=False,
                store_topic=False,
                memories=[],
                topics=[],
                tags=[],
            )
        memories = self.store.list_memories(user_key, now, limit=None)
        suppressed = self.store.suppressed_topics(user_key)
        topics = [topic for topic in self.store.topic_stats(user_key, now)
                  if topic.topic_key not in suppressed]
        return build_export(
            exported_at=format_ts(now),
            plugin_version=self.version,
            enabled=bool(user["enabled"]),
            auto_history=bool(user["auto_history"]),
            store_topic=bool(user["store_topic"]),
            memories=memories,
            topics=topics,
            tags=self._tags_for_export("private", user_key, now),
        )

    def update_user_settings(self, user_key: str, *,
                             auto_history: bool | None = None,
                             store_topic: bool | None = None) -> dict:
        if auto_history is not None:
            code = (self.enable_auto(user_key) if auto_history
                    else self.disable_auto(user_key))
            if code != "ok":
                return {"ok": False, "code": code}
        if store_topic is not None:
            code = (self.enable_topic(user_key) if store_topic
                    else self.disable_topic(user_key))
            if code != "ok":
                return {"ok": False, "code": code}
        user = self.store.get_user(user_key)
        return {
            "ok": True,
            "enabled": bool(user["enabled"]) if user else False,
            "auto_history": bool(user["auto_history"]) if user else False,
            "store_topic": bool(user["store_topic"]) if user else False,
        }

    def admin_groups_payload(self) -> list[dict]:
        now = self.clock()
        result = []
        for row in self.store.all_group_scopes():
            group_key = row["group_key"]
            result.append({
                "group_key": group_key,
                "enabled": bool(row["enabled"]),
                "cleared_at": row["cleared_at"],
                "updated_at": row["updated_at"],
                "memories": self.store.count_memories(
                    group_key, scope_type="group", scope_key=group_key),
                "topics": len(self.store.topic_stats(
                    group_key, now, scope_type="group", scope_key=group_key)),
                "tags": len(self._tags_for_export("group", group_key, now)),
                "last_reading_at": self.store.last_reading_at(
                    group_key, scope_type="group", scope_key=group_key),
            })
        return result

    def admin_group_memories(self, group_key: str) -> list[dict]:
        now = self.clock()
        from ..core.categories import category_label
        return [
            {
                "id": entry.memory_id,
                "category": entry.category,
                "category_label": category_label(entry.category),
                "content": entry.content,
                "updated_at": entry.updated_at,
            }
            for entry in self.store.list_memories(
                group_key, now, limit=None, scope_type="group",
                scope_key=group_key)
        ]

    def admin_group_topics(self, group_key: str) -> list[dict]:
        now = self.clock()
        suppressed = self.store.suppressed_topics(
            group_key, scope_type="group", scope_key=group_key)
        return [
            {"topic": topic.topic_key, "count": topic.count,
             "last_at": topic.last_at}
            for topic in self.store.topic_stats(
                group_key, now, scope_type="group", scope_key=group_key)
            if topic.topic_key not in suppressed
        ]

    def admin_group_tags(self, group_key: str) -> list[dict]:
        return self._tags_for_export("group", group_key, self.clock())

    def admin_set_group_enabled(self, group_key: str, enabled: bool) -> bool:
        now = self.clock()
        with self._state_transition():
            return self.store.set_group_enabled(group_key, enabled, now)

    def admin_clear_group(self, group_key: str) -> bool:
        now = self.clock()
        with self._state_transition():
            return self.store.clear_group_data(group_key, now)

    # ---- webui identity binding ---------------------------------------

    def create_binding_code(self, user_key: str) -> str:
        now = self.clock()
        expires = add_seconds(now, BINDING_CODE_TTL_SECONDS)
        for _ in range(16):
            code = f"{secrets.randbelow(1_000_000):06d}"
            try:
                self.store.create_binding_code(
                    hash_binding_code(code), user_key, now, expires)
                return code
            except Exception:
                continue
        raise RuntimeError("unable to allocate binding code")

    def consume_binding_code(self, username: str, code: str) -> str:
        if not isinstance(code, str) or len(code) != 6 or not code.isdigit():
            return "invalid"
        now = self.clock()
        scope_key = self.store.consume_binding_code(hash_binding_code(code), now)
        if scope_key is None:
            return "invalid"
        return self.store.bind_identity(username, scope_key, now)

    def binding_status(self, username: str) -> dict:
        row = self.store.get_binding(username)
        if row is None:
            return {"bound": False}
        return {
            "bound": True,
            "bound_at": row["bound_at"],
            "scope_key": row["scope_key"],
        }

    def unbind_identity(self, username: str) -> bool:
        return self.store.unbind_identity(username)

    def _trim_exports(self, user_key: str, directory: Path) -> None:
        """每个用户只保留最近 EXPORT_KEEP_COUNT 份导出；失败的行留待下次重试。"""
        try:
            stale = self.store.stale_exports(user_key, EXPORT_KEEP_COUNT)
        except Exception as exc:
            self.log.warning("导出轮转失败：%s", exc)
            return
        for name in stale:
            if self._delete_export_file(directory, name):
                self._remove_export_row(user_key, name)

    def status(self, user_key: str) -> dict:
        now = self.clock()
        digest = user_key_hash(user_key)
        lease = self.feed.read_lease()
        user = self.store.get_user(user_key)
        auth = self.feed.read_auth(digest) if user else None
        return {
            "global_enabled": self.global_enabled,
            "lease": lease,
            "lease_valid": lease is not None and lease.is_valid(now),
            "user": user,
            "auth": auth,
            "auth_valid": auth is not None and auth.is_valid(now),
            "context": self.feed.read_context(digest),
            "last_reading_at": self.store.last_reading_at(user_key),
            "pending_events": self.feed.count_events_for_user(user_key),
        }
