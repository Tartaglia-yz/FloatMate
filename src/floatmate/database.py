from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QStandardPaths


class ConversationLimitError(sqlite3.IntegrityError):
    """The maximum number of unsaved conversations has been reached."""


class Database:
    DEFAULT_CHAT_HISTORY_LIMIT = 30
    CHAT_CONVERSATION_LIMIT = 10
    EVENT_REMINDER_LEAD_MINUTES = 15

    def __init__(self) -> None:
        data_dir = Path(
            QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
        )
        data_dir.mkdir(parents=True, exist_ok=True)
        self.path = data_dir / "floatmate.sqlite3"
        self.connection = sqlite3.connect(self.path)
        self.connection.row_factory = sqlite3.Row
        self._initialize()

    def _initialize(self) -> None:
        is_new_database = self.connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' "
            "AND name NOT LIKE 'sqlite_%' LIMIT 1"
        ).fetchone() is None
        with self.connection:
            self.connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS todos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    done INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    starts_at TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS chat_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_content TEXT NOT NULL,
                    assistant_content TEXT NOT NULL,
                    is_starred INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    is_starred INTEGER NOT NULL DEFAULT 0,
                    last_activity INTEGER NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS conversation_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id INTEGER NOT NULL REFERENCES conversations(id),
                    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    created_at TEXT
                );
                """
            )
            columns = {
                row["name"] for row in self.connection.execute(
                    "PRAGMA table_info(conversation_messages)"
                )
            }
            if "created_at" not in columns:
                self.connection.execute(
                    "ALTER TABLE conversation_messages ADD COLUMN created_at TEXT"
                )
            if is_new_database:
                self.connection.executemany(
                    "INSERT INTO todos (title, done) VALUES (?, ?)",
                    [
                        ("整理本周工作计划", 0),
                        ("给项目做一次代码备份", 0),
                        ("阅读 20 分钟", 1),
                    ],
                )
                today = date.today()
                self.connection.executemany(
                    "INSERT INTO events (title, starts_at) VALUES (?, ?)",
                    [
                        ("产品需求同步", f"{today.isoformat()} 15:00"),
                        (
                            "整理会议纪要",
                            f"{(today + timedelta(days=1)).isoformat()} 10:30",
                        ),
                    ],
                )
            event_columns = {
                row["name"] for row in self.connection.execute("PRAGMA table_info(events)")
            }
            if "reminder_at" not in event_columns:
                self.connection.execute("ALTER TABLE events ADD COLUMN reminder_at TEXT")
                self.connection.execute("UPDATE events SET reminder_at = starts_at")
            if self._get_setting("schedule/advance_reminders_migrated") is None:
                now = datetime.now().isoformat(sep=" ")
                self.connection.execute(
                    "UPDATE events SET reminder_at = datetime(starts_at, ?) "
                    "WHERE reminder_at = starts_at AND julianday(starts_at) > julianday(?) "
                    "AND julianday(datetime(starts_at, ?)) > julianday(?)",
                    (
                        f"-{self.EVENT_REMINDER_LEAD_MINUTES} minutes",
                        now,
                        f"-{self.EVENT_REMINDER_LEAD_MINUTES} minutes",
                        now,
                    ),
                )
                self.connection.execute(
                    "INSERT INTO app_settings (key, value) VALUES "
                    "('schedule/advance_reminders_migrated', '1')"
                )
            has_messages = self.connection.execute(
                "SELECT COUNT(*) FROM messages"
            ).fetchone()[0]
            if not has_messages:
                self.connection.execute(
                    "INSERT INTO messages (role, content) VALUES (?, ?)",
                    ("assistant", "你好，我是 FloatMate 演示助手。今天想先处理什么？"),
                )

            self.connection.execute(
                "INSERT OR IGNORE INTO app_settings (key, value) VALUES (?, ?)",
                ("chat/history_limit", str(self.DEFAULT_CHAT_HISTORY_LIMIT)),
            )

            has_chat_records = self.connection.execute(
                "SELECT COUNT(*) FROM chat_records"
            ).fetchone()[0]
            if not has_chat_records and has_messages:
                legacy_rows = list(
                    self.connection.execute(
                        "SELECT role, content, created_at FROM messages ORDER BY id"
                    )
                )
                pending_user: str | None = None
                for row in legacy_rows:
                    if row["role"] == "user":
                        pending_user = row["content"]
                        continue
                    if pending_user is not None and row["role"] == "assistant":
                        self.connection.execute(
                            """
                            INSERT INTO chat_records (
                                user_content,
                                assistant_content,
                                is_starred,
                                created_at
                            ) VALUES (?, ?, 0, ?)
                            """,
                            (pending_user, row["content"], row["created_at"]),
                        )
                        pending_user = None

            if self._get_setting("chat/conversations_migrated") is None:
                records = list(self.connection.execute(
                    "SELECT * FROM chat_records ORDER BY id"
                ))
                legacy_messages = list(self.connection.execute(
                    "SELECT role, content, created_at FROM messages ORDER BY id"
                ))
                if records or any(row["role"] == "user" for row in legacy_messages):
                    cursor = self.connection.execute(
                        "INSERT INTO conversations (is_starred, last_activity) VALUES (?, 1)",
                        (int(any(row["is_starred"] for row in records)),),
                    )
                    conversation_id = cursor.lastrowid
                    if records:
                        messages = [
                            (conversation_id, role, row[column], row["created_at"])
                            for row in records
                            for role, column in (("user", "user_content"), ("assistant", "assistant_content"))
                        ]
                    else:
                        messages = [
                            (conversation_id, row["role"], row["content"], row["created_at"])
                            for row in legacy_messages
                        ]
                    self.connection.executemany(
                        "INSERT INTO conversation_messages (conversation_id, role, content, created_at) VALUES (?, ?, ?, ?)",
                        messages,
                    )
                self.connection.execute(
                    "INSERT INTO app_settings (key, value) VALUES ('chat/conversations_migrated', '1')"
                )

    def todos(self) -> list[sqlite3.Row]:
        return list(
            self.connection.execute(
                "SELECT id, title, done FROM todos ORDER BY done, id DESC"
            )
        )

    def add_todo(self, title: str) -> None:
        with self.connection:
            self.connection.execute("INSERT INTO todos (title) VALUES (?)", (title,))

    def set_todo_done(self, todo_id: int, done: bool) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE todos SET done = ? WHERE id = ?", (int(done), todo_id)
            )

    def update_todo(self, todo_id: int, title: str) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE todos SET title = ? WHERE id = ?", (title, todo_id)
            )

    def delete_todo(self, todo_id: int) -> None:
        with self.connection:
            self.connection.execute("DELETE FROM todos WHERE id = ?", (todo_id,))

    def clear_completed_todos(self) -> None:
        with self.connection:
            self.connection.execute("DELETE FROM todos WHERE done = 1")

    def events(self) -> list[sqlite3.Row]:
        return list(
            self.connection.execute(
                "SELECT id, title, starts_at FROM events ORDER BY starts_at"
            )
        )

    def add_event(self, title: str, starts_at: str) -> None:
        with self.connection:
            self.connection.execute(
                "INSERT INTO events (title, starts_at, reminder_at) VALUES (?, ?, ?)",
                (title, starts_at, self._future_reminder(starts_at)),
            )

    def update_event(self, event_id: int, title: str, starts_at: str) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE events SET title = ?, reminder_at = CASE WHEN starts_at != ? "
                "THEN ? ELSE reminder_at END, starts_at = ? WHERE id = ?",
                (title, starts_at, self._future_reminder(starts_at), starts_at, event_id),
            )

    @classmethod
    def _future_reminder(cls, starts_at: str) -> str | None:
        start = datetime.fromisoformat(starts_at)
        now = datetime.now()
        if start <= now:
            return None
        reminder = max(now, start - timedelta(minutes=cls.EVENT_REMINDER_LEAD_MINUTES))
        return reminder.isoformat(sep=" ")

    def discard_missed_reminders(self, now: datetime) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE events SET reminder_at = NULL "
                "WHERE reminder_at IS NOT NULL AND "
                "(julianday(reminder_at) < julianday(?) "
                "OR julianday(reminder_at) > julianday(starts_at))",
                (now.isoformat(sep=" "),),
            )

    def due_reminder(self, now: datetime) -> sqlite3.Row | None:
        return self.connection.execute(
            "SELECT id, title, starts_at, reminder_at FROM events "
            "WHERE reminder_at IS NOT NULL AND julianday(reminder_at) <= julianday(?) "
            "AND julianday(reminder_at) <= julianday(starts_at) "
            "ORDER BY julianday(reminder_at), id LIMIT 1",
            (now.isoformat(sep=" "),),
        ).fetchone()

    def event_reminder(self, event_id: int) -> sqlite3.Row | None:
        return self.connection.execute(
            "SELECT id, title, starts_at, reminder_at FROM events WHERE id = ?",
            (event_id,),
        ).fetchone()

    def reschedule_reminder(
        self, event_id: int, expected_at: str, reminder_at: str | None
    ) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE events SET reminder_at = ? WHERE id = ? AND reminder_at = ?",
                (reminder_at, event_id, expected_at),
            )

    def purge_expired_events(self, now: datetime) -> int:
        cutoff = (now - timedelta(days=1)).isoformat(sep=" ")
        with self.connection:
            cursor = self.connection.execute(
                "DELETE FROM events WHERE julianday(starts_at) < julianday(?)",
                (cutoff,),
            )
            return cursor.rowcount

    def delete_event(self, event_id: int) -> None:
        with self.connection:
            self.connection.execute("DELETE FROM events WHERE id = ?", (event_id,))

    def conversations(self) -> list[sqlite3.Row]:
        return list(self.connection.execute(
            """
            SELECT c.id, c.is_starred, c.created_at,
                COALESCE((SELECT content FROM conversation_messages m
                          WHERE m.conversation_id = c.id AND m.role = 'user'
                          ORDER BY m.id LIMIT 1), '新对话') AS title
            FROM conversations c ORDER BY c.last_activity DESC, c.id DESC
            """
        ))

    def conversation_messages(self, conversation_id: int) -> list[sqlite3.Row]:
        return list(self.connection.execute(
            """SELECT role, content, created_at,
                      strftime('%Y-%m-%d %H:%M', created_at, 'localtime') AS local_time
               FROM conversation_messages WHERE conversation_id = ? ORDER BY id""",
            (conversation_id,),
        ))

    def create_conversation(self) -> int:
        with self.connection:
            return self._insert_conversation()

    def unstarred_conversation_count(self) -> int:
        return int(self.connection.execute(
            "SELECT COUNT(*) FROM conversations WHERE is_starred = 0"
        ).fetchone()[0])

    def _insert_conversation(self) -> int:
        cursor = self.connection.execute(
            """INSERT INTO conversations (last_activity)
               SELECT COALESCE(MAX(last_activity), 0) + 1 FROM conversations
               HAVING COUNT(CASE WHEN is_starred = 0 THEN 1 END) < ?""",
            (self.CHAT_CONVERSATION_LIMIT,),
        )
        if cursor.rowcount == 0:
            raise ConversationLimitError("未保存对话已达到数量上限")
        conversation_id = cursor.lastrowid
        if conversation_id is None:
            raise sqlite3.DatabaseError("创建对话后未返回 ID")
        return conversation_id

    def create_conversation_with_exchange(
        self, user: str, assistant: str, *, user_created_at: str | None = None,
    ) -> int:
        with self.connection:
            conversation_id = self._insert_conversation()
            self._insert_conversation_exchange(
                conversation_id, user, assistant, user_created_at=user_created_at,
            )
            return conversation_id

    def add_conversation_exchange(
        self, conversation_id: int, user: str, assistant: str, *,
        user_created_at: str | None = None,
    ) -> None:
        with self.connection:
            self._insert_conversation_exchange(
                conversation_id, user, assistant, user_created_at=user_created_at,
            )

    def _insert_conversation_exchange(
        self, conversation_id: int, user: str, assistant: str, *,
        user_created_at: str | None = None,
    ) -> None:
        self.connection.executemany(
            """INSERT INTO conversation_messages (conversation_id, role, content, created_at)
               VALUES (?, ?, ?, COALESCE(?, CURRENT_TIMESTAMP))""",
            [
                (conversation_id, "user", user, user_created_at),
                (conversation_id, "assistant", assistant, None),
            ],
        )
        self.connection.execute(
            "UPDATE conversations SET last_activity = (SELECT MAX(last_activity) + 1 FROM conversations) WHERE id = ?",
            (conversation_id,),
        )

    def set_conversation_starred(self, conversation_id: int, starred: bool) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE conversations SET is_starred = ? WHERE id = ?", (int(starred), conversation_id)
            )

    def delete_conversation(self, conversation_id: int) -> None:
        with self.connection:
            self.connection.execute("DELETE FROM conversation_messages WHERE conversation_id = ?", (conversation_id,))
            self.connection.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))

    def messages(self) -> list[sqlite3.Row]:
        has_chat_records = self.connection.execute(
            "SELECT COUNT(*) FROM chat_records"
        ).fetchone()[0]
        if has_chat_records:
            return list(
                self.connection.execute(
                    """
                    SELECT role, content
                    FROM (
                        SELECT id * 2 AS sort_order, 'user' AS role, user_content AS content
                        FROM chat_records
                        UNION ALL
                        SELECT id * 2 + 1 AS sort_order, 'assistant' AS role, assistant_content AS content
                        FROM chat_records
                    )
                    ORDER BY sort_order
                    """
                )
            )
        return list(
            self.connection.execute(
                "SELECT role, content FROM messages ORDER BY id"
            )
        )

    def add_message(self, role: str, content: str) -> None:
        with self.connection:
            self.connection.execute(
                "INSERT INTO messages (role, content) VALUES (?, ?)",
                (role, content),
            )

    def chat_history_limit(self) -> int:
        value = self._get_setting("chat/history_limit")
        if value is None:
            return self.DEFAULT_CHAT_HISTORY_LIMIT
        try:
            return max(0, int(value))
        except ValueError:
            return self.DEFAULT_CHAT_HISTORY_LIMIT

    def set_chat_history_limit(self, limit: int) -> None:
        limit = max(0, limit)
        self._set_setting("chat/history_limit", str(limit))
        self._prune_chat_records()

    def chat_records(self) -> list[sqlite3.Row]:
        return list(
            self.connection.execute(
                """
                SELECT id, user_content, assistant_content, is_starred, created_at
                FROM chat_records
                ORDER BY id
                """
            )
        )

    def add_chat_record(self, user_content: str, assistant_content: str) -> None:
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO chat_records (user_content, assistant_content)
                VALUES (?, ?)
                """,
                (user_content, assistant_content),
            )
        self._prune_chat_records()

    def set_chat_record_starred(self, record_id: int, starred: bool) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE chat_records SET is_starred = ? WHERE id = ?",
                (int(starred), record_id),
            )
        self._prune_chat_records()

    def delete_chat_record(self, record_id: int) -> None:
        with self.connection:
            self.connection.execute("DELETE FROM chat_records WHERE id = ?", (record_id,))

    def _prune_chat_records(self) -> None:
        overflow = (
            self.connection.execute(
                "SELECT COUNT(*) FROM chat_records WHERE is_starred = 0"
            ).fetchone()[0]
            - self.chat_history_limit()
        )
        if overflow <= 0:
            return
        with self.connection:
            self.connection.execute(
                """
                DELETE FROM chat_records
                WHERE id IN (
                    SELECT id
                    FROM chat_records
                    WHERE is_starred = 0
                    ORDER BY id ASC
                    LIMIT ?
                )
                """,
                (overflow,),
            )

    def _get_setting(self, key: str) -> str | None:
        row = self.connection.execute(
            "SELECT value FROM app_settings WHERE key = ?",
            (key,),
        ).fetchone()
        if row is None:
            return None
        return str(row["value"])

    def _set_setting(self, key: str, value: str) -> None:
        with self.connection:
            self.connection.execute(
                """
                INSERT INTO app_settings (key, value)
                VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, value),
            )

    def close(self) -> None:
        self.connection.close()
