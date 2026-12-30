import os
import sqlite3
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QPushButton, QVBoxLayout, QWidget

from floatmate.database import Database
from floatmate.ui.pages.schedule import SchedulePageMixin
from floatmate.ui.styles import APP_STYLE, DARK_OVERRIDES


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
        first = self.insert_event("<b>第一个</b>", "2030-01-01 10:15", "2030-01-01 10:00")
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
        snoozed = self.insert_event("稍后", "2030-01-01 10:10", "2030-01-01 10:05:00")
        self.database.discard_missed_reminders(self.now)
        self.assertIsNone(self.database.event_reminder(missed)["reminder_at"])
        self.assertEqual(self.database.event_reminder(snoozed)["reminder_at"], "2030-01-01 10:05:00")
        self.assertIsNone(self.database.due_reminder(self.now))
        self.assertEqual(self.database.due_reminder(self.now + timedelta(minutes=5))["id"], snoozed)

    def test_purges_events_that_started_more_than_one_day_ago(self):
        old_id = self.insert_event("很久以前", "2029-12-31 09:59")
        boundary_id = self.insert_event("恰好一天前", "2029-12-31 10:00")
        recent_id = self.insert_event("一天内", "2029-12-31 10:01")

        deleted = self.database.purge_expired_events(self.now)

        self.assertEqual(deleted, 1)
        self.assertIsNone(self.database.event_reminder(old_id))
        self.assertIsNotNone(self.database.event_reminder(boundary_id))
        self.assertIsNotNone(self.database.event_reminder(recent_id))

    def test_snooze_cannot_be_scheduled_after_start(self):
        for starts_at, expected in (
            ("2030-01-01 10:06", "2030-01-01 10:05:00"),
            ("2030-01-01 10:05", "2030-01-01 10:05:00"),
            ("2030-01-01 10:04", None),
        ):
            with self.subTest(starts_at=starts_at):
                event_id = self.insert_event("稍后", starts_at, "2030-01-01 10:00")
                self.host._check_schedule_reminders()
                dialog = self.host._reminder_dialog
                self.assertTrue(any("超过开始时间" in label.text() for label in dialog.findChildren(QLabel)))
                next(button for button in dialog.findChildren(QPushButton) if button.text() == "5 分钟后提醒").click()
                self.assertEqual(self.database.event_reminder(event_id)["reminder_at"], expected)
                self.database.delete_event(event_id)

    def test_snooze_checks_time_when_clicked(self):
        event_id = self.insert_event("稍后", "2030-01-01 10:05", "2030-01-01 10:00")
        self.host._check_schedule_reminders()
        self.mock_datetime.now.return_value = self.now + timedelta(microseconds=1)
        next(button for button in self.host._reminder_dialog.findChildren(QPushButton)
             if button.text() == "5 分钟后提醒").click()
        self.assertIsNone(self.database.event_reminder(event_id)["reminder_at"])

    def test_old_snoozes_after_start_are_discarded(self):
        event_id = self.insert_event("旧的稍后提醒", "2030-01-01 10:00", "2030-01-01 10:05:00")
        self.assertIsNone(self.database.due_reminder(self.now + timedelta(minutes=5)))
        self.database.discard_missed_reminders(self.now - timedelta(minutes=1))
        self.assertIsNone(self.database.event_reminder(event_id)["reminder_at"])
        self.assertIsNone(self.database.due_reminder(self.now + timedelta(minutes=5)))

    def test_changing_time_rearms_but_title_edit_preserves_snooze(self):
        event_id = self.insert_event("标题", "2030-01-01 10:00", "2099-01-01 10:05:00")
        self.database.update_event(event_id, "新标题", "2030-01-01 10:00")
        self.assertEqual(self.database.event_reminder(event_id)["reminder_at"], "2099-01-01 10:05:00")
        self.database.update_event(event_id, "新标题", "2099-01-01 11:00")
        self.assertEqual(self.database.event_reminder(event_id)["reminder_at"], "2099-01-01 10:45:00")
        self.database.update_event(event_id, "新标题", "2000-01-01 11:00")
        self.assertIsNone(self.database.event_reminder(event_id)["reminder_at"])

    def test_new_and_rescheduled_events_remind_early_or_immediately(self):
        with patch("floatmate.database.datetime", wraps=datetime) as clock:
            clock.now.return_value = self.now
            self.database.add_event("提前", "2030-01-01 10:30")
            event = self.database.events()[0]
            self.assertEqual(self.database.event_reminder(event["id"])["reminder_at"], "2030-01-01 10:15:00")
            self.assertIsNone(self.database.due_reminder(self.now + timedelta(minutes=14, seconds=59)))
            self.assertEqual(self.database.due_reminder(self.now + timedelta(minutes=15))["id"], event["id"])
            self.database.update_event(event["id"], "临近", "2030-01-01 10:10")
            self.assertEqual(self.database.due_reminder(self.now)["id"], event["id"])
            self.database.update_event(event["id"], "过去", "2030-01-01 09:59")
            self.assertIsNone(self.database.event_reminder(event["id"])["reminder_at"])

    def test_reminder_colors_remain_readable_when_theme_changes(self):
        self.insert_event("提醒标题", "2030-01-01 10:00")
        self.host.setStyleSheet(APP_STYLE)
        self.host._check_schedule_reminders()
        dialog = self.host._reminder_dialog
        title = next(label for label in dialog.findChildren(QLabel) if label.text() == "提醒标题")
        edit_dialog = QDialog(self.host)
        edit_layout = QVBoxLayout(edit_dialog)
        edit_label = QLabel("开始时间")
        edit_layout.addWidget(edit_label)
        edit_dialog.show()
        for stylesheet in (APP_STYLE, APP_STYLE + DARK_OVERRIDES):
            self.host.setStyleSheet(stylesheet)
            self.app.processEvents()
            def luminance(color):
                channels = [color.redF(), color.greenF(), color.blueF()]
                linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
                return sum(a * b for a, b in zip(linear, (0.2126, 0.7152, 0.0722)))
            for window, label in ((dialog, title), (edit_dialog, edit_label)):
                foreground = label.palette().color(label.foregroundRole())
                background = window.palette().color(window.backgroundRole())
                light, dark = sorted((luminance(foreground), luminance(background)), reverse=True)
                self.assertGreaterEqual((light + 0.05) / (dark + 0.05), 4.5)
        edit_dialog.close()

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
        self.assertEqual(database.event_reminder(1)["reminder_at"], "2099-01-01 09:45:00")
        database.reschedule_reminder(1, "2099-01-01 09:45:00", None)
        database._initialize()
        self.assertIsNone(database.event_reminder(1)["reminder_at"])
        database.close()

    def test_existing_pending_reminders_migrate_without_changing_other_states(self):
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        connection.execute(
            "CREATE TABLE events (id INTEGER PRIMARY KEY, title TEXT NOT NULL, "
            "starts_at TEXT NOT NULL, reminder_at TEXT)"
        )
        connection.executemany(
            "INSERT INTO events VALUES (?, ?, ?, ?)",
            [
                (1, "未来", "2030-01-01 11:00", "2030-01-01 11:00"),
                (2, "临近", "2030-01-01 10:10", "2030-01-01 10:10"),
                (3, "稍后", "2030-01-01 10:10", "2030-01-01 10:05:00"),
                (4, "已关闭", "2030-01-01 11:00", None),
                (5, "错过", "2030-01-01 09:00", "2030-01-01 09:00"),
            ],
        )
        database = Database.__new__(Database)
        database.connection = connection
        with patch("floatmate.database.datetime", wraps=datetime) as clock:
            clock.now.return_value = self.now
            database._initialize()
            database.discard_missed_reminders(self.now)
            self.assertEqual(database.event_reminder(1)["reminder_at"], "2030-01-01 10:45:00")
            self.assertEqual(database.event_reminder(2)["reminder_at"], "2030-01-01 10:10")
            self.assertEqual(database.event_reminder(3)["reminder_at"], "2030-01-01 10:05:00")
            self.assertIsNone(database.event_reminder(4)["reminder_at"])
            self.assertIsNone(database.event_reminder(5)["reminder_at"])
            database._initialize()
            self.assertEqual(database.event_reminder(1)["reminder_at"], "2030-01-01 10:45:00")
        database.close()


if __name__ == "__main__":
    unittest.main()
