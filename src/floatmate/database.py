from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from pathlib import Path

from PySide6.QtCore import QStandardPaths


class Database:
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
                """
            )
            has_todos = self.connection.execute("SELECT COUNT(*) FROM todos").fetchone()[0]
            has_events = self.connection.execute("SELECT COUNT(*) FROM events").fetchone()[0]
            if not has_todos:
                self.connection.executemany(
                    "INSERT INTO todos (title, done) VALUES (?, ?)",
                    [
                        ("整理本周工作计划", 0),
                        ("给项目做一次代码备份", 0),
                        ("阅读 20 分钟", 1),
                    ],
                )
            if not has_events:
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
            has_messages = self.connection.execute(
                "SELECT COUNT(*) FROM messages"
            ).fetchone()[0]
            if not has_messages:
                self.connection.execute(
                    "INSERT INTO messages (role, content) VALUES (?, ?)",
                    ("assistant", "你好，我是 FloatMate 演示助手。今天想先处理什么？"),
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
                "INSERT INTO events (title, starts_at) VALUES (?, ?)",
                (title, starts_at),
            )

    def update_event(self, event_id: int, title: str, starts_at: str) -> None:
        with self.connection:
            self.connection.execute(
                "UPDATE events SET title = ?, starts_at = ? WHERE id = ?",
                (title, starts_at, event_id),
            )

    def delete_event(self, event_id: int) -> None:
        with self.connection:
            self.connection.execute("DELETE FROM events WHERE id = ?", (event_id,))

    def messages(self) -> list[sqlite3.Row]:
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

    def close(self) -> None:
        self.connection.close()
