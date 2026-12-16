"""SQLite 存储：WAL、`PRAGMA user_version` 迁移、短事务；只依赖标准库。"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from ..core.contracts import (
    READING_RETENTION_COUNT,
    READING_RETENTION_DAYS,
    ReadingEvent,
)
from ..core.merge import ExplicitEntry, TopicStat
from ..core.timeutil import add_days, format_ts, format_ts_precise, parse_ts

CURRENT_SCHEMA_VERSION = 4

SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
  user_key TEXT PRIMARY KEY,
  enabled INTEGER NOT NULL DEFAULT 0,
  auto_history INTEGER NOT NULL DEFAULT 0,
  store_topic INTEGER NOT NULL DEFAULT 0,
  context_revision INTEGER NOT NULL DEFAULT 0,
  context_dirty INTEGER NOT NULL DEFAULT 0,
  cleared_at TEXT NOT NULL DEFAULT '',
  disabled_at TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memories (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_key TEXT NOT NULL,
  category TEXT NOT NULL,
  content TEXT NOT NULL,
  normalized_content TEXT NOT NULL,
  visibility TEXT NOT NULL DEFAULT 'private',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  expires_at TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_memories_dedupe
ON memories(user_key, category, normalized_content);

CREATE INDEX IF NOT EXISTS idx_memories_owner
ON memories(user_key, updated_at DESC);

CREATE TABLE IF NOT EXISTS readings (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  event_id TEXT NOT NULL UNIQUE,
  user_key TEXT NOT NULL,
  created_at TEXT NOT NULL,
  kind TEXT NOT NULL,
  spread TEXT NOT NULL,
  cards_json TEXT NOT NULL,
  topic_key TEXT NOT NULL DEFAULT '',
  conversation_scope TEXT NOT NULL DEFAULT 'private'
);

CREATE INDEX IF NOT EXISTS idx_readings_user_time
ON readings(user_key, created_at DESC);

CREATE TABLE IF NOT EXISTS suppressed_topics (
  user_key TEXT NOT NULL,
  topic_key TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (user_key, topic_key)
);
"""

SCHEMA_V3_EXPORTS = """
CREATE TABLE IF NOT EXISTS exports (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_key TEXT NOT NULL,
  filename TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_exports_owner_file
ON exports(user_key, filename);

CREATE INDEX IF NOT EXISTS idx_exports_owner
ON exports(user_key, id DESC);
"""

SCHEMA_V4 = """
CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
  user_key TEXT PRIMARY KEY,
  enabled INTEGER NOT NULL DEFAULT 0,
  auto_history INTEGER NOT NULL DEFAULT 0,
  store_topic INTEGER NOT NULL DEFAULT 0,
  context_revision INTEGER NOT NULL DEFAULT 0,
  context_dirty INTEGER NOT NULL DEFAULT 0,
  cleared_at TEXT NOT NULL DEFAULT '',
  disabled_at TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS group_scopes (
  group_key TEXT PRIMARY KEY,
  enabled INTEGER NOT NULL DEFAULT 1,
  context_revision INTEGER NOT NULL DEFAULT 0,
  context_dirty INTEGER NOT NULL DEFAULT 0,
  cleared_at TEXT NOT NULL DEFAULT '',
  disabled_at TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memories (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_key TEXT NOT NULL,
  scope_type TEXT NOT NULL DEFAULT 'private',
  scope_key TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL,
  content TEXT NOT NULL,
  normalized_content TEXT NOT NULL,
  visibility TEXT NOT NULL DEFAULT 'private',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  expires_at TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_memories_dedupe
ON memories(scope_type, scope_key, category, normalized_content);

CREATE INDEX IF NOT EXISTS idx_memories_owner
ON memories(scope_type, scope_key, updated_at DESC);

CREATE TABLE IF NOT EXISTS readings (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  event_id TEXT NOT NULL UNIQUE,
  user_key TEXT NOT NULL,
  scope_type TEXT NOT NULL DEFAULT 'private',
  scope_key TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  kind TEXT NOT NULL,
  spread TEXT NOT NULL,
  cards_json TEXT NOT NULL,
  topic_key TEXT NOT NULL DEFAULT '',
  conversation_scope TEXT NOT NULL DEFAULT 'private'
);

CREATE INDEX IF NOT EXISTS idx_readings_scope_time
ON readings(scope_type, scope_key, created_at DESC);

CREATE TABLE IF NOT EXISTS suppressed_topics (
  scope_type TEXT NOT NULL,
  scope_key TEXT NOT NULL,
  topic_key TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (scope_type, scope_key, topic_key)
);

CREATE TABLE IF NOT EXISTS exports (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_key TEXT NOT NULL,
  filename TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_exports_owner_file
ON exports(user_key, filename);

CREATE INDEX IF NOT EXISTS idx_exports_owner
ON exports(user_key, id DESC);

CREATE TABLE IF NOT EXISTS memory_tags (
  scope_type TEXT NOT NULL,
  scope_key TEXT NOT NULL,
  tag_key TEXT NOT NULL,
  day_key TEXT NOT NULL,
  label TEXT NOT NULL,
  value TEXT NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  PRIMARY KEY (scope_type, scope_key, tag_key, day_key)
);

CREATE INDEX IF NOT EXISTS idx_memory_tags_scope
ON memory_tags(scope_type, scope_key, tag_key, expires_at);

CREATE TABLE IF NOT EXISTS webui_identity_bindings (
  username TEXT PRIMARY KEY,
  scope_type TEXT NOT NULL DEFAULT 'private',
  scope_key TEXT NOT NULL UNIQUE,
  bound_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS webui_binding_codes (
  code_hash TEXT PRIMARY KEY,
  scope_key TEXT NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL
);
"""

_USER_FIELDS = ("enabled", "auto_history", "store_topic", "context_dirty")
SCOPE_PRIVATE = "private"
SCOPE_GROUP = "group"


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    ).fetchone()
    return row is not None


class SqliteStore:
    def __init__(self, path: Path):
        self.path = Path(path)

    @contextmanager
    def _connect(self, immediate: bool = False):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.path), timeout=5.0,
                               isolation_level=None if immediate else "DEFERRED")
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA busy_timeout = 5000")
            conn.execute("PRAGMA synchronous = NORMAL")
            if immediate:
                conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def initialize(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                conn.executescript(SCHEMA_V4)
                conn.execute("PRAGMA user_version = 4")
            elif version == 1:
                if "disabled_at" not in _table_columns(conn, "users"):
                    conn.execute(
                        "ALTER TABLE users ADD COLUMN disabled_at TEXT NOT NULL DEFAULT ''")
                self._upgrade_to_v4(conn)
            elif version == 2:
                conn.executescript(SCHEMA_V3_EXPORTS)
                self._upgrade_to_v4(conn)
            elif version == 3:
                self._upgrade_to_v4(conn)
            elif version != CURRENT_SCHEMA_VERSION:
                raise RuntimeError(
                    f"unsupported feather_memory schema version {version}")

    @staticmethod
    def _upgrade_to_v4(conn: sqlite3.Connection) -> None:
        """把 v1/v2/v3 表结构就地迁移到带 scope 的 v4；旧数据全部归 private。"""
        # 先补齐缺失的表与索引（空库伪造 user_version 的迁移测试也适用）。
        if not _table_exists(conn, "users"):
            conn.execute(
                "CREATE TABLE users ("
                " user_key TEXT PRIMARY KEY, enabled INTEGER NOT NULL DEFAULT 0,"
                " auto_history INTEGER NOT NULL DEFAULT 0, store_topic INTEGER NOT NULL DEFAULT 0,"
                " context_revision INTEGER NOT NULL DEFAULT 0,"
                " context_dirty INTEGER NOT NULL DEFAULT 0,"
                " cleared_at TEXT NOT NULL DEFAULT '', disabled_at TEXT NOT NULL DEFAULT '',"
                " created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
        if not _table_exists(conn, "memories"):
            conn.execute(
                "CREATE TABLE memories ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, user_key TEXT NOT NULL,"
                " scope_type TEXT NOT NULL DEFAULT 'private',"
                " scope_key TEXT NOT NULL DEFAULT '', category TEXT NOT NULL,"
                " content TEXT NOT NULL, normalized_content TEXT NOT NULL,"
                " visibility TEXT NOT NULL DEFAULT 'private',"
                " created_at TEXT NOT NULL, updated_at TEXT NOT NULL, expires_at TEXT)")
        if not _table_exists(conn, "readings"):
            conn.execute(
                "CREATE TABLE readings ("
                " id INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT NOT NULL UNIQUE,"
                " user_key TEXT NOT NULL, scope_type TEXT NOT NULL DEFAULT 'private',"
                " scope_key TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,"
                " kind TEXT NOT NULL, spread TEXT NOT NULL, cards_json TEXT NOT NULL,"
                " topic_key TEXT NOT NULL DEFAULT '',"
                " conversation_scope TEXT NOT NULL DEFAULT 'private')")
        if not _table_exists(conn, "suppressed_topics"):
            conn.execute(
                "CREATE TABLE suppressed_topics ("
                " scope_type TEXT NOT NULL, scope_key TEXT NOT NULL,"
                " topic_key TEXT NOT NULL, created_at TEXT NOT NULL,"
                " PRIMARY KEY (scope_type, scope_key, topic_key))")

        if "scope_type" not in _table_columns(conn, "memories"):
            conn.execute(
                "ALTER TABLE memories ADD COLUMN scope_type TEXT NOT NULL DEFAULT 'private'")
            conn.execute(
                "ALTER TABLE memories ADD COLUMN scope_key TEXT NOT NULL DEFAULT ''")
        conn.execute("UPDATE memories SET scope_key = user_key WHERE scope_key = ''")
        conn.execute("DROP INDEX IF EXISTS uq_memories_dedupe")
        conn.execute("DROP INDEX IF EXISTS idx_memories_owner")
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_memories_dedupe"
            " ON memories(scope_type, scope_key, category, normalized_content)")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_memories_owner"
            " ON memories(scope_type, scope_key, updated_at DESC)")

        if "scope_type" not in _table_columns(conn, "readings"):
            conn.execute(
                "ALTER TABLE readings ADD COLUMN scope_type TEXT NOT NULL DEFAULT 'private'")
            conn.execute(
                "ALTER TABLE readings ADD COLUMN scope_key TEXT NOT NULL DEFAULT ''")
        conn.execute("UPDATE readings SET scope_key = user_key WHERE scope_key = ''")
        conn.execute("DROP INDEX IF EXISTS idx_readings_user_time")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_readings_scope_time"
            " ON readings(scope_type, scope_key, created_at DESC)")

        suppressed_columns = _table_columns(conn, "suppressed_topics")
        if "scope_type" not in suppressed_columns and "user_key" in suppressed_columns:
            conn.execute("ALTER TABLE suppressed_topics RENAME TO suppressed_topics_old")
            conn.execute(
                "CREATE TABLE suppressed_topics ("
                " scope_type TEXT NOT NULL, scope_key TEXT NOT NULL,"
                " topic_key TEXT NOT NULL, created_at TEXT NOT NULL,"
                " PRIMARY KEY (scope_type, scope_key, topic_key))")
            conn.execute(
                "INSERT OR IGNORE INTO suppressed_topics"
                "(scope_type, scope_key, topic_key, created_at)"
                " SELECT 'private', user_key, topic_key, created_at FROM suppressed_topics_old")
            conn.execute("DROP TABLE suppressed_topics_old")

        conn.executescript(SCHEMA_V4)
        conn.execute("PRAGMA user_version = 4")

    # ---- scope helpers -------------------------------------------------

    @staticmethod
    def _resolve_scope(scope_type: str | None, scope_key: str | None,
                       default_key: str) -> tuple[str, str]:
        resolved_type = scope_type or SCOPE_PRIVATE
        resolved_key = scope_key if scope_key is not None else default_key
        if resolved_type not in (SCOPE_PRIVATE, SCOPE_GROUP):
            raise ValueError(f"unknown scope type: {resolved_type!r}")
        return resolved_type, resolved_key

    @staticmethod
    def _bump_scope_revision(conn: sqlite3.Connection, scope_type: str,
                             scope_key: str, now: datetime) -> None:
        stamp = format_ts(now)
        if scope_type == SCOPE_PRIVATE:
            conn.execute(
                "UPDATE users SET context_revision = context_revision + 1,"
                " context_dirty = 1, updated_at = ? WHERE user_key = ?",
                (stamp, scope_key))
        else:
            conn.execute(
                "UPDATE group_scopes SET context_revision = context_revision + 1,"
                " updated_at = ? WHERE group_key = ?",
                (stamp, scope_key))

    # ---- users ---------------------------------------------------------

    def ensure_user(self, user_key: str, now: datetime) -> dict:
        stamp = format_ts(now)
        with self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO users(user_key, created_at, updated_at) VALUES(?,?,?)",
                (user_key, stamp, stamp),
            )
        user = self.get_user(user_key)
        if user is None:  # pragma: no cover - 插入后必然存在
            raise RuntimeError("user row vanished after insert")
        return user

    def enroll_user(self, user_key: str, now: datetime) -> bool:
        """首次事件登记：仅当用户行不存在时创建并三开；返回是否真的新建。"""
        stamp = format_ts(now)
        with self._connect(immediate=True) as conn:
            cursor = conn.execute(
                "INSERT OR IGNORE INTO users(user_key, enabled, auto_history, store_topic,"
                " created_at, updated_at) VALUES(?,1,1,1,?,?)",
                (user_key, stamp, stamp),
            )
            created = cursor.rowcount > 0
        return created

    def get_user(self, user_key: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE user_key = ?", (user_key,)
            ).fetchone()
        return dict(row) if row else None

    def set_user_flags(self, user_key: str, now: datetime, **flags: int) -> None:
        unknown = set(flags) - set(_USER_FIELDS)
        if unknown:
            raise ValueError(f"unknown user flags: {sorted(unknown)}")
        if not flags:
            return
        assignments = ", ".join(f"{name} = ?" for name in flags)
        with self._connect() as conn:
            conn.execute(
                f"UPDATE users SET {assignments}, updated_at = ? WHERE user_key = ?",
                (*[int(value) for value in flags.values()], format_ts(now), user_key),
            )

    def all_users(self, *, enabled_only: bool = False) -> list[dict]:
        sql = "SELECT * FROM users"
        if enabled_only:
            sql += " WHERE enabled = 1"
        with self._connect() as conn:
            return [dict(row) for row in conn.execute(sql)]

    def dirty_users(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM users WHERE context_dirty = 1"
            ).fetchall()
        return [dict(row) for row in rows]

    def set_context_dirty(self, user_key: str, dirty: bool, now: datetime) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE users SET context_dirty = ?, updated_at = ? WHERE user_key = ?",
                (1 if dirty else 0, format_ts(now), user_key),
            )

    def clear_dirty_if_revision(self, user_key: str, revision: int,
                                now: datetime, *, require_enabled: bool = True) -> bool:
        """只有 revision（与启用状态）仍匹配快照时才清 dirty。"""
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE users SET context_dirty = 0, updated_at = ?"
                " WHERE user_key = ? AND context_revision = ? AND enabled = ?",
                (format_ts(now), user_key, revision, 1 if require_enabled else 0),
            )
        return cursor.rowcount > 0

    def bump_revision(self, user_key: str, now: datetime) -> int:
        stamp = format_ts(now)
        with self._connect() as conn:
            conn.execute(
                "UPDATE users SET context_revision = context_revision + 1,"
                " context_dirty = 1, updated_at = ? WHERE user_key = ?",
                (stamp, user_key),
            )
            row = conn.execute(
                "SELECT context_revision FROM users WHERE user_key = ?", (user_key,)
            ).fetchone()
        return int(row["context_revision"]) if row else 0

    # ---- group scopes --------------------------------------------------

    def ensure_group_scope(self, group_key: str, now: datetime,
                           *, enabled: int = 1) -> dict:
        stamp = format_ts(now)
        with self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO group_scopes"
                "(group_key, enabled, created_at, updated_at) VALUES(?,?,?,?)",
                (group_key, int(enabled), stamp, stamp),
            )
        scope = self.get_group_scope(group_key)
        if scope is None:  # pragma: no cover - 插入后必然存在
            raise RuntimeError("group scope row vanished after insert")
        return scope

    def get_group_scope(self, group_key: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM group_scopes WHERE group_key = ?", (group_key,)
            ).fetchone()
        return dict(row) if row else None

    def all_group_scopes(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM group_scopes ORDER BY group_key ASC"
            ).fetchall()
        return [dict(row) for row in rows]

    def count_group_scopes(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM group_scopes").fetchone()
        return int(row["n"])

    def set_group_enabled(self, group_key: str, enabled: bool,
                          now: datetime) -> bool:
        stamp = format_ts(now)
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE group_scopes SET enabled = ?,"
                " context_revision = context_revision + 1, updated_at = ?"
                " WHERE group_key = ?",
                (1 if enabled else 0, stamp, group_key),
            )
            if cursor.rowcount > 0:
                return True
            if not enabled:
                return False
            conn.execute(
                "INSERT INTO group_scopes"
                "(group_key, enabled, created_at, updated_at) VALUES(?,1,?,?)",
                (group_key, stamp, stamp),
            )
        return True

    def clear_group_data(self, group_key: str, now: datetime) -> bool:
        stamp = format_ts(now)
        cleared = format_ts_precise(now)
        with self._connect(immediate=True) as conn:
            row = conn.execute(
                "SELECT group_key FROM group_scopes WHERE group_key = ?", (group_key,)
            ).fetchone()
            if row is None:
                return False
            conn.execute(
                "DELETE FROM memories WHERE scope_type = 'group' AND scope_key = ?",
                (group_key,))
            conn.execute(
                "DELETE FROM readings WHERE scope_type = 'group' AND scope_key = ?",
                (group_key,))
            conn.execute(
                "DELETE FROM suppressed_topics WHERE scope_type = 'group'"
                " AND scope_key = ?", (group_key,))
            conn.execute(
                "DELETE FROM memory_tags WHERE scope_type = 'group' AND scope_key = ?",
                (group_key,))
            conn.execute(
                "UPDATE group_scopes SET cleared_at = ?,"
                " context_revision = context_revision + 1, updated_at = ?"
                " WHERE group_key = ?", (cleared, stamp, group_key))
        return True

    # ---- explicit memories --------------------------------------------

    def save_memory(self, user_key: str, category: str, content: str,
                    normalized: str, now: datetime) -> int:
        """写入 / 去重一条显式记忆，并在同一事务里递增 revision。"""
        return self.save_memory_for_scope(
            SCOPE_PRIVATE, user_key, category, content, normalized, now)

    def save_memory_for_scope(self, scope_type: str, scope_key: str,
                              category: str, content: str, normalized: str,
                              now: datetime) -> int:
        stamp = format_ts(now)
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO memories(user_key, scope_type, scope_key, category,"
                " content, normalized_content, created_at, updated_at)"
                " VALUES(?,?,?,?,?,?,?,?)"
                " ON CONFLICT(scope_type, scope_key, category, normalized_content)"
                " DO UPDATE SET content = excluded.content, updated_at = excluded.updated_at",
                (scope_key, scope_type, scope_key, category, content, normalized,
                 stamp, stamp),
            )
            self._bump_scope_revision(conn, scope_type, scope_key, now)
            row = conn.execute(
                "SELECT id FROM memories WHERE scope_type = ? AND scope_key = ?"
                " AND category = ? AND normalized_content = ?",
                (scope_type, scope_key, category, normalized),
            ).fetchone()
        return int(row["id"])

    def remove_memory(self, user_key: str, memory_id: int, now: datetime) -> bool:
        """删除一条显式记忆；只有真的删到才在同一事务里递增 revision。"""
        stamp = format_ts(now)
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM memories WHERE scope_type = 'private'"
                " AND scope_key = ? AND id = ?", (user_key, memory_id)
            )
            removed = cursor.rowcount > 0
            if removed:
                conn.execute(
                    "UPDATE users SET context_revision = context_revision + 1,"
                    " context_dirty = 1, updated_at = ? WHERE user_key = ?",
                    (stamp, user_key),
                )
        return removed

    def disable_user(self, user_key: str, now: datetime) -> None:
        """关闭总开关：清三枚开关、记录 disabled_at，挡住停用前的旧事件。"""
        stamp = format_ts(now)
        disabled = format_ts_precise(now)
        with self._connect() as conn:
            conn.execute(
                "UPDATE users SET enabled = 0, auto_history = 0, store_topic = 0,"
                " context_revision = context_revision + 1, context_dirty = 0,"
                " disabled_at = ?, updated_at = ? WHERE user_key = ?",
                (disabled, stamp, user_key),
            )

    def upsert_memory(self, user_key: str, category: str, content: str,
                      normalized: str, now: datetime) -> int:
        stamp = format_ts(now)
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO memories(user_key, scope_type, scope_key, category,"
                " content, normalized_content, created_at, updated_at)"
                " VALUES(?, 'private', ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT(scope_type, scope_key, category, normalized_content)"
                " DO UPDATE SET content = excluded.content, updated_at = excluded.updated_at",
                (user_key, user_key, category, content, normalized, stamp, stamp),
            )
            row = conn.execute(
                "SELECT id FROM memories WHERE scope_type = 'private'"
                " AND scope_key = ? AND category = ? AND normalized_content = ?",
                (user_key, category, normalized),
            ).fetchone()
        return int(row["id"])

    def list_memories(self, user_key: str, now: datetime,
                      limit: int | None = 200, *,
                      scope_type: str = SCOPE_PRIVATE,
                      scope_key: str | None = None) -> list[ExplicitEntry]:
        st, sk = self._resolve_scope(scope_type, scope_key, user_key)
        stamp = format_ts(now)
        sql = ("SELECT id, category, content, updated_at FROM memories"
               " WHERE scope_type = ? AND scope_key = ?"
               " AND (expires_at IS NULL OR expires_at = '' OR expires_at > ?)"
               " ORDER BY updated_at DESC, id DESC")
        params: list = [st, sk, stamp]
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [ExplicitEntry(memory_id=int(row["id"]), category=row["category"],
                              content=row["content"], updated_at=row["updated_at"])
                for row in rows]

    def get_memory(self, user_key: str, memory_id: int, *,
                   scope_type: str = SCOPE_PRIVATE,
                   scope_key: str | None = None) -> dict | None:
        st, sk = self._resolve_scope(scope_type, scope_key, user_key)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM memories WHERE scope_type = ? AND scope_key = ? AND id = ?",
                (st, sk, memory_id),
            ).fetchone()
        return dict(row) if row else None

    def update_memory(self, user_key: str, memory_id: int, category: str,
                      content: str, normalized: str, now: datetime) -> str:
        """单事务更新内容/分类并递增 revision；失败保留旧内容。"""
        stamp = format_ts(now)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id FROM memories WHERE scope_type = 'private'"
                " AND scope_key = ? AND id = ?",
                (user_key, memory_id),
            ).fetchone()
            if row is None:
                return "missing"
            try:
                conn.execute(
                    "UPDATE memories SET category = ?, content = ?, normalized_content = ?,"
                    " updated_at = ? WHERE scope_type = 'private' AND scope_key = ? AND id = ?",
                    (category, content, normalized, stamp, user_key, memory_id),
                )
            except sqlite3.IntegrityError:
                return "duplicate"
            conn.execute(
                "UPDATE users SET context_revision = context_revision + 1,"
                " context_dirty = 1, updated_at = ? WHERE user_key = ?",
                (stamp, user_key),
            )
        return "ok"

    def delete_memory(self, user_key: str, memory_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM memories WHERE scope_type = 'private'"
                " AND scope_key = ? AND id = ?", (user_key, memory_id)
            )
        return cursor.rowcount > 0

    def count_memories(self, user_key: str, *, scope_type: str = SCOPE_PRIVATE,
                       scope_key: str | None = None) -> int:
        st, sk = self._resolve_scope(scope_type, scope_key, user_key)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM memories WHERE scope_type = ? AND scope_key = ?",
                (st, sk),
            ).fetchone()
        return int(row["n"])

    def count_memories_all(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM memories").fetchone()
        return int(row["n"])

    def count_readings_all(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM readings").fetchone()
        return int(row["n"])

    # ---- readings ------------------------------------------------------

    def set_flag_if_enabled(self, user_key: str, now: datetime, *,
                            auto_history: int | None = None,
                            store_topic: int | None = None,
                            require_auto: bool = False) -> str:
        """条件更新开关：只有用户仍启用（且需要时 auto_history=1）才写入。

        返回 ok / not_enabled / auto_required，用于堵住 disable 与 enable_* 的竞态。
        """
        assignments = []
        params = []
        if auto_history is not None:
            assignments.append("auto_history = ?")
            params.append(int(auto_history))
        if store_topic is not None:
            assignments.append("store_topic = ?")
            params.append(int(store_topic))
        if not assignments:
            raise ValueError("no flag to update")
        where = "user_key = ? AND enabled = 1"
        if require_auto:
            where += " AND auto_history = 1"
        with self._connect() as conn:
            cursor = conn.execute(
                f"UPDATE users SET {', '.join(assignments)}, updated_at = ?"
                f" WHERE {where}",
                (*params, format_ts(now), user_key),
            )
            if cursor.rowcount > 0:
                return "ok"
            row = conn.execute(
                "SELECT enabled, auto_history FROM users WHERE user_key = ?",
                (user_key,),
            ).fetchone()
        if row is None or not row["enabled"]:
            return "not_enabled"
        if require_auto and not row["auto_history"]:
            return "auto_required"
        return "not_enabled"

    def insert_reading(self, event: ReadingEvent, now: datetime) -> bool:
        cards_json = json.dumps([card.to_dict() for card in event.cards],
                                ensure_ascii=False, separators=(",", ":"))
        # 统一入库为秒精度：核心写的事件允许带微秒，混用两种精度会让字符串
        # 比较（cleared_at / 保留窗口 / 排序）在“同一秒”内判错。
        created_at = format_ts(parse_ts(event.created_at))
        with self._connect() as conn:
            cursor = conn.execute(
                "INSERT OR IGNORE INTO readings(event_id, user_key, scope_type, scope_key,"
                " created_at, kind, spread, cards_json, topic_key, conversation_scope)"
                " VALUES(?,?, 'private', ?, ?,?,?,?,?,?)",
                (event.event_id, event.user_key, event.user_key, created_at,
                 event.kind, event.spread, cards_json, event.topic_key,
                 event.conversation_scope),
            )
            inserted = cursor.rowcount > 0
            if inserted:
                conn.execute(
                    "UPDATE users SET context_revision = context_revision + 1,"
                    " context_dirty = 1, updated_at = ? WHERE user_key = ?",
                    (format_ts(now), event.user_key),
                )
        return inserted

    def insert_reading_guarded(self, event: ReadingEvent, now: datetime) -> str:
        """在同一写事务里复查 enabled / cleared_at，再决定是否入库。

        返回 inserted / duplicate / stale。stale 表示用户在消费前已关闭或已清空。
        """
        cards_json = json.dumps([card.to_dict() for card in event.cards],
                                ensure_ascii=False, separators=(",", ":"))
        created_at = format_ts(parse_ts(event.created_at))
        created_moment = parse_ts(event.created_at)
        with self._connect(immediate=True) as conn:
            row = conn.execute(
                "SELECT enabled, auto_history, store_topic, cleared_at, disabled_at"
                " FROM users WHERE user_key = ?",
                (event.user_key,),
            ).fetchone()
            if row is None or not row["enabled"] or not row["auto_history"]:
                return "stale"
            for cutoff in (row["cleared_at"] or "", row["disabled_at"] or ""):
                if not cutoff:
                    continue
                try:
                    if created_moment <= parse_ts(cutoff):
                        return "stale"
                except ValueError:
                    return "stale"
            topic_key = event.topic_key if row["store_topic"] else ""
            cursor = conn.execute(
                "INSERT OR IGNORE INTO readings(event_id, user_key, scope_type, scope_key,"
                " created_at, kind, spread, cards_json, topic_key, conversation_scope)"
                " VALUES(?,?,'private',?,?,?,?,?,?,?)",
                (event.event_id, event.user_key, event.user_key, created_at,
                 event.kind, event.spread, cards_json, topic_key,
                 event.conversation_scope),
            )
            if cursor.rowcount == 0:
                return "duplicate"
            conn.execute(
                "UPDATE users SET context_revision = context_revision + 1,"
                " context_dirty = 1, updated_at = ? WHERE user_key = ?",
                (format_ts(now), event.user_key),
            )
        return "inserted"

    def insert_group_reading_guarded(self, group_key: str, event: ReadingEvent,
                                     now: datetime) -> str:
        """群作用域占卜入库：校验群开关与清空时间，不触碰任何个人表。"""
        cards_json = json.dumps([card.to_dict() for card in event.cards],
                                ensure_ascii=False, separators=(",", ":"))
        created_at = format_ts(parse_ts(event.created_at))
        created_moment = parse_ts(event.created_at)
        with self._connect(immediate=True) as conn:
            row = conn.execute(
                "SELECT enabled, cleared_at, disabled_at FROM group_scopes"
                " WHERE group_key = ?", (group_key,)
            ).fetchone()
            if row is None or not row["enabled"]:
                return "stale"
            for cutoff in (row["cleared_at"] or "", row["disabled_at"] or ""):
                if not cutoff:
                    continue
                try:
                    if created_moment <= parse_ts(cutoff):
                        return "stale"
                except ValueError:
                    return "stale"
            cursor = conn.execute(
                "INSERT OR IGNORE INTO readings(event_id, user_key, scope_type, scope_key,"
                " created_at, kind, spread, cards_json, topic_key, conversation_scope)"
                " VALUES(?,?,'group',?,?,?,?,?,?,'group')",
                (event.event_id, event.user_key, group_key, created_at,
                 event.kind, event.spread, cards_json, event.topic_key),
            )
            if cursor.rowcount == 0:
                return "duplicate"
            conn.execute(
                "UPDATE group_scopes SET context_revision = context_revision + 1,"
                " updated_at = ? WHERE group_key = ?",
                (format_ts(now), group_key),
            )
        return "inserted"

    def last_reading_at(self, user_key: str, *,
                        scope_type: str = SCOPE_PRIVATE,
                        scope_key: str | None = None) -> str | None:
        st, sk = self._resolve_scope(scope_type, scope_key, user_key)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT MAX(created_at) AS last_at FROM readings"
                " WHERE scope_type = ? AND scope_key = ?",
                (st, sk),
            ).fetchone()
        return row["last_at"] or None

    def topic_stats(self, user_key: str, now: datetime,
                    max_events: int = READING_RETENTION_COUNT,
                    limit: int = 8, *,
                    scope_type: str = SCOPE_PRIVATE,
                    scope_key: str | None = None) -> list[TopicStat]:
        st, sk = self._resolve_scope(scope_type, scope_key, user_key)
        since = format_ts(add_days(now, -READING_RETENTION_DAYS))
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT topic_key, COUNT(*) AS count, MAX(created_at) AS last_at FROM ("
                "  SELECT topic_key, created_at FROM readings"
                "  WHERE scope_type = ? AND scope_key = ? AND topic_key <> ''"
                "  ORDER BY created_at DESC, id DESC LIMIT ?"
                ") WHERE created_at >= ?"
                " GROUP BY topic_key ORDER BY last_at DESC, topic_key ASC LIMIT ?",
                (st, sk, max_events, since, limit),
            ).fetchall()
        return [TopicStat(topic_key=row["topic_key"], count=int(row["count"]),
                          last_at=row["last_at"]) for row in rows]

    def purge_readings(self, user_key: str, now: datetime,
                       keep: int = READING_RETENTION_COUNT, *,
                       scope_type: str = SCOPE_PRIVATE,
                       scope_key: str | None = None) -> int:
        st, sk = self._resolve_scope(scope_type, scope_key, user_key)
        since = format_ts(add_days(now, -READING_RETENTION_DAYS))
        with self._connect() as conn:
            removed = conn.execute(
                "DELETE FROM readings WHERE scope_type = ? AND scope_key = ?"
                " AND id NOT IN ("
                "  SELECT id FROM readings WHERE scope_type = ? AND scope_key = ?"
                "  ORDER BY created_at DESC, id DESC LIMIT ?)",
                (st, sk, st, sk, keep),
            ).rowcount
            removed += conn.execute(
                "DELETE FROM readings WHERE scope_type = ? AND scope_key = ?"
                " AND created_at < ?", (st, sk, since),
            ).rowcount
        return max(0, removed)

    def suppressed_topics(self, user_key: str, *,
                          scope_type: str = SCOPE_PRIVATE,
                          scope_key: str | None = None) -> set[str]:
        st, sk = self._resolve_scope(scope_type, scope_key, user_key)
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT topic_key FROM suppressed_topics"
                " WHERE scope_type = ? AND scope_key = ?", (st, sk)
            ).fetchall()
        return {row["topic_key"] for row in rows}

    # ---- memory tags ---------------------------------------------------

    def upsert_memory_tag(self, scope_type: str, scope_key: str, tag_key: str,
                          day_key: str, label: str, value: str,
                          created_at: str, expires_at: str,
                          now: datetime) -> bool:
        """写入或刷新一条当日标签；相同内容不重复递增 revision。返回是否发生变更。"""
        with self._connect(immediate=True) as conn:
            existing = conn.execute(
                "SELECT label, value, created_at, expires_at FROM memory_tags"
                " WHERE scope_type = ? AND scope_key = ? AND tag_key = ? AND day_key = ?",
                (scope_type, scope_key, tag_key, day_key),
            ).fetchone()
            if existing is not None and (
                existing["label"], existing["value"], existing["created_at"],
                existing["expires_at"],
            ) == (label, value, created_at, expires_at):
                return False
            conn.execute(
                "INSERT INTO memory_tags(scope_type, scope_key, tag_key, day_key,"
                " label, value, created_at, expires_at) VALUES(?,?,?,?,?,?,?,?)"
                " ON CONFLICT(scope_type, scope_key, tag_key, day_key) DO UPDATE SET"
                " label = excluded.label, value = excluded.value,"
                " created_at = excluded.created_at, expires_at = excluded.expires_at",
                (scope_type, scope_key, tag_key, day_key, label, value,
                 created_at, expires_at),
            )
            self._bump_scope_revision(conn, scope_type, scope_key, now)
        return True

    def active_tags(self, scope_type: str, scope_key: str,
                    now: datetime, *, tag_key: str | None = None) -> list[dict]:
        stamp = format_ts(now)
        sql = ("SELECT tag_key, label, value, day_key, created_at, expires_at"
               " FROM memory_tags WHERE scope_type = ? AND scope_key = ?"
               " AND expires_at > ?")
        params: list = [scope_type, scope_key, stamp]
        if tag_key is not None:
            sql += " AND tag_key = ?"
            params.append(tag_key)
        sql += " ORDER BY day_key DESC, expires_at DESC"
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        result = []
        for row in rows:
            try:
                if parse_ts(row["expires_at"]) <= now:
                    continue
            except ValueError:
                continue
            result.append(dict(row))
        return result

    def delete_expired_tags(self, now: datetime) -> int:
        with self._connect() as conn:
            removed = conn.execute(
                "DELETE FROM memory_tags WHERE expires_at <= ?",
                (format_ts(now),),
            ).rowcount
        return int(removed)

    # ---- exports -------------------------------------------------------

    def add_export(self, user_key: str, filename: str, now: datetime) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO exports(user_key, filename, created_at)"
                " VALUES(?,?,?)",
                (user_key, filename, format_ts(now)),
            )

    def list_exports(self, user_key: str) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT filename FROM exports WHERE user_key = ?", (user_key,)
            ).fetchall()
        return [row["filename"] for row in rows]

    def stale_exports(self, user_key: str, keep: int) -> list[str]:
        """返回超出保留份数的旧导出文件名；索引行由调用方删文件成功后再删。"""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT filename FROM exports WHERE user_key = ? ORDER BY id DESC",
                (user_key,),
            ).fetchall()
        return [row["filename"] for row in rows[keep:]]

    def remove_export(self, user_key: str, filename: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM exports WHERE user_key = ? AND filename = ?",
                (user_key, filename),
            )

    # ---- webui bindings ------------------------------------------------

    def create_binding_code(self, code_hash: str, scope_key: str,
                            created_at: datetime, expires_at: datetime) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO webui_binding_codes"
                "(code_hash, scope_key, created_at, expires_at) VALUES(?,?,?,?)",
                (code_hash, scope_key, format_ts(created_at),
                 format_ts(expires_at)),
            )

    def consume_binding_code(self, code_hash: str, now: datetime) -> str | None:
        with self._connect(immediate=True) as conn:
            row = conn.execute(
                "SELECT scope_key, expires_at FROM webui_binding_codes"
                " WHERE code_hash = ?", (code_hash,)
            ).fetchone()
            if row is None:
                return None
            conn.execute(
                "DELETE FROM webui_binding_codes WHERE code_hash = ?", (code_hash,))
        try:
            if parse_ts(row["expires_at"]) <= now:
                return None
        except ValueError:
            return None
        return str(row["scope_key"])

    def prune_binding_codes(self, now: datetime) -> int:
        with self._connect() as conn:
            removed = conn.execute(
                "DELETE FROM webui_binding_codes WHERE expires_at <= ?",
                (format_ts(now),),
            ).rowcount
        return int(removed)

    def bind_identity(self, username: str, scope_key: str,
                      now: datetime) -> str:
        stamp = format_ts(now)
        with self._connect(immediate=True) as conn:
            existing_user = conn.execute(
                "SELECT scope_key FROM webui_identity_bindings WHERE username = ?",
                (username,),
            ).fetchone()
            if existing_user is not None:
                return "ok" if existing_user["scope_key"] == scope_key else "already_bound"
            existing_scope = conn.execute(
                "SELECT username FROM webui_identity_bindings WHERE scope_key = ?",
                (scope_key,),
            ).fetchone()
            if existing_scope is not None:
                return "identity_bound"
            conn.execute(
                "INSERT INTO webui_identity_bindings"
                "(username, scope_type, scope_key, bound_at) VALUES(?,'private',?,?)",
                (username, scope_key, stamp),
            )
        return "ok"

    def get_binding(self, username: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM webui_identity_bindings WHERE username = ?",
                (username,),
            ).fetchone()
        return dict(row) if row else None

    def unbind_identity(self, username: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM webui_identity_bindings WHERE username = ?", (username,))
        return cursor.rowcount > 0

    # ---- clear ---------------------------------------------------------

    def clear_user_data(self, user_key: str, now: datetime) -> None:
        stamp = format_ts(now)
        cleared = format_ts_precise(now)
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM memories WHERE scope_type = 'private' AND scope_key = ?",
                (user_key,))
            conn.execute(
                "DELETE FROM readings WHERE scope_type = 'private' AND scope_key = ?",
                (user_key,))
            conn.execute(
                "DELETE FROM suppressed_topics WHERE scope_type = 'private'"
                " AND scope_key = ?", (user_key,))
            conn.execute(
                "DELETE FROM memory_tags WHERE scope_type = 'private' AND scope_key = ?",
                (user_key,))
            conn.execute(
                "UPDATE users SET cleared_at = ?,"
                " context_revision = context_revision + 1, context_dirty = 1,"
                " updated_at = ? WHERE user_key = ?",
                (cleared, stamp, user_key),
            )
