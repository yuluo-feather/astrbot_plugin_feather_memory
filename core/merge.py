"""双来源合并：显式记忆优先，自动主题填充剩余位置，总长不超过 600 字。"""
from __future__ import annotations

from dataclasses import dataclass

from .contracts import CONTEXT_ITEMS_MAX, CONTEXT_TEXT_MAX_CHARS

EXPLICIT_LIMIT = 5
TOPIC_PREFIX = "最近关注"
DAILY_TAG_KIND = "daily_fortune"


@dataclass(frozen=True, slots=True)
class ExplicitEntry:
    memory_id: int
    category: str
    content: str
    updated_at: str = ""


@dataclass(frozen=True, slots=True)
class TopicStat:
    topic_key: str
    count: int
    last_at: str


@dataclass(frozen=True, slots=True)
class DailyTagEntry:
    tag_key: str
    label: str
    value: str
    day_key: str
    expires_at: str


@dataclass(frozen=True, slots=True)
class ComposedItem:
    kind: str
    text: str


def _render(explicit: list[ExplicitEntry], topics: list[TopicStat],
            *, subject: str = "这位用户",
            daily_tag: DailyTagEntry | None = None) -> str:
    parts = [_clean(entry.content) for entry in explicit if _clean(entry.content)]
    if daily_tag is not None and _clean(daily_tag.value):
        parts.append(f"{daily_tag.label}：{_clean(daily_tag.value)}")
    if topics:
        parts.append(TOPIC_PREFIX + "、".join(
            f"{topic.topic_key}（最近 {topic.count} 次）" for topic in topics))
    if not parts:
        return ""
    return subject + "；".join(parts) + "。"


def _clean(text: str) -> str:
    return (text or "").strip().rstrip("。；; ")


def compose_context(
    explicit: list[ExplicitEntry],
    topics: list[TopicStat],
    *,
    max_items: int = CONTEXT_ITEMS_MAX,
    explicit_limit: int = EXPLICIT_LIMIT,
    text_limit: int = CONTEXT_TEXT_MAX_CHARS,
    subject: str = "这位用户",
    daily_tag: DailyTagEntry | None = None,
) -> tuple[list[ComposedItem], str]:
    limit = min(explicit_limit, max_items)
    candidates = [
        entry for entry in explicit
        if _clean(entry.content)
        and len(_render([entry], [], subject=subject)) <= text_limit
    ]
    picked = candidates[:limit]
    # 显式优先：显式条目自己放不下时从最旧开始整条丢弃，不对字符串切片。
    while picked and len(_render(picked, [], subject=subject)) > text_limit:
        picked.pop()

    slots = max(0, max_items - len(picked))
    picked_tag: DailyTagEntry | None = None
    if (daily_tag is not None and slots > 0
            and _clean(daily_tag.value)):
        tag = DailyTagEntry(
            tag_key=daily_tag.tag_key,
            label=daily_tag.label or "今日牌运",
            value=_clean(daily_tag.value),
            day_key=daily_tag.day_key,
            expires_at=daily_tag.expires_at,
        )
        if len(_render(picked, [], subject=subject, daily_tag=tag)) <= text_limit:
            picked_tag = tag
            slots -= 1

    picked_topics: list[TopicStat] = []
    for topic in topics:
        if len(picked_topics) >= slots:
            break
        if not topic.topic_key or topic.count <= 0:
            continue
        trial = picked_topics + [topic]
        if len(_render(picked, trial, subject=subject, daily_tag=picked_tag)) <= text_limit:
            picked_topics = trial
        else:
            break  # 最近优先：第一条放不下就停，不跳过它去收更旧的主题。

    text = _render(picked, picked_topics, subject=subject, daily_tag=picked_tag)

    items: list[ComposedItem] = [
        ComposedItem(kind=entry.category, text=_clean(entry.content)) for entry in picked
    ]
    if picked_tag is not None:
        items.append(ComposedItem(
            kind=DAILY_TAG_KIND,
            text=f"{picked_tag.label}：{picked_tag.value}",
        ))
    items.extend(
        ComposedItem(kind="recent_topic",
                     text=f"{topic.topic_key}（最近 {topic.count} 次）")
        for topic in picked_topics
    )
    return items, text
