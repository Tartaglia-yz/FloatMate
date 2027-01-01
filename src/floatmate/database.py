from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import TypedDict

from PySide6.QtCore import QStandardPaths


class ConversationLimitError(sqlite3.IntegrityError):
    """The maximum number of unsaved conversations has been reached."""


class EventOccurrence(TypedDict):
    id: int
    title: str
    details: str
    starts_at: str
    duration_minutes: int
    recurrence: str
    recurrence_until: str | None
    occurrence_start: str
    reminder_at: str | None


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
                    details TEXT NOT NULL DEFAULT '',
                    starts_at TEXT NOT NULL,
                    duration_minutes INTEGER NOT NULL DEFAULT 30,
                    recurrence TEXT NOT NULL DEFAULT 'none',
                    recurrence_until TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS event_occurrences (
                    event_id INTEGER NOT NULL REFERENCES events(id),
                    occurrence_start TEXT NOT NULL,
                    title_override TEXT,
                    details_override TEXT,
                    starts_at_override TEXT,
                    duration_minutes_override INTEGER,
                    reminder_at TEXT,
                    dismissed INTEGER NOT NULL DEFAULT 0,
                    cancelled INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (event_id, occurrence_start)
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
            for name, declaration in (
                ("details", "TEXT NOT NULL DEFAULT ''"),
                ("duration_minutes", "INTEGER NOT NULL DEFAULT 30"),
                ("recurrence", "TEXT NOT NULL DEFAULT 'none'"),
                ("recurrence_until", "TEXT"),
            ):
                if name not in event_columns:
                    self.connection.execute(
                        f"ALTER TABLE events ADD COLUMN {name} {declaration}"
                    )
            occurrence_columns = {
                row["name"] for row in self.connection.execute(
                    "PRAGMA table_info(event_occurrences)"
                )
            }
            if "details_override" not in occurrence_columns:
                self.connection.execute(
                    "ALTER TABLE event_occurrences ADD COLUMN details_override TEXT"
                )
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
                "SELECT id, title, details, starts_at, duration_minutes, recurrence, "
                "recurrence_until FROM events ORDER BY starts_at"
            )
        )

    def add_event(
        self,
        title: str,
        starts_at: str,
        duration_minutes: int = 30,
        recurrence: str = "none",
        recurrence_until: str | None = None,
        details: str = "",
    ) -> None:
        self._validate_event_duration(duration_minutes)
        if recurrence not in {"none", "daily", "weekly", "monthly"}:
            raise ValueError("Unsupported recurrence rule.")
        if recurrence_until is not None:
            until = date.fromisoformat(recurrence_until)
            if until < datetime.fromisoformat(starts_at).date():
                raise ValueError("Recurrence end date cannot be before the start date.")
        with self.connection:
            self.connection.execute(
                "INSERT INTO events (title, details, starts_at, duration_minutes, "
                "recurrence, recurrence_until, reminder_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    title,
                    details,
                    starts_at,
                    duration_minutes,
                    recurrence,
                    recurrence_until if recurrence != "none" else None,
                    self._future_reminder(starts_at) if recurrence == "none" else None,
                ),
            )

    @staticmethod
    def _validate_event_duration(duration_minutes: int) -> None:
        if duration_minutes < 15 or duration_minutes > 1440 or duration_minutes % 15:
            raise ValueError("Duration must be a 15-minute increment between 15 and 1440.")

    def update_event(
        self,
        event_id: int,
        title: str,
        starts_at: str,
        duration_minutes: int | None = None,
        details: str | None = None,
    ) -> None:
        if duration_minutes is not None:
            self._validate_event_duration(duration_minutes)
        with self.connection:
            self.connection.execute(
                "UPDATE events SET title = ?, details = COALESCE(?, details), "
                "duration_minutes = COALESCE(?, duration_minutes), "
                "reminder_at = CASE WHEN starts_at != ? "
                "THEN ? ELSE reminder_at END, starts_at = ? WHERE id = ?",
                (
                    title,
                    details,
                    duration_minutes,
                    starts_at,
                    self._future_reminder(starts_at),
                    starts_at,
                    event_id,
                ),
            )

    def events_between(self, start: datetime, end: datetime) -> list[EventOccurrence]:
        if end <= start:
            return []
        rows = list(
            self.connection.execute(
                "SELECT id, title, details, starts_at, duration_minutes, recurrence, "
                "recurrence_until, reminder_at FROM events"
            )
        )
        occurrences: list[EventOccurrence] = []
        for event in rows:
            base_start = datetime.fromisoformat(event["starts_at"])
            recurrence = event["recurrence"]
            if recurrence == "none":
                if start <= base_start < end:
                    occurrences.append(self._occurrence_row(event, base_start, None))
                continue

            until = (
                date.fromisoformat(event["recurrence_until"])
                if event["recurrence_until"] else None
            )
            first_day = max(start.date(), base_start.date())
            last_day = min(end.date(), until) if until is not None else end.date()
            exceptions = {
                row["occurrence_start"]: row
                for row in self.connection.execute(
                    "SELECT * FROM event_occurrences WHERE event_id = ?",
                    (event["id"],),
                )
            }
            seen_exceptions: set[str] = set()
            day = first_day
            while day <= last_day:
                if self._matches_recurrence(day, base_start.date(), recurrence):
                    occurrence_start = datetime.combine(
                        day, base_start.time().replace(second=0, microsecond=0)
                    )
                    key = occurrence_start.isoformat(sep=" ", timespec="minutes")
                    exception = exceptions.get(key)
                    if exception is not None:
                        seen_exceptions.add(key)
                    if exception is None or not exception["cancelled"]:
                        occurrence = self._occurrence_row(event, occurrence_start, exception)
                        effective_start = datetime.fromisoformat(str(occurrence["starts_at"]))
                        if start <= effective_start < end:
                            occurrences.append(occurrence)
                day += timedelta(days=1)

            for exception in exceptions.values():
                if (
                    exception["occurrence_start"] in seen_exceptions
                    or exception["cancelled"]
                    or not exception["starts_at_override"]
                ):
                    continue
                original = datetime.fromisoformat(exception["occurrence_start"])
                occurrence = self._occurrence_row(event, original, exception)
                effective_start = datetime.fromisoformat(str(occurrence["starts_at"]))
                if start <= effective_start < end:
                    occurrences.append(occurrence)

        occurrences.sort(key=lambda row: (str(row["starts_at"]), int(row["id"])))
        return occurrences

    @staticmethod
    def _matches_recurrence(day: date, first_day: date, recurrence: str) -> bool:
        if day < first_day:
            return False
        if recurrence == "daily":
            return True
        if recurrence == "weekly":
            return day.weekday() == first_day.weekday()
        if recurrence == "monthly":
            return day.day == first_day.day
        return False

    @staticmethod
    def _occurrence_row(
        event: sqlite3.Row,
        occurrence_start: datetime,
        exception: sqlite3.Row | None,
    ) -> EventOccurrence:
        starts_at = (
            exception["starts_at_override"]
            if exception is not None and exception["starts_at_override"]
            else occurrence_start.isoformat(sep=" ", timespec="minutes")
        )
        title = (
            exception["title_override"]
            if exception is not None and exception["title_override"] is not None
            else event["title"]
        )
        details = (
            exception["details_override"]
            if exception is not None and exception["details_override"] is not None
            else event["details"]
        )
        duration = (
            exception["duration_minutes_override"]
            if exception is not None and exception["duration_minutes_override"] is not None
            else event["duration_minutes"]
        )
        if event["recurrence"] == "none":
            reminder_at = event["reminder_at"]
        elif exception is not None and exception["dismissed"]:
            reminder_at = None
        elif exception is not None and exception["reminder_at"] is not None:
            reminder_at = exception["reminder_at"]
        else:
            reminder_at = (
                datetime.fromisoformat(str(starts_at))
                - timedelta(minutes=Database.EVENT_REMINDER_LEAD_MINUTES)
            ).isoformat(sep=" ")
        return {
            "id": event["id"],
            "title": title,
            "details": details,
            "starts_at": starts_at,
            "duration_minutes": duration,
            "recurrence": event["recurrence"],
            "recurrence_until": event["recurrence_until"],
            "occurrence_start": occurrence_start.isoformat(
                sep=" ", timespec="minutes"
            ),
            "reminder_at": reminder_at,
        }

    def events_for_date(self, event_date: date) -> list[EventOccurrence]:
        start = datetime.combine(event_date, datetime.min.time())
        return self.events_between(start, start + timedelta(days=1))

    def upcoming_events(self, now: datetime) -> list[EventOccurrence]:
        horizon = now + timedelta(days=366)
        upcoming = self.events_between(now, horizon)
        upcoming.extend(
            self._occurrence_row(
                event, datetime.fromisoformat(event["starts_at"]), None
            )
            for event in self.connection.execute(
                "SELECT id, title, details, starts_at, duration_minutes, recurrence, "
                "recurrence_until, reminder_at FROM events "
                "WHERE julianday(starts_at) >= julianday(?)",
                (horizon.isoformat(sep=" "),),
            )
        )
        upcoming.sort(key=lambda row: str(row["starts_at"]))
        return upcoming

    def _get_occurrence(
        self, event_id: int, occurrence_start: str
    ) -> EventOccurrence | None:
        event = self.connection.execute(
            "SELECT id, title, details, starts_at, duration_minutes, recurrence, "
            "recurrence_until, reminder_at FROM events WHERE id = ?",
            (event_id,),
        ).fetchone()
        if event is None:
            return None
        original_start = datetime.fromisoformat(occurrence_start)
        base_start = datetime.fromisoformat(event["starts_at"])
        if event["recurrence"] == "none":
            if original_start != base_start:
                return None
            return self._occurrence_row(event, original_start, None)
        until = (
            date.fromisoformat(event["recurrence_until"])
            if event["recurrence_until"] else None
        )
        if (
            original_start.date() < base_start.date()
            or (until is not None and original_start.date() > until)
            or not self._matches_recurrence(
                original_start.date(), base_start.date(), event["recurrence"]
            )
        ):
            return None
        exception = self.connection.execute(
            "SELECT * FROM event_occurrences WHERE event_id = ? AND occurrence_start = ?",
            (event_id, occurrence_start),
        ).fetchone()
        if exception is not None and exception["cancelled"]:
            return None
        return self._occurrence_row(event, original_start, exception)

    def update_event_occurrence(
        self,
        event_id: int,
        occurrence_start: str,
        title: str,
        starts_at: str,
        duration_minutes: int,
        details: str | None = None,
    ) -> None:
        self._validate_event_duration(duration_minutes)
        current = self._get_occurrence(event_id, occurrence_start)
        if current is None or current["recurrence"] == "none":
            raise ValueError("The recurring event occurrence no longer exists.")
        changed_start = current["starts_at"] != starts_at
        reminder_at = (
            self._future_reminder(starts_at) if changed_start else current["reminder_at"]
        )
        dismissed = int(not changed_start and reminder_at is None)
        with self.connection:
            self.connection.execute(
                "INSERT INTO event_occurrences "
                "(event_id, occurrence_start, title_override, details_override, "
                "starts_at_override, duration_minutes_override, reminder_at, "
                "dismissed, cancelled) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0) "
                "ON CONFLICT(event_id, occurrence_start) DO UPDATE SET "
                "title_override = excluded.title_override, "
                "details_override = COALESCE(excluded.details_override, "
                "event_occurrences.details_override), "
                "starts_at_override = excluded.starts_at_override, "
                "duration_minutes_override = excluded.duration_minutes_override, "
                "reminder_at = excluded.reminder_at, dismissed = excluded.dismissed, "
                "cancelled = 0",
                (
                    event_id,
                    occurrence_start,
                    title,
                    details,
                    starts_at if starts_at != occurrence_start else None,
                    duration_minutes,
                    reminder_at,
                    dismissed,
                ),
            )

    def delete_event_occurrence(self, event_id: int, occurrence_start: str) -> None:
        current = self._get_occurrence(event_id, occurrence_start)
        if current is None:
            return
        if current["recurrence"] == "none":
            self.delete_event(event_id)
            return
        with self.connection:
            self.connection.execute(
                "INSERT INTO event_occurrences (event_id, occurrence_start, cancelled) "
                "VALUES (?, ?, 1) ON CONFLICT(event_id, occurrence_start) "
                "DO UPDATE SET cancelled = 1",
                (event_id, occurrence_start),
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
            upcoming = self.events_between(now, now + timedelta(days=1))
            for occurrence in upcoming:
                reminder_at = occurrence["reminder_at"]
                if (
                    occurrence["recurrence"] == "none"
                    or reminder_at is None
                    or datetime.fromisoformat(reminder_at) >= now
                ):
                    continue
                self.connection.execute(
                    "INSERT INTO event_occurrences "
                    "(event_id, occurrence_start, dismissed) VALUES (?, ?, 1) "
                    "ON CONFLICT(event_id, occurrence_start) DO UPDATE SET "
                    "reminder_at = NULL, dismissed = 1",
                    (occurrence["id"], occurrence["occurrence_start"]),
                )

    def due_reminder(self, now: datetime) -> EventOccurrence | None:
        reminder_window_start = now - timedelta(minutes=1)
        candidates = [
            row for row in self.events_between(
                reminder_window_start, now + timedelta(days=1)
            )
            if row["reminder_at"] is not None
            and datetime.fromisoformat(str(row["starts_at"])) >= reminder_window_start
            and datetime.fromisoformat(str(row["reminder_at"])) <= now
            and datetime.fromisoformat(str(row["reminder_at"]))
            <= datetime.fromisoformat(str(row["starts_at"]))
        ]
        return min(
            candidates,
            key=lambda row: (str(row["reminder_at"]), int(row["id"])),
            default=None,
        )

    def event_reminder(
        self, event_id: int, occurrence_start: str | None = None
    ) -> EventOccurrence | sqlite3.Row | None:
        if occurrence_start is not None:
            return self._get_occurrence(event_id, occurrence_start)
        return self.connection.execute(
            "SELECT id, title, starts_at, reminder_at FROM events WHERE id = ?",
            (event_id,),
        ).fetchone()

    def reschedule_reminder(
        self,
        event_id: int,
        expected_at: str,
        reminder_at: str | None,
        occurrence_start: str | None = None,
    ) -> None:
        if occurrence_start is not None:
            current = self._get_occurrence(event_id, occurrence_start)
            if current is None:
                return
            if current["recurrence"] == "none":
                with self.connection:
                    self.connection.execute(
                        "UPDATE events SET reminder_at = ? "
                        "WHERE id = ? AND reminder_at = ?",
                        (reminder_at, event_id, expected_at),
                    )
                return
            with self.connection:
                self.connection.execute(
                    "INSERT INTO event_occurrences "
                    "(event_id, occurrence_start, reminder_at, dismissed) "
                    "VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(event_id, occurrence_start) DO UPDATE SET "
                    "reminder_at = excluded.reminder_at, "
                    "dismissed = excluded.dismissed",
                    (
                        event_id,
                        occurrence_start,
                        reminder_at,
                        int(reminder_at is None),
                    ),
                )
            return
        with self.connection:
            self.connection.execute(
                "UPDATE events SET reminder_at = ? WHERE id = ? AND reminder_at = ?",
                (reminder_at, event_id, expected_at),
            )

    def delete_event(self, event_id: int) -> None:
        with self.connection:
            self.connection.execute(
                "DELETE FROM event_occurrences WHERE event_id = ?", (event_id,)
            )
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
