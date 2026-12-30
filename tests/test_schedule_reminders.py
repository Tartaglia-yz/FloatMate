import os
import sqlite3
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget

from floatmate.database import Database
from floatmate.ui.pages.schedule import SchedulePageMixin


class MemoryDatabase(Database):
    def __init__(self):
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        self._initialize()
        self.connection.execute("DELETE FROM events")
        self.connection.commit()


class ReminderHost(QWidget, SchedulePageMixin):
    def __init__(self, database):
        super().__init__()
        self.database = database
        self._reminder_dialog = None


class ScheduleReminderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.database = MemoryDatabase()
        self.host = ReminderHost(self.database)
        self.now = datetime(2030, 1, 1, 10, 0)
        self.clock = patch("floatmate.ui.pages.schedule.datetime", wraps=datetime)
        self.mock_datetime = self.clock.start()
        self.mock_datetime.now.return_value = self.now

    def tearDown(self):
        if self.host._reminder_dialog is not None:
            self.host._reminder_dialog.finished.disconnect()
            self.host._reminder_dialog.close()
        self.host.close()
        self.database.close()
        self.clock.stop()
        self.app.processEvents()

    def insert_event(self, title, starts_at, reminder_at=None):
        cursor = self.database.connection.execute(
            "INSERT INTO events (title, starts_at, reminder_at) VALUES (?, ?, ?)",
            (title, starts_at, reminder_at or starts_at),
        )
        self.database.connection.commit()
        return cursor.lastrowid

    def test_snooze_queues_other_events_and_fires_again(self):
        first = self.insert_event("<b>第一个</b>", "2030-01-01 10:00")
        second = self.insert_event("第二个", "2030-01-01 10:00")
        self.host._check_schedule_reminders()
        dialog = self.host._reminder_dialog
        self.assertTrue(dialog.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
        self.assertFalse(dialog.isModal())
        label = next(label for label in dialog.findChildren(QLabel) if label.text() == "<b>第一个</b>")
        self.assertEqual(label.textFormat(), Qt.TextFormat.PlainText)
        next(button for button in dialog.findChildren(QPushButton) if button.text() == "5 分钟后提醒").click()
        self.assertEqual(self.database.event_reminder(first)["reminder_at"], "2030-01-01 10:05:00")
        self.assertEqual(self.host._reminder_event["id"], second)
        self.host._reminder_dialog.accept()
        self.assertIsNone(self.database.event_reminder(second)["reminder_at"])
        self.mock_datetime.now.return_value = self.now + timedelta(minutes=5)
        self.host._check_schedule_reminders()
        self.assertEqual(self.host._reminder_event["id"], first)
        self.host._reminder_dialog.reject()
        self.assertIsNone(self.database.event_reminder(first)["reminder_at"])

    def test_edits_and_deletes_invalidate_open_dialog(self):
        event_id = self.insert_event("旧标题", "2030-01-01 10:00")
        self.host._check_schedule_reminders()
        self.database.update_event(event_id, "新标题", "2030-01-01 10:00")
        self.host._check_schedule_reminders()
        self.assertEqual(self.host._reminder_event["title"], "新标题")
        self.database.delete_event(event_id)
        self.host._check_schedule_reminders()
        self.assertIsNone(self.host._reminder_dialog)

    def test_missed_reminders_are_discarded_but_future_snoozes_survive(self):
        missed = self.insert_event("错过", "2029-12-31 10:00")
        snoozed = self.insert_event("稍后", "2029-12-31 10:00", "2030-01-01 10:05:00")
        self.database.discard_missed_reminders(self.now)
        self.assertIsNone(self.database.event_reminder(missed)["reminder_at"])
        self.assertEqual(self.database.event_reminder(snoozed)["reminder_at"], "2030-01-01 10:05:00")
        self.assertIsNone(self.database.due_reminder(self.now))
        self.assertEqual(self.database.due_reminder(self.now + timedelta(minutes=5))["id"], snoozed)

    def test_changing_time_rearms_but_title_edit_preserves_snooze(self):
        event_id = self.insert_event("标题", "2030-01-01 10:00", "2099-01-01 10:05:00")
        self.database.update_event(event_id, "新标题", "2030-01-01 10:00")
        self.assertEqual(self.database.event_reminder(event_id)["reminder_at"], "2099-01-01 10:05:00")
        self.database.update_event(event_id, "新标题", "2099-01-01 11:00")
        self.assertEqual(self.database.event_reminder(event_id)["reminder_at"], "2099-01-01 11:00")
        self.database.update_event(event_id, "新标题", "2000-01-01 11:00")
        self.assertIsNone(self.database.event_reminder(event_id)["reminder_at"])

    def test_existing_database_migrates_events_without_rearming_on_restart(self):
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        connection.execute(
            "CREATE TABLE events (id INTEGER PRIMARY KEY, title TEXT NOT NULL, "
            "starts_at TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO events VALUES (1, '旧日程', '2099-01-01 10:00')"
        )
        database = Database.__new__(Database)
        database.connection = connection
        database._initialize()
        self.assertEqual(database.event_reminder(1)["reminder_at"], "2099-01-01 10:00")
        database.reschedule_reminder(1, "2099-01-01 10:00", None)
        database._initialize()
        self.assertIsNone(database.event_reminder(1)["reminder_at"])
        database.close()


if __name__ == "__main__":
    unittest.main()
