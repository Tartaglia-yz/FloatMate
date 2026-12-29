import sqlite3
import unittest

from floatmate.database import Database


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
        for index in range(11):
            conversation = self.database.create_conversation()
            self.database.add_conversation_exchange(conversation, str(index), "回复")
        rows = self.database.conversations()
        self.assertEqual(len(rows), 11)
        self.assertTrue(any(row["id"] == first for row in rows))
        self.assertEqual(len(self.database.conversation_messages(first)), 4)
        self.assertNotIn("0", [row["title"] for row in rows])
        self.database.delete_conversation(first)
        self.assertEqual(self.database.conversation_messages(first), [])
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


if __name__ == "__main__":
    unittest.main()