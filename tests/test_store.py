"""SQLite 存储：去重、主题统计、保留窗口、清空。"""
from __future__ import annotations

import sqlite3
import threading
from datetime import timedelta

import pytest
from data.plugins.astrbot_plugin_feather_memory.core.timeutil import (
    format_ts,
    format_ts_precise,
)


def _count(store, table: str) -> int:
    with sqlite3.connect(store.path) as conn:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_initialize_sets_user_version_and_is_idempotent(store):
    with sqlite3.connect(store.path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 5
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        tables = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert {"group_scopes", "memory_tags", "webui_identity_bindings",
                "webui_binding_codes"} <= tables
        assert "exports" not in tables
    store.initialize()


def test_migrates_v1_users_table(tmp_path):
    from data.plugins.astrbot_plugin_feather_memory.adapters.sqlite_store import (
        SqliteStore,
    )

    path = tmp_path / "v1.sqlite3"
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE users (user_key TEXT PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 0,"
            " auto_history INTEGER NOT NULL DEFAULT 0, store_topic INTEGER NOT NULL DEFAULT 0,"
            " context_revision INTEGER NOT NULL DEFAULT 0, context_dirty INTEGER NOT NULL DEFAULT 0,"
            " cleared_at TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,"
            " updated_at TEXT NOT NULL)")
        conn.execute("PRAGMA user_version = 1")
    SqliteStore(path).initialize()
    with sqlite3.connect(path) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(users)")}
        assert "disabled_at" in columns
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 5


def test_unsupported_user_version_rejected(tmp_path):
    from data.plugins.astrbot_plugin_feather_memory.adapters.sqlite_store import (
        SqliteStore,
    )

    path = tmp_path / "future.sqlite3"
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA user_version = 6")
    with pytest.raises(RuntimeError):
        SqliteStore(path).initialize()


def test_migrates_v2_to_current_without_exports_table(tmp_path):
    from data.plugins.astrbot_plugin_feather_memory.adapters.sqlite_store import (
        SqliteStore,
    )

    path = tmp_path / "v2.sqlite3"
    with sqlite3.connect(path) as conn:
        conn.execute("PRAGMA user_version = 2")
    SqliteStore(path).initialize()
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 5
        tables = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert "exports" not in tables


def test_migrates_v4_drops_exports_table(tmp_path):
    from data.plugins.astrbot_plugin_feather_memory.adapters.sqlite_store import (
        SqliteStore,
    )

    path = tmp_path / "v4.sqlite3"
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE exports (id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " user_key TEXT NOT NULL, filename TEXT NOT NULL, created_at TEXT NOT NULL)")
        conn.execute(
            "INSERT INTO exports(user_key, filename, created_at) VALUES(?,?,?)",
            ("aiocqhttp:1", "old.json", "2026-11-21T00:00:00Z"))
        conn.execute("PRAGMA user_version = 4")
    SqliteStore(path).initialize()
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 5
        tables = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert "exports" not in tables


def test_concurrent_inserts_do_not_lose_committed(store, clock, make_event):
    user = "aiocqhttp:1"
    store.ensure_user(user, clock.now())
    errors = []

    def worker(worker_id: int) -> None:
        try:
            for index in range(10):
                store.insert_reading(
                    make_event(f"01JC{worker_id:02d}{index:02d}", user), clock.now())
        except Exception as exc:  # pragma: no cover - 失败时把原因带回主线程
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert _count(store, "readings") == 80


def test_upsert_memory_dedupes_same_normalized(store, clock):
    first = store.upsert_memory("u:1", "preference", "喜欢温柔", "喜欢温柔", clock.now())
    second = store.upsert_memory("u:1", "preference", "喜欢温柔 ", "喜欢温柔", clock.now())
    assert first == second
    assert _count(store, "memories") == 1


def test_insert_reading_guarded_states(store, clock, make_event):
    user = "aiocqhttp:1"
    store.ensure_user(user, clock.now())
    store.set_user_flags(user, clock.now(), enabled=1, auto_history=1)
    event = make_event("01JGUARD", user)
    assert store.insert_reading_guarded(event, clock.now()) == "inserted"
    assert store.insert_reading_guarded(event, clock.now()) == "duplicate"
    store.disable_user(user, clock.now())
    assert store.insert_reading_guarded(
        make_event("01JGUARD2", user), clock.now()) == "stale"
    with sqlite3.connect(store.path) as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM readings WHERE event_id = ?", ("01JGUARD2",)
        ).fetchone()[0] == 0


def test_insert_reading_guarded_requires_auto_history(store, clock, make_event):
    user = "aiocqhttp:1"
    store.ensure_user(user, clock.now())
    store.set_user_flags(user, clock.now(), enabled=1, auto_history=0)
    assert store.insert_reading_guarded(
        make_event("01JAUTO", user), clock.now()) == "stale"


def test_insert_reading_guarded_clears_topic_when_store_topic_off(store, clock, make_event):
    user = "aiocqhttp:1"
    store.ensure_user(user, clock.now())
    store.set_user_flags(user, clock.now(), enabled=1, auto_history=1, store_topic=0)
    assert store.insert_reading_guarded(
        make_event("01JTOPIC", user, topic_key="工作"), clock.now()) == "inserted"
    with sqlite3.connect(store.path) as conn:
        row = conn.execute(
            "SELECT topic_key FROM readings WHERE event_id = ?", ("01JTOPIC",)
        ).fetchone()
    assert row[0] == ""


def test_insert_reading_guarded_respects_disabled_at(store, clock, make_event):
    user = "aiocqhttp:1"
    store.ensure_user(user, clock.now())
    store.set_user_flags(user, clock.now(), enabled=1, auto_history=1, store_topic=1)
    store.disable_user(user, clock.now())
    disabled_at = store.get_user(user)["disabled_at"]
    store.set_user_flags(user, clock.now(), enabled=1, auto_history=1, store_topic=1)
    before = format_ts(clock.now() - timedelta(seconds=1))
    after = format_ts(clock.now() + timedelta(seconds=1))
    assert store.insert_reading_guarded(
        make_event("01JDIS", user, created_at=before), clock.now()) == "stale"
    assert store.insert_reading_guarded(
        make_event("01JDIS2", user, created_at=after), clock.now()) == "inserted"
    assert disabled_at


def test_insert_reading_guarded_respects_cleared_at(store, clock, make_event):
    user = "aiocqhttp:1"
    store.ensure_user(user, clock.now())
    store.set_user_flags(user, clock.now(), enabled=1, auto_history=1, store_topic=1)
    store.clear_user_data(user, clock.now())
    store.set_user_flags(user, clock.now(), auto_history=1, store_topic=1)
    before = format_ts(clock.now() - timedelta(seconds=1))
    after = format_ts(clock.now() + timedelta(seconds=1))
    assert store.insert_reading_guarded(
        make_event("01JOLD", user, created_at=before), clock.now()) == "stale"
    assert store.insert_reading_guarded(
        make_event("01JNEW", user, created_at=after), clock.now()) == "inserted"


def test_set_flag_if_enabled(store, clock):
    user = "aiocqhttp:1"
    store.ensure_user(user, clock.now())
    store.set_user_flags(user, clock.now(), enabled=1)
    assert store.set_flag_if_enabled(user, clock.now(), auto_history=1) == "ok"
    assert store.get_user(user)["auto_history"] == 1
    assert store.set_flag_if_enabled(
        user, clock.now(), store_topic=1, require_auto=True) == "ok"
    assert store.get_user(user)["store_topic"] == 1
    store.set_user_flags(user, clock.now(), auto_history=0)
    assert store.set_flag_if_enabled(
        user, clock.now(), store_topic=1, require_auto=True) == "auto_required"
    store.disable_user(user, clock.now())
    assert store.set_flag_if_enabled(user, clock.now(), auto_history=1) == "not_enabled"


def test_insert_reading_dedupes_event_id(store, clock, make_event):
    event = make_event("01JDUP")
    assert store.insert_reading(event, clock.now()) is True
    assert store.insert_reading(event, clock.now()) is False
    assert _count(store, "readings") == 1


def test_topic_stats_window_and_order(store, clock, make_event):
    store.ensure_user("aiocqhttp:1", clock.now())
    store.insert_reading(make_event("01JA", "aiocqhttp:1", topic_key="工作",
                                    created_at="2026-11-20T10:00:00Z"), clock.now())
    store.insert_reading(make_event("01JB", "aiocqhttp:1", topic_key="感情",
                                    created_at="2026-11-20T11:00:00Z"), clock.now())
    store.insert_reading(make_event("01JC", "aiocqhttp:1", topic_key="工作",
                                    created_at="2026-11-20T12:00:00Z"), clock.now())
    store.insert_reading(make_event("01JD", "aiocqhttp:1", topic_key="",
                                    created_at="2026-11-20T13:00:00Z"), clock.now())
    store.insert_reading(make_event("01JE", "aiocqhttp:1", topic_key="工作",
                                    created_at="2025-01-01T00:00:00Z"), clock.now())
    stats = store.topic_stats("aiocqhttp:1", clock.now())
    assert [(item.topic_key, item.count) for item in stats] == [("工作", 2), ("感情", 1)]


def test_topic_stats_ignores_items_beyond_retention_days(store, clock, make_event):
    store.ensure_user("aiocqhttp:1", clock.now())
    old = format_ts(clock.now() - timedelta(days=181))
    store.insert_reading(make_event("01JOLD", "aiocqhttp:1", topic_key="工作",
                                    created_at=old), clock.now())
    assert store.topic_stats("aiocqhttp:1", clock.now()) == []


def test_purge_readings_keeps_latest_200(store, clock, make_event):
    store.ensure_user("aiocqhttp:1", clock.now())
    base = clock.now()
    for index in range(205):
        created = format_ts(base + timedelta(seconds=index))
        store.insert_reading(make_event(f"01JP{index:04d}", "aiocqhttp:1",
                                        topic_key="工作", created_at=created), clock.now())
    store.purge_readings("aiocqhttp:1", clock.now())
    assert _count(store, "readings") == 200


def test_clear_user_data_removes_all_and_sets_cleared_at(store, clock, make_event):
    user = "aiocqhttp:1"
    store.ensure_user(user, clock.now())
    store.set_user_flags(user, clock.now(), enabled=1, auto_history=1, store_topic=1)
    store.upsert_memory(user, "preference", "喜欢温柔", "喜欢温柔", clock.now())
    store.insert_reading(make_event("01JCLR", user), clock.now())
    before = store.get_user(user)["context_revision"]
    store.clear_user_data(user, clock.now())
    row = store.get_user(user)
    assert _count(store, "memories") == 0
    assert _count(store, "readings") == 0
    assert row["enabled"] == 1
    assert row["auto_history"] == 1
    assert row["store_topic"] == 1
    assert row["cleared_at"] == format_ts_precise(clock.now())
    assert row["context_revision"] == before + 1
    assert row["context_dirty"] == 1


def test_insert_reading_normalizes_timestamp_precision(store, clock, make_event):
    user = "aiocqhttp:1"
    store.ensure_user(user, clock.now())
    store.insert_reading(
        make_event("01JPREC", user, created_at="2026-11-21T12:00:00.987654Z"),
        clock.now())
    with sqlite3.connect(store.path) as conn:
        stored = conn.execute("SELECT created_at FROM readings").fetchone()[0]
    assert stored == "2026-11-21T12:00:00Z"


def test_save_memory_bumps_revision_in_same_transaction(store, clock):
    user = "aiocqhttp:1"
    store.ensure_user(user, clock.now())
    store.save_memory(user, "preference", "喜欢温柔", "喜欢温柔", clock.now())
    row = store.get_user(user)
    assert (row["context_revision"], row["context_dirty"]) == (1, 1)
    store.save_memory(user, "preference", "喜欢温柔", "喜欢温柔", clock.now())
    assert store.get_user(user)["context_revision"] == 2
    assert _count(store, "memories") == 1


def test_remove_memory_only_bumps_when_removed(store, clock):
    user = "aiocqhttp:1"
    store.ensure_user(user, clock.now())
    memory_id = store.save_memory(user, "preference", "喜欢温柔", "喜欢温柔", clock.now())
    assert store.remove_memory(user, memory_id + 100, clock.now()) is False
    assert store.get_user(user)["context_revision"] == 1
    assert store.remove_memory(user, memory_id, clock.now()) is True
    assert store.get_user(user)["context_revision"] == 2


def test_disable_user_bumps_revision(store, clock):
    user = "aiocqhttp:1"
    store.ensure_user(user, clock.now())
    store.set_user_flags(user, clock.now(), enabled=1, auto_history=1, store_topic=1)
    before = store.get_user(user)["context_revision"]
    store.disable_user(user, clock.now())
    row = store.get_user(user)
    assert (row["enabled"], row["auto_history"], row["store_topic"]) == (0, 0, 0)
    assert row["context_revision"] == before + 1


def test_bump_revision_marks_dirty(store, clock):
    user = "aiocqhttp:1"
    store.ensure_user(user, clock.now())
    assert store.bump_revision(user, clock.now()) == 1
    row = store.get_user(user)
    assert row["context_revision"] == 1
    assert row["context_dirty"] == 1
    store.set_context_dirty(user, False, clock.now())
    assert store.get_user(user)["context_dirty"] == 0


def test_migrates_v3_data_to_private_scope_and_keeps_tables(tmp_path):
    from data.plugins.astrbot_plugin_feather_memory.adapters.sqlite_store import (
        SqliteStore,
    )

    path = tmp_path / "v3.sqlite3"
    now = "2026-11-21T12:00:00Z"
    with sqlite3.connect(path) as conn:
        conn.executescript(
            "CREATE TABLE users (user_key TEXT PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 0,"
            " auto_history INTEGER NOT NULL DEFAULT 0, store_topic INTEGER NOT NULL DEFAULT 0,"
            " context_revision INTEGER NOT NULL DEFAULT 0, context_dirty INTEGER NOT NULL DEFAULT 0,"
            " cleared_at TEXT NOT NULL DEFAULT '', disabled_at TEXT NOT NULL DEFAULT '',"
            " created_at TEXT NOT NULL, updated_at TEXT NOT NULL);"
            "CREATE TABLE memories (id INTEGER PRIMARY KEY AUTOINCREMENT, user_key TEXT NOT NULL,"
            " category TEXT NOT NULL, content TEXT NOT NULL, normalized_content TEXT NOT NULL,"
            " visibility TEXT NOT NULL DEFAULT 'private', created_at TEXT NOT NULL,"
            " updated_at TEXT NOT NULL, expires_at TEXT);"
            "CREATE UNIQUE INDEX uq_memories_dedupe"
            " ON memories(user_key, category, normalized_content);"
            "CREATE INDEX idx_memories_owner ON memories(user_key, updated_at DESC);"
            "CREATE TABLE readings (id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " event_id TEXT NOT NULL UNIQUE, user_key TEXT NOT NULL, created_at TEXT NOT NULL,"
            " kind TEXT NOT NULL, spread TEXT NOT NULL, cards_json TEXT NOT NULL,"
            " topic_key TEXT NOT NULL DEFAULT '',"
            " conversation_scope TEXT NOT NULL DEFAULT 'private');"
            "CREATE INDEX idx_readings_user_time ON readings(user_key, created_at DESC);"
            "CREATE TABLE suppressed_topics (user_key TEXT NOT NULL, topic_key TEXT NOT NULL,"
            " created_at TEXT NOT NULL, PRIMARY KEY (user_key, topic_key));"
        )
        conn.execute(
            "INSERT INTO users(user_key, enabled, auto_history, store_topic,"
            " created_at, updated_at) VALUES(?,1,1,1,?,?)",
            ("aiocqhttp:1", now, now))
        conn.execute(
            "INSERT INTO memories(user_key, category, content, normalized_content,"
            " created_at, updated_at) VALUES(?,?,?,?,?,?)",
            ("aiocqhttp:1", "preference", "喜欢温柔", "喜欢温柔", now, now))
        conn.execute(
            "INSERT INTO readings(event_id, user_key, created_at, kind, spread,"
            " cards_json, topic_key, conversation_scope) VALUES(?,?,?,?,?,?,?,?)",
            ("01JOLD", "aiocqhttp:1", now, "spread", "羽时三刻", "[]", "工作",
             "private"))
        conn.execute(
            "INSERT INTO suppressed_topics(user_key, topic_key, created_at)"
            " VALUES(?,?,?)", ("aiocqhttp:1", "健康", now))
        conn.execute(
            "CREATE TABLE exports (id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " user_key TEXT NOT NULL, filename TEXT NOT NULL, created_at TEXT NOT NULL)")
        conn.execute("PRAGMA user_version = 3")

    store = SqliteStore(path)
    store.initialize()
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 5
        row = conn.execute(
            "SELECT scope_type, scope_key FROM memories WHERE user_key = ?",
            ("aiocqhttp:1",)).fetchone()
        assert row == ("private", "aiocqhttp:1")
        row = conn.execute(
            "SELECT scope_type, scope_key FROM readings WHERE event_id = ?",
            ("01JOLD",)).fetchone()
        assert row == ("private", "aiocqhttp:1")
        row = conn.execute(
            "SELECT scope_type, scope_key FROM suppressed_topics").fetchone()
        assert row == ("private", "aiocqhttp:1")
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert {"group_scopes", "memory_tags", "webui_identity_bindings",
                "webui_binding_codes"} <= tables
        assert "exports" not in tables

    from datetime import datetime, timezone
    moment = datetime(2026, 11, 21, 12, 0, 0, tzinfo=timezone.utc)
    assert store.count_memories("aiocqhttp:1") == 1
    assert store.count_memories("aiocqhttp:1", scope_type="group",
                                scope_key="aiocqhttp:g1") == 0
    assert store.topic_stats("aiocqhttp:1", moment)[0].topic_key == "工作"
    assert store.suppressed_topics("aiocqhttp:1") == {"健康"}


def test_memory_scope_dedupe_is_per_scope(store, clock):
    first = store.save_memory_for_scope(
        "private", "aiocqhttp:1", "preference", "喜欢猫", "喜欢猫", clock.now())
    second = store.save_memory_for_scope(
        "group", "aiocqhttp:g1", "preference", "喜欢猫", "喜欢猫", clock.now())
    assert first != second
    assert store.count_memories("aiocqhttp:1") == 1
    assert store.count_memories(
        "aiocqhttp:1", scope_type="group", scope_key="aiocqhttp:g1") == 1


def test_memory_tags_unique_per_day_and_expiry(store, clock):
    now = clock.now()
    assert store.upsert_memory_tag(
        "private", "aiocqhttp:1", "daily_fortune", "20261121", "今日牌运",
        "羽时三刻：宝剑三正位", "2026-11-21T11:00:00Z",
        "2026-11-21T16:00:00Z", now) is True
    assert store.upsert_memory_tag(
        "private", "aiocqhttp:1", "daily_fortune", "20261121", "今日牌运",
        "羽时三刻：宝剑三正位", "2026-11-21T11:00:00Z",
        "2026-11-21T16:00:00Z", now) is False
    assert len(store.active_tags("private", "aiocqhttp:1", now)) == 1
    future = now + timedelta(hours=4)
    assert store.active_tags("private", "aiocqhttp:1", future) == []
    assert store.delete_expired_tags(future) >= 1


def test_binding_codes_are_one_time_and_expire(store, clock):
    from data.plugins.astrbot_plugin_feather_memory.core.identity import (
        hash_binding_code,
    )
    now = clock.now()
    store.create_binding_code(hash_binding_code("123456"), "aiocqhttp:1",
                              now, now + timedelta(minutes=10))
    assert store.bind_with_code(hash_binding_code("123456"), "alice", now) == "ok"
    assert store.bind_with_code(hash_binding_code("123456"), "bob", now) == "invalid"
    store.create_binding_code(hash_binding_code("654321"), "aiocqhttp:2",
                              now, now + timedelta(minutes=1))
    assert store.bind_with_code(
        hash_binding_code("654321"), "carol", now + timedelta(minutes=2)) == "invalid"
    assert store.get_binding("carol") is None


def test_bind_with_code_is_single_transaction(store, clock):
    from data.plugins.astrbot_plugin_feather_memory.core.identity import (
        hash_binding_code,
    )
    now = clock.now()
    store.create_binding_code(hash_binding_code("111111"), "aiocqhttp:1",
                              now, now + timedelta(minutes=10))
    assert store.bind_with_code(hash_binding_code("111111"), "alice", now) == "ok"
    assert store.bind_with_code(hash_binding_code("111111"), "bob", now) == "invalid"
    # 冲突时绑定码同样作废，行为与单事务外消费一致。
    store.create_binding_code(hash_binding_code("222222"), "aiocqhttp:1",
                              now, now + timedelta(minutes=10))
    assert store.bind_with_code(hash_binding_code("222222"), "bob", now) == "identity_bound"
    assert store.bind_with_code(hash_binding_code("222222"), "bob", now) == "invalid"
    assert store.get_binding("alice")["scope_key"] == "aiocqhttp:1"
    assert store.get_binding("bob") is None


def test_bind_with_code_rolls_back_code_consumption_on_binding_failure(store, clock):
    from data.plugins.astrbot_plugin_feather_memory.core.identity import (
        hash_binding_code,
    )
    now = clock.now()
    code_hash = hash_binding_code("444444")
    store.create_binding_code(code_hash, "aiocqhttp:1", now,
                              now + timedelta(minutes=10))
    with sqlite3.connect(store.path) as conn:
        conn.execute(
            "CREATE TRIGGER fail_bind BEFORE INSERT ON webui_identity_bindings"
            " BEGIN SELECT RAISE(ABORT, 'boom'); END;")
    with pytest.raises(sqlite3.IntegrityError):
        store.bind_with_code(code_hash, "alice", now)
    with sqlite3.connect(store.path) as conn:
        conn.execute("DROP TRIGGER fail_bind")
        remaining = conn.execute(
            "SELECT COUNT(*) FROM webui_binding_codes WHERE code_hash = ?",
            (code_hash,)).fetchone()[0]
    assert remaining == 1
    assert store.get_binding("alice") is None
    assert store.bind_with_code(code_hash, "alice", now) == "ok"
    assert store.get_binding("alice")["scope_key"] == "aiocqhttp:1"


def test_bind_with_code_concurrent_consume(store, clock):
    from data.plugins.astrbot_plugin_feather_memory.core.identity import (
        hash_binding_code,
    )
    now = clock.now()
    store.create_binding_code(hash_binding_code("333333"), "aiocqhttp:1",
                              now, now + timedelta(minutes=10))
    barrier = threading.Barrier(2)
    results: list[str] = []

    def worker(username: str) -> None:
        barrier.wait()
        results.append(
            store.bind_with_code(hash_binding_code("333333"), username, now))

    threads = [threading.Thread(target=worker, args=(name,))
               for name in ("alice", "bob")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == ["invalid", "ok"]
    bound = [name for name in ("alice", "bob") if store.get_binding(name)]
    assert len(bound) == 1
