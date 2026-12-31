import json
import sqlite3
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock

from floatmate.ai_actions import apply_action, prepare_action
from floatmate.ai_tools import create_skill_tools
from floatmate.database import Database


class AIActionTests(unittest.TestCase):
    def setUp(self):
        self.database = Database.__new__(Database)
        self.database.connection = sqlite3.connect(":memory:")
        self.database.connection.row_factory = sqlite3.Row
        self.database._initialize()
        self.database.connection.execute("DELETE FROM todos")
        self.database.connection.execute("DELETE FROM events")
        self.database.connection.commit()
        self.addCleanup(self.database.connection.close)

    def apply(self, action, args):
        prepared = prepare_action(self.database, action, args)
        apply_action(self.database, prepared)
        return prepared

    def test_todo_create_edit_complete_delete(self):
        self.apply("create_todo", {"title": "买牛奶"})
        todo = self.database.todos()[0]
        self.assertEqual(todo["title"], "买牛奶")
        self.apply("update_todo", {"id": todo["id"], "title": "买面包", "done": True})
        updated = self.database.todos()[0]
        self.assertEqual((updated["title"], updated["done"]), ("买面包", 1))
        self.apply("delete_todo", {"id": todo["id"]})
        self.assertEqual(self.database.todos(), [])

    def test_event_create_edit_and_delete_with_reminders(self):
        self.apply("create_event", {"title": "会议", "starts_at": "2099-01-01 10:00"})
        event = self.database.events()[0]
        reminder = self.database.event_reminder(event["id"])
        self.assertEqual(reminder["reminder_at"], "2099-01-01 09:45:00")
        self.apply("update_event", {"id": event["id"], "title": "新会议", "starts_at": None})
        self.assertEqual(self.database.event_reminder(event["id"])["reminder_at"], reminder["reminder_at"])
        self.apply("update_event", {"id": event["id"], "title": None, "starts_at": "2099-01-02 12:00"})
        self.assertEqual(self.database.event_reminder(event["id"])["reminder_at"], "2099-01-02 11:45:00")
        self.apply("delete_event", {"id": event["id"]})
        self.assertEqual(self.database.events(), [])

    def test_invalid_inputs_and_missing_records(self):
        cases = [
            ("create_todo", {"title": " "}),
            ("create_todo", {"title": "a" * 101}),
            ("create_event", {"title": "a" * 51, "starts_at": "2099-01-01 10:00"}),
            ("create_event", {"title": "event", "starts_at": "2099-01-01T10:00Z"}),
            ("delete_todo", {"id": True}),
            ("delete_todo", {"id": 123}),
        ]
        for action, args in cases:
            with self.subTest(action=action, args=args), self.assertRaises(ValueError):
                prepare_action(self.database, action, args)
        self.assertEqual(self.database.todos(), [])
        self.assertEqual(self.database.events(), [])

    def test_stale_record_is_not_modified(self):
        self.database.add_todo("旧标题")
        todo_id = self.database.todos()[0]["id"]
        prepared = prepare_action(self.database, "delete_todo", {"id": todo_id})
        self.database.update_todo(todo_id, "用户的新标题")
        with self.assertRaisesRegex(ValueError, "已改变"):
            apply_action(self.database, prepared)
        self.assertEqual(self.database.todos()[0]["title"], "用户的新标题")

    def test_skill_must_load_before_write(self):
        execute = Mock(return_value='{"status":"applied","summary":"ok"}')
        tools = {item.name: item for item in create_skill_tools(Path("unused"), threading.Event(), execute)}
        result = json.loads(tools["create_todo"].invoke({"title": "待办"}))
        self.assertEqual(result["status"], "error")
        execute.assert_not_called()
        instructions = tools["load_skill"].invoke({"name": "organizer"})
        self.assertIn("日程与待办管理", instructions)
        result = json.loads(tools["create_todo"].invoke({"title": "待办"}))
        self.assertEqual(result["status"], "applied")
        execute.assert_called_once_with("create_todo", {"title": "待办"})

    def test_skill_must_load_before_read(self):
        tools = {
            item.name: item for item in
            create_skill_tools(Path("missing"), threading.Event(), Mock())
        }
        result = json.loads(tools["list_todos"].invoke({}))
        self.assertEqual(result["status"], "error")
        self.assertIn("organizer", result["message"])

    def test_edit_preserves_unchanged_legacy_title(self):
        self.database.add_todo("a" * 101)
        todo_id = self.database.todos()[0]["id"]
        self.apply("update_todo", {"id": todo_id, "title": None, "done": True})
        todo = self.database.todos()[0]
        self.assertEqual((len(todo["title"]), todo["done"]), (101, 1))
