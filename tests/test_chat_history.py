import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from floatmate.database import ConversationLimitError, Database


class DatabaseInitializationTests(unittest.TestCase):
    def test_sample_data_is_only_created_for_a_new_database(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch(
                "floatmate.database.QStandardPaths.writableLocation", return_value=directory
            ):
                database = Database()
                self.assertEqual(len(database.todos()), 3)
                self.assertEqual(len(database.events()), 2)
                with database.connection:
                    database.connection.execute("DELETE FROM todos")
                    database.connection.execute("DELETE FROM events")
                database.close()

                database = Database()
                try:
                    self.assertEqual(database.todos(), [])
                    self.assertEqual(database.events(), [])
                finally:
                    database.close()

    def test_existing_database_without_sample_marker_is_not_reseeded(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "floatmate.sqlite3"
            with sqlite3.connect(path) as connection:
                connection.executescript(
                    """
                    CREATE TABLE todos (
                        id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
                        done INTEGER NOT NULL DEFAULT 0,
                        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                    );
                    CREATE TABLE events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
                        starts_at TEXT NOT NULL,
                        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                    );
                    INSERT INTO events (title, starts_at) VALUES ('已有日程', '2030-01-01 10:00');
                    """
                )
            with patch(
                "floatmate.database.QStandardPaths.writableLocation", return_value=directory
            ):
                database = Database()
                try:
                    self.assertEqual(database.todos(), [])
                    self.assertEqual([row["title"] for row in database.events()], ["已有日程"])
                finally:
                    database.close()


class ChatHistoryTests(unittest.TestCase):
    def setUp(self):
        self.database = Database.__new__(Database)
        self.database.connection = sqlite3.connect(":memory:")
        self.database.connection.row_factory = sqlite3.Row
        self.database._initialize()

    def tearDown(self):
        self.database.close()

    def test_multi_turn_conversation_and_retention(self):
        first = self.database.create_conversation()
        self.database.add_conversation_exchange(first, "第一问", "第一答")
        self.database.add_conversation_exchange(first, "第二问", "第二答")
        self.database.set_conversation_starred(first, True)
        for index in range(10):
            conversation = self.database.create_conversation()
            self.database.add_conversation_exchange(conversation, str(index), "回复")
        rows = self.database.conversations()
        self.assertEqual(len(rows), 11)
        self.assertTrue(any(row["id"] == first for row in rows))
        self.assertEqual(len(self.database.conversation_messages(first)), 4)
        self.assertIn("0", [row["title"] for row in rows])
        with self.assertRaises(ConversationLimitError):
            self.database.create_conversation()
        with self.assertRaises(ConversationLimitError):
            self.database.create_conversation_with_exchange("超出", "回复")
        self.assertEqual(len(self.database.conversations()), 11)
        self.database.set_conversation_starred(first, False)
        self.assertEqual(self.database.unstarred_conversation_count(), 11)
        self.assertEqual(len(self.database.conversations()), 11)
        self.database.add_conversation_exchange(first, "继续", "回复")
        with self.assertRaises(ConversationLimitError):
            self.database.create_conversation()
        self.database.delete_conversation(first)
        self.assertEqual(self.database.conversation_messages(first), [])
        self.database.set_conversation_starred(rows[0]["id"], True)
        created = self.database.create_conversation_with_exchange("新对话", "回复")
        self.assertEqual(len(self.database.conversation_messages(created)), 2)
        self.database._initialize()
        self.assertFalse(any(row["id"] == first for row in self.database.conversations()))

    def test_migrates_all_previous_records_into_one_conversation(self):
        connection = self.database.connection
        connection.execute("DELETE FROM app_settings WHERE key = 'chat/conversations_migrated'")
        connection.executemany(
            "INSERT INTO chat_records (user_content, assistant_content, is_starred) VALUES (?, ?, ?)",
            [("问题一", "回答一", 0), ("问题二", "回答二", 1)],
        )
        connection.commit()
        self.database._initialize()
        rows = self.database.conversations()
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["is_starred"])
        self.assertEqual(
            [row["content"] for row in self.database.conversation_messages(rows[0]["id"])],
            ["问题一", "回答一", "问题二", "回答二"],
        )
        self.assertTrue(self.database.conversation_messages(rows[0]["id"])[1]["local_time"])

    def test_existing_messages_keep_unknown_time_after_schema_upgrade(self):
        database = Database.__new__(Database)
        database.connection = sqlite3.connect(":memory:")
        database.connection.row_factory = sqlite3.Row
        try:
            database.connection.executescript(
                """
                CREATE TABLE conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, is_starred INTEGER NOT NULL DEFAULT 0,
                    last_activity INTEGER NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE conversation_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id INTEGER NOT NULL,
                    role TEXT NOT NULL, content TEXT NOT NULL
                );
                INSERT INTO conversations (id, last_activity) VALUES (1, 1);
                INSERT INTO conversation_messages (conversation_id, role, content)
                VALUES (1, 'assistant', '旧回答');
                """
            )
            database._initialize()
            self.assertIsNone(database.conversation_messages(1)[0]["local_time"])
            database.add_conversation_exchange(1, "新问题", "新回答")
            rows = database.conversation_messages(1)
            self.assertIsNotNone(rows[-1]["created_at"])
            self.assertIsNotNone(rows[-1]["local_time"])
            database._initialize()
            self.assertEqual(len(database.conversation_messages(1)), 3)
        finally:
            database.close()

    def test_sent_time_is_preserved_separately_from_reply_time(self):
        conversation = self.database.create_conversation()
        sent_at = "2024-01-02T03:04:05+00:00"
        self.database.add_conversation_exchange(
            conversation, "问题", "回答", user_created_at=sent_at,
        )
        rows = self.database.conversation_messages(conversation)
        self.assertEqual(rows[0]["created_at"], sent_at)
        self.assertNotEqual(rows[1]["created_at"], sent_at)
        expected = self.database.connection.execute(
            "SELECT strftime('%Y-%m-%d %H:%M', ?, 'localtime')", (sent_at,)
        ).fetchone()[0]
        self.assertEqual(rows[0]["local_time"], expected)


if __name__ == "__main__":
    unittest.main()