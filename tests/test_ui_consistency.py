import os
import sqlite3
import json
import threading
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QDateTime, QObject, QPoint, QPointF, QTimer, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QFontMetrics, QKeySequence, QPalette, QTextDocument, QTextTable, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractSlider, QApplication, QCheckBox, QDateTimeEdit, QDialog, QDialogButtonBox, QInputDialog, QLabel, QLineEdit,
    QMessageBox, QPushButton,
)

from floatmate.database import Database
from floatmate.ai import WriteRequest
from floatmate.ui.pages.chat import MarkdownBubbleScroll, MarkdownChatBubble
from floatmate.ui.widgets import ElidedLabel
from floatmate.ui.window import FloatMateWindow


def contrast_ratio(foreground, background):
    def luminance(color):
        rgb = (color.redF(), color.greenF(), color.blueF())
        linear = [
            channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
            for channel in rgb
        ]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    lighter, darker = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def rendered_document_bottom(document):
    layout = document.documentLayout()
    return max([
        document.size().height(),
        *(layout.frameBoundingRect(frame).bottom() for frame in document.rootFrame().childFrames()),
    ])


class FakeDatabase(Database):
    def __init__(self) -> None:
        self.path = Path("test-floatmate.sqlite3")
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        self._initialize()
        self.event_rows = [
            {"id": index, "title": f"日程 {index}", "starts_at": "2030-01-01 10:00"}
            for index in range(30)
        ]

    def todos(self):
        return [
            {"id": 1, "title": "未完成待办", "done": 0},
            {"id": 2, "title": "已完成待办", "done": 1},
        ]

    def events(self):
        return self.event_rows


class FakeAIClient(QObject):
    succeeded = Signal(str)
    failed = Signal(str)
    write_requested = Signal(object)

    def __init__(self, parent, database_path):
        super().__init__(parent)
        self.database_path = database_path
        self.requests = []
        self.auto_reply = True

    def send(self, messages):
        self.requests.append(messages)
        if self.auto_reply:
            self.succeeded.emit("测试回复")

    def cancel(self):
        pass


class UIConsistencyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")

    def setUp(self):
        self.database_patch = patch("floatmate.ui.window.Database", FakeDatabase)
        self.settings_patch = patch("floatmate.ui.window.QSettings")
        self.ai_patch = patch("floatmate.ui.pages.chat.AIClient", FakeAIClient)
        self.database_patch.start()
        self.ai_patch.start()
        settings = self.settings_patch.start()
        settings.return_value.value.return_value = False
        self.window = FloatMateWindow()
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        self.window.close()
        self.settings_patch.stop()
        self.database_patch.stop()
        self.ai_patch.stop()
        self.app.processEvents()

    def test_focus_next_round_restarts_and_pause_resume_preserves_time(self):
        window = self.window
        window.focus_button.click()
        self.assertTrue(window._focus_timer.isActive())
        window._remaining_seconds = 1
        window._tick_focus()
        self.assertFalse(window._focus_timer.isActive())
        self.assertEqual(window.focus_display.text(), "00:00")
        self.assertEqual(window.focus_button.text(), "开始下一轮")

        window.focus_button.click()
        self.assertEqual(window._remaining_seconds, 25 * 60)
        self.assertEqual(window.focus_display.text(), "25:00")
        self.assertEqual(window.focus_button.text(), "暂停")
        self.assertTrue(window._focus_timer.isActive())
        window._tick_focus()
        self.assertEqual(window.focus_display.text(), "24:59")
        self.assertTrue(window._focus_timer.isActive())

        window.focus_button.click()
        self.assertFalse(window._focus_timer.isActive())
        self.assertEqual(window.focus_button.text(), "继续专注")
        window.focus_button.click()
        self.assertTrue(window._focus_timer.isActive())
        self.assertEqual(window._remaining_seconds, 25 * 60 - 1)
        self.assertEqual(window.focus_display.text(), "24:59")
        window._reset_focus()
        self.assertFalse(window._focus_timer.isActive())
        self.assertEqual(window._remaining_seconds, 25 * 60)
        self.assertEqual(window.focus_display.text(), "25:00")
        self.assertEqual(window.focus_button.text(), "开始专注")

    def test_reminder_stays_visible_when_navigating_and_collapsing(self):
        starts_at = datetime.now().strftime("%Y-%m-%d %H:%M")
        self.window.database.connection.execute(
            "INSERT INTO events (title, starts_at, reminder_at) VALUES (?, ?, ?)",
            ("提醒测试", starts_at, starts_at),
        )
        self.window.database.connection.commit()
        self.window._check_schedule_reminders()
        dialog = self.window._reminder_dialog
        self.assertIsNotNone(dialog)
        for page in range(4):
            self.window._show_page(page)
            self.app.processEvents()
            self.assertTrue(dialog.isVisible())
        self.window._collapse()
        self.app.processEvents()
        self.assertTrue(dialog.isVisible())
        self.window._expand()
        self.app.processEvents()
        self.assertTrue(dialog.isVisible())
        dialog.accept()

    def test_creating_a_near_event_immediately_opens_reminder(self):
        window = self.window
        database = window.database
        with database.connection:
            database.connection.execute("DELETE FROM events")
        with patch.object(database, "events", side_effect=lambda: Database.events(database)):
            window.event_datetime.setDateTime(QDateTime.currentDateTime().addSecs(300))
            window.event_input.setText("即将开始")
            window._add_event()
            self.assertIsNotNone(window._reminder_dialog)
            self.assertEqual(window._reminder_event["title"], "即将开始")
            window._reminder_dialog.accept()
            self.assertIsNone(database.event_reminder(window._reminder_event["id"])["reminder_at"])

    def test_editing_event_to_near_future_shows_reminder_after_dialog_closes(self):
        window = self.window
        database = window.database
        with database.connection:
            database.connection.execute("DELETE FROM events")
        database.add_event("待修改", QDateTime.currentDateTime().addSecs(3600).toString("yyyy-MM-dd HH:mm"))
        with patch.object(database, "events", side_effect=lambda: Database.events(database)):
            event = database.events()[0]
            def edit_and_accept():
                dialog = QApplication.activeModalWidget()
                dialog.findChild(QDateTimeEdit).setDateTime(QDateTime.currentDateTime().addSecs(300))
                dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Ok).click()
            QTimer.singleShot(0, edit_and_accept)
            window._edit_event(event["id"], event["title"], event["starts_at"])
            self.assertIsNotNone(window._reminder_dialog)
            self.assertTrue(window._reminder_dialog.isVisible())
            self.assertEqual(window._reminder_event["id"], event["id"])
            window._reminder_dialog.accept()

    def test_list_text_and_theme_switch_use_consistent_colors(self):
        self.window._show_page(1)
        for dark, expected in ((False, "#20313a"), (True, "#e1e9ed")):
            self.window._dark_mode = dark
            self.window._apply_theme()
            self.app.processEvents()
            checkbox = self.window.todo_list_layout.itemAt(0).widget().findChild(QCheckBox)
            event_row = self.window.event_list_layout.itemAt(0).widget()
            title = next(label for label in event_row.findChildren(QLabel) if label.text() == "日程 0")
            self.assertEqual(checkbox.palette().color(QPalette.ColorRole.WindowText).name(), expected)
            self.assertEqual(title.palette().color(QPalette.ColorRole.WindowText).name(), expected)
            self.assertEqual(
                self.window.quick_chat_title.palette()
                .color(QPalette.ColorRole.WindowText)
                .name(),
                expected,
            )
            self.assertEqual(self.window.todo_completion_ring.dark_mode, dark)
            self.assertFalse(self.window.todo_progress_bar.styleSheet())
            completed = self.window.todo_list_layout.itemAt(1).widget().findChild(QCheckBox)
            task_background = QColor("#222b30" if dark else "#f7f9fa")
            self.assertGreaterEqual(
                contrast_ratio(completed.palette().color(QPalette.ColorRole.WindowText), task_background),
                4.5,
            )
            card_background = QColor("#1e262b" if dark else "#ffffff")
            subtle = self.window.todo_completion_count
            self.assertGreaterEqual(
                contrast_ratio(subtle.palette().color(QPalette.ColorRole.WindowText), card_background),
                4.5,
            )
            primary = self.window.focus_button
            self.assertGreaterEqual(
                contrast_ratio(
                    primary.palette().color(QPalette.ColorRole.ButtonText),
                    primary.palette().color(QPalette.ColorRole.Button),
                ),
                4.5,
            )

    def test_event_list_scrolls_and_titles_remain_plain_text(self):
        title = "<b>" + "很长的日程" * 25 + "</b>"
        self.window.database.event_rows[0]["title"] = title
        self.window._show_page(2)
        QTest.qWait(100)
        self.assertGreater(self.window.event_list_scroll.verticalScrollBar().maximum(), 0)
        row = self.window.event_list_layout.itemAt(0).widget()
        label = next(label for label in row.findChildren(QLabel) if label.text() == title)
        self.assertTrue(label.wordWrap())
        self.assertEqual(label.textFormat(), Qt.TextFormat.PlainText)
        self.assertEqual(self.window.next_event_title.textFormat(), Qt.TextFormat.PlainText)
        names = [button.accessibleName() for button in row.findChildren(QPushButton)]
        self.assertIn(f"编辑日程：{title}", names)
        self.assertIn(f"删除日程：{title}", names)

    def test_home_schedule_titles_elide_and_keep_full_text_on_resize(self):
        window = self.window
        title = "<长日程>" * 80
        window.database.event_rows = [
            {"id": 1, "title": title, "starts_at": "2099-01-01 10:00"},
            {"id": 2, "title": "简短日程", "starts_at": "2099-01-02 10:00"},
        ]
        window._refresh_events()
        window._show_page(0)
        QTest.qWait(100)
        summary = window.next_event_title
        preview = window.agenda_preview_list.itemAt(0).widget().findChildren(QLabel)[1]
        short = window.agenda_preview_list.itemAt(1).widget().findChildren(QLabel)[1]
        for dark, width in ((False, 820), (True, 1100)):
            window._dark_mode = dark
            window._apply_theme()
            window.resize(width, 650)
            QTest.qWait(100)
            for label in (summary, preview):
                self.assertEqual(label.toolTip(), title)
                self.assertEqual(label.accessibleName(), title)
                self.assertEqual(label.textFormat(), Qt.TextFormat.PlainText)
                self.assertFalse(label.wordWrap())
                self.assertTrue(label.text().endswith("…"))
                self.assertLessEqual(
                    label.fontMetrics().horizontalAdvance(label.text()),
                    label.contentsRect().width(),
                )
            self.assertEqual(short.text(), "简短日程")
        window._show_page(2)
        full = window.event_list_layout.itemAt(0).widget().findChildren(QLabel)[1]
        self.assertEqual(full.text(), title)
        self.assertTrue(full.wordWrap())

    def test_elided_label_updates_on_resize_and_text_change(self):
        label = ElidedLabel("一段较长的日程标题")
        label.resize(40, 30)
        label.show()
        QTest.qWait(20)
        self.assertTrue(label.text().endswith("…"))
        label.resize(500, 30)
        QTest.qWait(20)
        self.assertEqual(label.text(), "一段较长的日程标题")
        label.setText("第一行\n第二行")
        self.assertEqual(label.text(), "第一行 第二行")
        self.assertEqual(label.toolTip(), "第一行\n第二行")
        self.assertEqual(label.accessibleName(), "第一行\n第二行")
        label.close()

    def test_home_schedule_preview_uses_original_corners_in_both_themes(self):
        window = self.window
        window.database.event_rows = window.database.event_rows[:3]
        for dark in (False, True):
            window._dark_mode = dark
            window._apply_theme()
            window._refresh_events()
            self.app.processEvents()
            self.assertEqual(window.agenda_preview_list.count(), 3)
            reference = window.event_list_layout.itemAt(0).widget().grab().toImage()
            for index in range(3):
                row = window.agenda_preview_list.itemAt(index).widget()
                image = row.grab().toImage()
                self.assertEqual(image.pixelColor(8, 3), reference.pixelColor(8, 3))
                self.assertEqual(
                    image.pixelColor(image.width() - 9, 3),
                    reference.pixelColor(reference.width() - 9, 3),
                )

    def test_home_and_capsule_show_upcoming_events_in_time_order(self):
        window = self.window
        window.database.event_rows = [
            {"id": 1, "title": "较晚", "starts_at": "2030-01-02 12:00"},
            {"id": 2, "title": "已过期", "starts_at": "2030-01-01 09:59"},
            {"id": 3, "title": "最近", "starts_at": "2030-01-01 10:00"},
            {"id": 4, "title": "稍后", "starts_at": "2030-01-01 11:00"},
        ]

        class FixedDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2030, 1, 1, 10, 0)

        with patch("floatmate.ui.pages.schedule.datetime", FixedDateTime):
            window._refresh_events()
            window._refresh_capsule_schedule()
            self.assertEqual(window.next_event_title.text(), "最近")
            self.assertEqual(window.next_event_time.text(), "2030-01-01 10:00")
            self.assertIn("最近", window.capsule_schedule._text)
            preview = [
                layout_item.widget().findChildren(QLabel)[1].text()
                for index in range(window.agenda_preview_list.count())
                if (layout_item := window.agenda_preview_list.itemAt(index)).widget()
            ]
            self.assertEqual(preview, ["最近", "稍后", "较晚"])
            all_titles = [
                window.event_list_layout.itemAt(index).widget().findChildren(QLabel)[1].text()
                for index in range(window.event_list_layout.count())
            ]
            self.assertIn("已过期", all_titles)

    def test_capsule_schedule_scroll_wrap_is_seamless(self):
        window = self.window
        window.database.event_rows = [
            {
                "id": 1,
                "title": "这是一个需要循环滚动的很长很长的日程标题",
                "starts_at": "2099-01-01 10:00",
            }
        ]
        window._collapse()
        self.app.processEvents()
        marquee = window.capsule_schedule
        initial_phase = marquee._phase
        QTest.qWait(100)
        self.assertGreater(marquee._phase, initial_phase)
        marquee.stop()
        text_width = QFontMetrics(marquee.font()).horizontalAdvance(marquee._text)
        self.assertGreater(text_width, marquee.width())
        cycle_width = text_width + 48

        for dark in (False, True):
            window._dark_mode = dark
            window._apply_theme()
            marquee._phase = float(cycle_width)
            before_wrap = marquee.grab().toImage()
            marquee._phase = 0.0
            after_wrap = marquee.grab().toImage()
            self.assertEqual(before_wrap, after_wrap)
            marquee.setText("")
            self.assertNotEqual(after_wrap, marquee.grab().toImage())
            window._refresh_capsule_schedule()

    def test_capsule_schedule_animation_starts_stops_and_keeps_short_text_still(self):
        window = self.window
        window._collapse()
        self.app.processEvents()
        marquee = window.capsule_schedule
        marquee.setText("短日程")
        self.assertLessEqual(
            QFontMetrics(marquee.font()).horizontalAdvance(marquee._text),
            marquee.width(),
        )
        self.assertTrue(marquee._timer.isActive())
        before = marquee.grab().toImage()
        QTest.qWait(100)
        self.assertEqual(marquee._phase, 0.0)
        self.assertEqual(before, marquee.grab().toImage())
        window._expand()
        self.assertFalse(marquee._timer.isActive())

    def test_home_upcoming_events_refresh_as_time_passes(self):
        window = self.window
        window.database.event_rows = [
            {"id": 1, "title": "将过期", "starts_at": "2030-01-01 10:00"}
        ]

        class FixedDateTime(datetime):
            current = datetime(2030, 1, 1, 10, 0)

            @classmethod
            def now(cls, tz=None):
                return cls.current

        with patch("floatmate.ui.pages.schedule.datetime", FixedDateTime):
            window._show_page(2)
            window._show_page(0)
            self.assertEqual(window.next_event_title.text(), "将过期")
            FixedDateTime.current = datetime(2030, 1, 1, 10, 0, 1)
            self.assertTrue(window._schedule_refresh_timer.isActive())
            window._schedule_refresh_timer.timeout.emit()
            self.assertEqual(window.next_event_title.text(), "暂无日程")
            self.assertEqual(
                window.agenda_preview_list.itemAt(0).widget().text(),
                "暂无即将开始的日程。",
            )
            self.assertEqual(window.event_list_layout.count(), 1)
            window._collapse()
            self.assertEqual(window.capsule_schedule._text, "暂无即将开始的日程")
            window.database.event_rows.append(
                {"id": 2, "title": "新日程", "starts_at": "2030-01-01 11:00"}
            )
            window._schedule_refresh_timer.timeout.emit()
            self.assertIn("新日程", window.capsule_schedule._text)
            window._expand()
            self.assertEqual(window.next_event_title.text(), "新日程")
            window.close()
            self.assertFalse(window._schedule_refresh_timer.isActive())

    def test_event_changes_immediately_refresh_home_and_list(self):
        window = self.window
        database = window.database
        with database.connection:
            database.connection.execute("DELETE FROM events")
        with patch.object(database, "events", side_effect=lambda: Database.events(database)):
            window._refresh_events()
            window.event_datetime.setDateTime(
                QDateTime.fromString("2099-01-01 10:00", "yyyy-MM-dd HH:mm")
            )
            window.event_input.setText("新日程")
            window._add_event()
            event = database.events()[0]
            self.assertEqual(window.next_event_title.text(), "新日程")
            self.assertEqual(window.next_event_time.text(), "2099-01-01 10:00")
            self.assertEqual(
                window.agenda_preview_list.itemAt(0).widget().findChildren(QLabel)[1].text(),
                "新日程",
            )
            self.assertEqual(
                window.event_list_layout.itemAt(0).widget().findChildren(QLabel)[1].text(),
                "新日程",
            )

            def edit_and_accept():
                dialog = window.findChildren(QDialog)[-1]
                dialog.findChild(QLineEdit).setText("修改后的日程")
                dialog.findChild(QDateTimeEdit).setDateTime(
                    QDateTime.fromString("2099-01-02 11:00", "yyyy-MM-dd HH:mm")
                )
                return QDialog.DialogCode.Accepted

            with patch("floatmate.ui.pages.schedule.QDialog.exec", side_effect=edit_and_accept):
                window._edit_event(event["id"], event["title"], event["starts_at"])
            self.assertEqual(window.next_event_title.text(), "修改后的日程")
            self.assertEqual(window.next_event_time.text(), "2099-01-02 11:00")
            self.assertEqual(
                window.event_list_layout.itemAt(0).widget().findChildren(QLabel)[1].text(),
                "修改后的日程",
            )

            window._delete_event(event["id"])
            self.assertEqual(database.events(), [])
            self.assertEqual(window.next_event_title.text(), "暂无日程")
            self.assertEqual(
                window.agenda_preview_list.itemAt(0).widget().text(),
                "暂无即将开始的日程。",
            )
            self.assertEqual(
                window.event_list_layout.itemAt(0).widget().text(),
                "还没有日程，添加一条试试。",
            )

    def test_todo_dialogs_use_window_as_parent(self):
        def accept_empty():
            dialog = self.window.findChildren(QInputDialog)[-1]
            self.assertIs(dialog.parent(), self.window)
            dialog.setTextValue("")
            return QDialog.DialogCode.Accepted

        with (
            patch("floatmate.ui.pages.todos.QInputDialog.exec", side_effect=accept_empty),
            patch("floatmate.ui.pages.todos.QMessageBox.information") as information,
        ):
            self.window._edit_todo(1, "待办")

        information.assert_called_once_with(self.window, "需要填写内容", "请先输入待办内容。")

    def test_todo_input_enforces_character_limit_for_unicode(self):
        field = self.window.todo_input
        field.clear()
        field.insert("待" * 100)
        field.insert("办")
        self.assertEqual(field.text(), "待" * 100)
        field.clear()
        field.insert("😀" * 100)
        field.insert("😀")
        self.assertEqual(field.text(), "😀" * 100)
        with patch.object(self.window.database, "add_todo") as add_todo:
            self.window._add_todo()
        add_todo.assert_called_once_with("😀" * 100)
        self.assertEqual(field.text(), "")
        field.setText("超" * 101)
        with (
            patch.object(self.window.database, "add_todo") as add_todo,
            patch("floatmate.ui.pages.todos.QMessageBox.information") as information,
        ):
            self.window._add_todo()
        add_todo.assert_not_called()
        information.assert_called_once()

    def test_edit_todo_enforces_limit_for_existing_short_title(self):
        def edit_and_accept():
            dialog = self.window.findChildren(QInputDialog)[-1]
            field = dialog.findChild(QLineEdit)
            field.setText("待" * 100)
            field.insert("办")
            self.assertEqual(field.text(), "待" * 100)
            return QDialog.DialogCode.Accepted

        with (
            patch("floatmate.ui.pages.todos.QInputDialog.exec", side_effect=edit_and_accept),
            patch.object(self.window.database, "update_todo") as update_todo,
        ):
            self.window._edit_todo(1, "待办")
        update_todo.assert_called_once_with(1, "待" * 100)

    def test_edit_todo_limits_input_and_preserves_legacy_titles(self):
        title = "旧" * 150

        def inspect_and_accept():
            dialog = self.window.findChildren(QInputDialog)[-1]
            field = dialog.findChild(QLineEdit)
            self.assertEqual(field.text(), title)
            field.insert("新")
            self.assertEqual(field.text(), title)
            field.setText("😀" * 100)
            field.insert("😀")
            self.assertEqual(field.text(), "😀" * 100)
            return QDialog.DialogCode.Accepted

        with (
            patch("floatmate.ui.pages.todos.QInputDialog.exec", side_effect=inspect_and_accept),
            patch.object(self.window.database, "update_todo") as update_todo,
        ):
            self.window._edit_todo(1, title)
        update_todo.assert_called_once_with(1, "😀" * 100)

        with (
            patch("floatmate.ui.pages.todos.QInputDialog.exec", return_value=QDialog.DialogCode.Accepted),
            patch("floatmate.ui.pages.todos.QMessageBox.information") as information,
            patch.object(self.window.database, "update_todo") as update_todo,
        ):
            self.window._edit_todo(1, title)
        update_todo.assert_not_called()
        information.assert_called_once_with(
            self.window, "内容过长", "待办内容不能超过 100 个字符。"
        )

    def test_long_todo_titles_do_not_cause_horizontal_scrolling(self):
        title = "超长待办" * 100
        self.window._show_page(1)
        with patch.object(
            self.window.database, "todos",
            return_value=[{"id": 1, "title": title, "done": 0}],
        ):
            self.window._refresh_todos()
        QTest.qWait(100)
        scroll = self.window.todo_list_scroll
        task = self.window.todo_list_layout.itemAt(0).widget()
        checkbox = task.findChild(QCheckBox)
        for width in (820, 1100):
            self.window.resize(width, 650)
            QTest.qWait(50)
            self.assertEqual(scroll.horizontalScrollBarPolicy(), Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.assertEqual(scroll.horizontalScrollBar().maximum(), 0)
            self.assertLessEqual(task.width(), scroll.viewport().width())
            self.assertGreater(checkbox.fontMetrics().horizontalAdvance(title), checkbox.width())
            self.assertEqual(checkbox.toolTip(), title)
            self.assertTrue(all(button.isVisible() for button in task.findChildren(QPushButton)))

    def test_event_dialogs_use_window_as_parent(self):
        self.window.event_input.clear()
        with patch("floatmate.ui.pages.schedule.QMessageBox.information") as information:
            self.window._add_event()
        information.assert_called_once_with(self.window, "需要填写标题", "请先输入日程标题。")

        with patch("floatmate.ui.pages.schedule.QDialog.exec", return_value=0):
            self.window._edit_event(1, "日程", "2030-01-01 10:00")
        dialogs = self.window.findChildren(QDialog)
        self.assertEqual(len(dialogs), 1)
        self.assertIs(dialogs[0].parent(), self.window)

    def test_chat_switching_keeps_complete_conversations(self):
        window = self.window
        window._show_page(3)
        window.chat_input.setText("第一问")
        window._send_chat()
        first = window._current_conversation_id
        window.chat_input.setText("第二问")
        window._send_chat()
        self.assertEqual(window.conversation_list.count(), 1)
        self.assertEqual(len(window.database.conversation_messages(first)), 4)

        window._new_chat()
        window._new_chat()
        self.assertEqual(window.conversation_list.count(), 1)
        window.chat_input.setText("另一段")
        window._send_chat()
        second = window._current_conversation_id
        self.assertNotEqual(first, second)
        window.conversation_list.setCurrentRow(1)
        self.assertEqual(window._current_conversation_id, first)
        displayed = [
            label.text()
            for index in range(window.chat_history_layout.count())
            if (widget := window.chat_history_layout.itemAt(index).widget()) is not None
            for label in widget.findChildren(QLabel)
        ]
        self.assertIn("第一问", displayed)
        self.assertIn("第二问", displayed)
        self.assertNotIn("另一段", displayed)

    def test_chat_drafts_are_isolated_by_conversation_and_new_chat(self):
        window = self.window
        window.chat_input.setText("第一段")
        window._send_chat()
        first = window._current_conversation_id
        window.chat_input.setText("  第一段草稿  ")
        window._new_chat()
        self.assertEqual(window.chat_input.text(), "")
        window.chat_input.setText("新对话草稿")
        window.conversation_list.setCurrentRow(0)
        self.assertEqual(window._current_conversation_id, first)
        self.assertEqual(window.chat_input.text(), "  第一段草稿  ")
        window._new_chat()
        self.assertEqual(window.chat_input.text(), "新对话草稿")
        window.chat_input.setText("第二段")
        window._send_chat()
        second = window._current_conversation_id
        self.assertNotEqual(first, second)
        self.assertEqual(window.chat_input.text(), "")
        window.chat_input.setText("第二段草稿")
        window.conversation_list.setCurrentRow(1)
        self.assertEqual(window.chat_input.text(), "  第一段草稿  ")
        window.conversation_list.setCurrentRow(0)
        self.assertEqual(window.chat_input.text(), "第二段草稿")
        window._new_chat()
        self.assertEqual(window.chat_input.text(), "")

    def test_quick_chat_does_not_consume_new_chat_draft(self):
        window = self.window
        window.chat_input.setText("已有对话")
        window._send_chat()
        window.chat_input.setText("已有对话草稿")
        window._new_chat()
        window.chat_input.setText("新对话草稿")
        window.conversation_list.setCurrentRow(0)
        window.quick_chat_input.setText("首页消息")
        window._send_quick_chat()
        self.assertEqual(window.chat_input.text(), "")
        window._new_chat()
        self.assertEqual(window.chat_input.text(), "新对话草稿")
        window.conversation_list.setCurrentRow(1)
        self.assertEqual(window.chat_input.text(), "已有对话草稿")

    def test_failed_chat_draft_remains_with_its_conversation(self):
        window = self.window
        window.chat_input.setText("已有对话")
        window._send_chat()
        window._ai_client.auto_reply = False
        window.chat_input.setText("  待重试  ")
        window._send_chat()
        with patch("floatmate.ui.pages.chat.QMessageBox.warning"):
            window._ai_client.failed.emit("连接失败")
        window._new_chat()
        self.assertEqual(window.chat_input.text(), "")
        window.conversation_list.setCurrentRow(0)
        self.assertEqual(window.chat_input.text(), "  待重试  ")

    def test_chat_does_not_read_todos_or_events_before_agent_request(self):
        window = self.window
        window.chat_input.setText("普通聊天")
        with patch.object(window.database, "todos", side_effect=sqlite3.OperationalError("error")):
            with patch.object(window.database, "events", side_effect=sqlite3.OperationalError("error")):
                window._send_chat()
        self.assertEqual(window._ai_client.requests[-1][-1]["content"], "普通聊天")
        self.assertEqual(window._ai_client.database_path, window.database.path)

    def test_ai_write_requires_confirmation_and_refreshes(self):
        window = self.window
        denied = WriteRequest("create_todo", {"title": "不保存"}, threading.Event())
        with patch("floatmate.ui.pages.chat.QMessageBox.exec", return_value=QMessageBox.StandardButton.No):
            window._ai_client.write_requested.emit(denied)
        self.assertTrue(denied.completed.is_set())
        self.assertEqual(json.loads(denied.result)["status"], "cancelled")
        self.assertEqual(window.database.connection.execute(
            "SELECT count(*) FROM todos WHERE title = ?", ("不保存",)
        ).fetchone()[0], 0)

        approved = WriteRequest("create_todo", {"title": "已确认"}, threading.Event())
        with patch("floatmate.ui.pages.chat.QMessageBox.exec", return_value=QMessageBox.StandardButton.Yes):
            with patch.object(window, "_refresh_todos") as refresh:
                window._ai_client.write_requested.emit(approved)
        self.assertEqual(json.loads(approved.result)["status"], "applied")
        self.assertEqual(window.database.connection.execute(
            "SELECT count(*) FROM todos WHERE title = ?", ("已确认",)
        ).fetchone()[0], 1)
        refresh.assert_called_once()

    def test_ai_event_confirmation_updates_all_schedule_surfaces(self):
        window = self.window
        request = WriteRequest(
            "create_event", {"title": "AI 日程", "starts_at": "2099-01-01 10:00"},
            threading.Event(),
        )
        with patch("floatmate.ui.pages.chat.QMessageBox.exec", return_value=QMessageBox.StandardButton.Yes):
            with patch.object(window, "_refresh_events") as events, \
                    patch.object(window, "_refresh_capsule_schedule") as capsule, \
                    patch.object(window, "_check_schedule_reminders") as reminders:
                window._ai_client.write_requested.emit(request)
        self.assertEqual(json.loads(request.result)["status"], "applied")
        events.assert_called_once()
        capsule.assert_called_once()
        reminders.assert_called_once()

    def test_ai_write_rechecks_cancellation_after_confirmation(self):
        window = self.window
        cancelled = threading.Event()
        request = WriteRequest("create_todo", {"title": "不执行"}, cancelled)
        def close_during_confirmation(*args):
            cancelled.set()
            return QMessageBox.StandardButton.Yes
        with patch("floatmate.ui.pages.chat.QMessageBox.exec", side_effect=close_during_confirmation):
            window._ai_client.write_requested.emit(request)
        self.assertEqual(json.loads(request.result)["status"], "cancelled")
        self.assertEqual(window.database.connection.execute(
            "SELECT count(*) FROM todos WHERE title = ?", ("不执行",)
        ).fetchone()[0], 0)

    def test_deleting_a_conversation_discards_its_draft(self):
        window = self.window
        window.chat_input.setText("对话")
        window._send_chat()
        window.chat_input.setText("已删除的草稿")
        with patch(
            "floatmate.ui.pages.chat.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            window._delete_conversation()
        self.assertEqual(window.chat_input.text(), "")
        window._new_chat()
        self.assertEqual(window.chat_input.text(), "")

    def test_chat_request_uses_history_and_stays_responsive(self):
        window = self.window
        window.chat_input.setText("第一问")
        window._send_chat()
        window._ai_client.auto_reply = False
        window.chat_input.setText("第二问")
        window._send_chat()

        self.assertEqual(window._ai_client.requests[-1], [
            {"role": "user", "content": "第一问"},
            {"role": "assistant", "content": "测试回复"},
            {"role": "user", "content": "第二问"},
        ])
        self.assertTrue(window._chat_busy)
        self.assertFalse(window.chat_send_button.isEnabled())
        self.assertFalse(window.conversation_list.isEnabled())
        self.assertEqual(len(window.database.conversation_messages(window._current_conversation_id)), 2)
        window._ai_client.succeeded.emit("第二答")
        self.assertFalse(window._chat_busy)
        self.assertEqual(window.chat_input.text(), "")
        self.assertEqual(len(window.database.conversation_messages(window._current_conversation_id)), 4)

    def test_chat_scrollbars_hidden_and_mouse_wheel_remains_usable(self):
        window = self.window
        conversation = window.database.create_conversation()
        for index in range(8):
            window.database.add_conversation_exchange(
                conversation, f"问题 {index}", "https://example.test/" + "a" * 500,
            )
        window._current_conversation_id = conversation
        window._show_page(3)
        QTest.qWait(200)
        scroll = window.chat_history_scroll
        scrollbar = scroll.verticalScrollBar()
        self.assertGreater(scrollbar.maximum(), 0)
        self.assertEqual(scrollbar.value(), scrollbar.maximum())
        self.assertEqual(scroll.verticalScrollBarPolicy(), Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.assertEqual(scroll.horizontalScrollBarPolicy(), Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.assertFalse(scrollbar.isVisible())
        self.assertFalse(scroll.horizontalScrollBar().isVisible())
        self.assertEqual(scroll.horizontalScrollBar().maximum(), 0)
        viewport = scroll.viewport()
        position = QPointF(viewport.rect().center())
        wheel = QWheelEvent(
            position, QPointF(viewport.mapToGlobal(position.toPoint())),
            QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False,
        )
        QApplication.sendEvent(viewport, wheel)
        self.assertLess(scrollbar.value(), scrollbar.maximum())
        saved = scrollbar.value()
        window._show_page(0)
        window._show_page(3)
        QTest.qWait(200)
        self.assertEqual(scrollbar.value(), saved)
        window._queue_chat_scroll(None)
        QApplication.sendEvent(viewport, wheel)
        saved = scrollbar.value()
        QTest.qWait(200)
        self.assertEqual(scrollbar.value(), saved)

    def test_chat_theme_toggle_preserves_widgets_and_scroll_position(self):
        window = self.window
        conversation = window.database.create_conversation()
        for index in range(8):
            window.database.add_conversation_exchange(
                conversation, f"问题 {index}", f"回答 {index} " + "长回答" * 100,
            )
        window._current_conversation_id = conversation
        window._show_page(3)
        QTest.qWait(150)
        scrollbar = window.chat_history_scroll.verticalScrollBar()
        self.assertGreater(scrollbar.maximum(), 0)
        self.assertEqual(scrollbar.value(), scrollbar.maximum())
        bubble = next(
            label for label in window.chat_history_content.findChildren(QLabel)
            if label.objectName() == "chatBubble" and label.text() == "问题 0"
        )
        QTest.qWait(500)
        for _ in range(3):
            QTest.mouseClick(window.theme_button, Qt.MouseButton.LeftButton)
            QTest.qWait(200)
            self.assertIn(bubble, window.chat_history_content.findChildren(QLabel))
            self.assertEqual(scrollbar.value(), scrollbar.maximum())
        QTest.qWait(500)
        position = scrollbar.maximum() // 2
        scrollbar.setValue(position)
        bubble.setSelection(0, 2)
        QTest.qWait(150)
        self.assertEqual(scrollbar.value(), position)
        QTest.mouseClick(window.theme_button, Qt.MouseButton.LeftButton)
        QTest.qWait(200)
        self.assertEqual(scrollbar.value(), position)
        self.assertIn(bubble, window.chat_history_content.findChildren(QLabel))
        self.assertEqual(bubble.selectedText(), "问题")

        window._ai_client.auto_reply = False
        window.chat_input.setText("最新问题")
        window._send_chat()
        QTest.qWait(200)
        self.assertEqual(scrollbar.value(), scrollbar.maximum())
        window._ai_client.succeeded.emit("最新回答 " + "长回答" * 100)
        QTest.qWait(200)
        self.assertEqual(scrollbar.value(), scrollbar.maximum())

    def test_chat_navigation_and_star_refresh_preserve_reading_state(self):
        window = self.window
        conversation = window.database.create_conversation()
        for index in range(8):
            window.database.add_conversation_exchange(
                conversation, f"问题 {index}", "长回答" * 100,
            )
        window._current_conversation_id = conversation
        window._show_page(3)
        QTest.qWait(200)
        scrollbar = window.chat_history_scroll.verticalScrollBar()
        position = scrollbar.maximum() // 3
        self.assertGreater(position, 0)
        scrollbar.setValue(position)
        bubble = next(
            label for label in window.chat_history_content.findChildren(QLabel)
            if label.objectName() == "chatBubble" and label.text() == "问题 0"
        )
        bubble.setSelection(0, 2)

        window._show_page(3)
        window._show_page(0)
        window._show_page(3)
        window.star_chat_button.click()
        QTest.qWait(200)
        self.assertIs(
            next(label for label in window.chat_history_content.findChildren(QLabel)
                 if label.objectName() == "chatBubble" and label.text() == "问题 0"),
            bubble,
        )
        self.assertEqual(bubble.selectedText(), "问题")
        self.assertEqual(scrollbar.value(), position)

    def test_chat_switching_restores_each_conversation_scroll_position(self):
        window = self.window
        conversations = []
        for number in range(2):
            conversation = window.database.create_conversation()
            conversations.append(conversation)
            for index in range(8):
                window.database.add_conversation_exchange(
                    conversation, f"问题 {number}-{index}", "长回答" * 100,
                )
        window._current_conversation_id = conversations[0]
        window._show_page(3)
        QTest.qWait(200)
        scrollbar = window.chat_history_scroll.verticalScrollBar()
        first_position = scrollbar.maximum() // 3
        self.assertGreater(first_position, 0)
        scrollbar.setValue(first_position)
        scrollbar.triggerAction(QAbstractSlider.SliderAction.SliderMove)
        window.conversation_list.setCurrentRow(0)
        QTest.qWait(200)
        second_position = scrollbar.maximum() // 2
        self.assertGreater(second_position, 0)
        scrollbar.setValue(second_position)
        scrollbar.triggerAction(QAbstractSlider.SliderAction.SliderMove)
        window.conversation_list.setCurrentRow(1)
        QTest.qWait(200)
        self.assertEqual(window._current_conversation_id, conversations[0])
        self.assertEqual(scrollbar.value(), first_position)
        window.conversation_list.setCurrentRow(0)
        QTest.qWait(200)
        self.assertEqual(window._current_conversation_id, conversations[1])
        self.assertEqual(scrollbar.value(), second_position)
        window.conversation_list.setCurrentRow(1)
        self.assertEqual(window._chat_scroll_target, first_position)
        window.conversation_list.setCurrentRow(0)
        self.assertEqual(window._chat_scroll_target, second_position)
        window.conversation_list.setCurrentRow(1)
        self.assertEqual(window._chat_scroll_target, first_position)
        QTest.qWait(200)
        self.assertEqual(scrollbar.value(), first_position)

    def test_chat_reply_preserves_selection_and_does_not_interrupt_history(self):
        window = self.window
        conversation = window.database.create_conversation()
        for index in range(8):
            window.database.add_conversation_exchange(
                conversation, f"问题 {index}", "长回答" * 100,
            )
        window._current_conversation_id = conversation
        window._show_page(3)
        QTest.qWait(200)
        window._ai_client.auto_reply = False
        window.chat_input.setText("最新问题")
        window._send_chat()
        QTest.qWait(200)
        scrollbar = window.chat_history_scroll.verticalScrollBar()
        self.assertEqual(scrollbar.value(), scrollbar.maximum())
        position = scrollbar.maximum() // 3
        scrollbar.setValue(position)
        bubble = next(
            label for label in window.chat_history_content.findChildren(QLabel)
            if label.objectName() == "chatBubble" and label.text() == "问题 0"
        )
        pending = next(
            label for label in window.chat_history_content.findChildren(QLabel)
            if label.objectName() == "chatBubble" and label.text() == "最新问题"
        )
        bubble.setSelection(0, 2)
        window._show_page(0)
        window._ai_client.succeeded.emit("最新回答 " + "长回答" * 100)
        window._show_page(3)
        QTest.qWait(200)
        self.assertEqual(scrollbar.value(), position)
        self.assertEqual(bubble.selectedText(), "问题")
        self.assertIn(bubble, window.chat_history_content.findChildren(QLabel))
        self.assertIn(pending, window.chat_history_content.findChildren(QLabel))

    def test_manual_scrolling_cancels_pending_automatic_scroll(self):
        window = self.window
        conversation = window.database.create_conversation()
        for index in range(8):
            window.database.add_conversation_exchange(
                conversation, f"问题 {index}", "长回答" * 100,
            )
        window._current_conversation_id = conversation
        window._show_page(3)
        QTest.qWait(200)
        scrollbar = window.chat_history_scroll.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum() // 2)
        window._queue_chat_scroll(None)
        scrollbar.triggerAction(QAbstractSlider.SliderAction.SliderSingleStepSub)
        position = scrollbar.value()
        QTest.qWait(200)
        self.assertGreater(position, 0)
        self.assertLess(position, scrollbar.maximum())
        self.assertEqual(scrollbar.value(), position)

    def test_new_chat_keeps_pending_message_widget_when_reply_arrives(self):
        window = self.window
        window._show_page(3)
        window._ai_client.auto_reply = False
        window.chat_input.setText("第一问")
        window._send_chat()
        pending = next(
            label for label in window.chat_history_content.findChildren(QLabel)
            if label.objectName() == "chatBubble" and label.text() == "第一问"
        )
        pending.setSelection(0, 2)
        window._ai_client.succeeded.emit("第一答")
        QTest.qWait(200)
        self.assertIsNotNone(window._current_conversation_id)
        self.assertIn(pending, window.chat_history_content.findChildren(QLabel))
        self.assertEqual(pending.selectedText(), "第一")

    def test_pending_message_and_thinking_indicator_survive_refresh(self):
        window = self.window
        window._ai_client.auto_reply = False
        window._show_page(3)
        window.chat_input.setText("  等待回复  ")
        window._send_chat()
        self.assertEqual(window.chat_input.text(), "")
        self.assertEqual(window.database.conversations(), [])
        self.assertTrue(window._thinking_timer.isActive())
        self.assertEqual(window._thinking_label.text(), ".")
        self.assertEqual(window._thinking_label.property("chatRole"), "assistant")
        sent_time = window._pending_chat_local_time
        pending_time_labels = [
            widget for index in range(window.chat_history_layout.count())
            if (widget := window.chat_history_layout.itemAt(index).widget()) is not None
            and widget.accessibleName() == "发送时间"
        ]
        self.assertEqual([label.text() for label in pending_time_labels], [sent_time])
        self.assertTrue(pending_time_labels[0].alignment() & Qt.AlignmentFlag.AlignRight)
        window._animate_thinking()
        self.assertEqual(window._thinking_label.text(), "..")
        thinking_label = window._thinking_label
        window._toggle_theme()
        self.assertIs(window._thinking_label, thinking_label)
        self.assertEqual(window._thinking_label.text(), "..")
        self.app.processEvents()
        image = thinking_label.grab().toImage()
        self.assertEqual(image.pixelColor(5, image.height() // 2).name(), "#222c32")
        labels = [
            label.text()
            for index in range(window.chat_history_layout.count())
            if (widget := window.chat_history_layout.itemAt(index).widget()) is not None
            for label in widget.findChildren(QLabel)
        ]
        self.assertEqual(labels.count("等待回复"), 1)
        self.assertEqual(labels.count(".."), 1)
        window._ai_client.succeeded.emit("完成")
        self.assertIsNone(window._thinking_label)
        self.assertFalse(window._thinking_timer.isActive())
        rows = window.database.conversation_messages(window._current_conversation_id)
        self.assertEqual([row["content"] for row in rows], ["等待回复", "完成"])
        timestamps = [
            label.text()
            for index in range(window.chat_history_layout.count())
            if (widget := window.chat_history_layout.itemAt(index).widget()) is not None
            for label in widget.findChildren(QLabel)
            if label.accessibleName() == "回复时间"
        ]
        self.assertEqual(timestamps, [rows[1]["local_time"]])
        self.assertEqual(rows[0]["local_time"], sent_time)

    def test_failed_chat_keeps_draft_and_does_not_save_exchange(self):
        window = self.window
        window._ai_client.auto_reply = False
        window.chat_input.setText("  失败的消息  ")
        window._send_chat()
        self.assertEqual(window.chat_input.text(), "")
        with patch("floatmate.ui.pages.chat.QMessageBox.warning") as warning:
            window._ai_client.failed.emit("连接失败")
        warning.assert_called_once()
        self.assertEqual(window.chat_input.text(), "  失败的消息  ")
        self.assertEqual(window.database.conversations(), [])
        self.assertFalse(window._chat_busy)
        self.assertFalse(window._thinking_timer.isActive())
        self.assertIsNone(window._thinking_label)
        self.assertTrue(window.chat_send_button.isEnabled())

    def test_failed_quick_chat_retains_home_input(self):
        window = self.window
        window._ai_client.auto_reply = False
        window.quick_chat_input.setText("首页消息")
        window._send_quick_chat()
        self.assertEqual(window.pages.currentIndex(), 3)
        self.assertEqual(window.quick_chat_input.text(), "")
        self.assertEqual(window._thinking_label.text(), ".")
        with patch("floatmate.ui.pages.chat.QMessageBox.warning") as warning:
            window._ai_client.failed.emit("连接失败")
        self.assertIn("首页输入内容已保留", warning.call_args.args[2])
        self.assertEqual(window.quick_chat_input.text(), "首页消息")
        self.assertEqual(window.database.conversations(), [])

    def test_old_reply_with_no_timestamp_displays_unknown(self):
        window = self.window
        conversation = window.database.create_conversation()
        with window.database.connection:
            window.database.connection.execute(
                "INSERT INTO conversation_messages (conversation_id, role, content) VALUES (?, ?, ?)",
                (conversation, "assistant", "旧回答"),
            )
        window._current_conversation_id = conversation
        window._show_page(3)
        timestamps = [
            label.text()
            for index in range(window.chat_history_layout.count())
            if (widget := window.chat_history_layout.itemAt(index).widget()) is not None
            for label in widget.findChildren(QLabel)
            if label.accessibleName() == "回复时间"
        ]
        self.assertEqual(timestamps, ["时间未知"])

    def test_quick_chat_starts_a_new_conversation(self):
        window = self.window
        window._show_page(3)
        window.chat_input.setText("已有对话")
        window._send_chat()
        original = window._current_conversation_id
        previous_messages = [
            (row["role"], row["content"])
            for row in window.database.conversation_messages(original)
        ]
        window._show_page(0)
        window.quick_chat_input.setText("首页第一条")
        QTest.keyClick(window.quick_chat_input, Qt.Key.Key_Return)
        first = window._current_conversation_id
        self.assertNotEqual(first, original)
        self.assertEqual(window.pages.currentIndex(), 3)
        self.assertEqual(window.quick_chat_input.text(), "")
        self.assertEqual(
            [row["content"] for row in window.database.conversation_messages(first)][0],
            "首页第一条",
        )
        self.assertEqual(
            [(row["role"], row["content"]) for row in window.database.conversation_messages(original)],
            previous_messages,
        )

        window._show_page(0)
        window.quick_chat_input.setText("首页第二条")
        button = next(
            button for button in window.quick_chat_input.parentWidget().findChildren(QPushButton)
            if button.text() == "开始对话"
        )
        button.click()
        second = window._current_conversation_id
        self.assertNotEqual(second, first)
        self.assertEqual(len(window.database.conversation_messages(first)), 2)
        self.assertEqual(
            [row["content"] for row in window.database.conversation_messages(second)][0],
            "首页第二条",
        )
        self.assertEqual(window.conversation_list.currentRow(), 0)

        window._show_page(0)
        window.quick_chat_input.setText("  ")
        button.click()
        self.assertEqual(window.pages.currentIndex(), 0)
        self.assertEqual(window._current_conversation_id, second)
        self.assertEqual(len(window.database.conversations()), 3)

    def test_conversation_list_elides_long_titles_without_horizontal_scrolling(self):
        window = self.window
        title = "宽字符对话标题" * 10
        conversations = []
        for index in range(12):
            conversation = window.database.create_conversation()
            conversations.append(conversation)
            window.database.add_conversation_exchange(
                conversation, f"{title} {index}", "回复",
            )
            window.database.set_conversation_starred(conversation, True)

        window._show_page(3)
        QTest.qWait(100)
        conversation_list = window.conversation_list
        self.assertEqual(
            conversation_list.horizontalScrollBarPolicy(),
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
        )
        self.assertEqual(conversation_list.textElideMode(), Qt.TextElideMode.ElideRight)
        self.assertGreater(conversation_list.verticalScrollBar().maximum(), 0)
        item = conversation_list.item(0)
        self.assertTrue(item.text().startswith("★ "))
        self.assertEqual(item.toolTip(), f"{title} 11")
        for dark in (False, True):
            window._dark_mode = dark
            window._apply_theme()
            QTest.qWait(50)
            self.assertFalse(conversation_list.horizontalScrollBar().isVisible())
            self.assertEqual(conversation_list.horizontalScrollBar().maximum(), 0)
            self.assertLessEqual(
                conversation_list.visualItemRect(item).width(),
                conversation_list.viewport().width(),
            )
            metrics = conversation_list.fontMetrics()
            self.assertGreater(
                metrics.horizontalAdvance(item.text()), conversation_list.viewport().width()
            )
            self.assertTrue(
                metrics.elidedText(
                    item.text(), Qt.TextElideMode.ElideRight,
                    conversation_list.visualItemRect(item).width() - 20,
                ).endswith("…")
            )
        conversation_list.setCurrentRow(11)
        self.assertEqual(window._current_conversation_id, conversations[0])

    def test_chat_history_is_ordered_by_most_recent_exchange(self):
        window = self.window
        window._show_page(3)

        def titles():
            return [
                window.conversation_list.item(index).text()
                for index in range(window.conversation_list.count())
            ]

        window.chat_input.setText("第一段")
        window._send_chat()
        window.star_chat_button.click()
        window._new_chat()
        window.chat_input.setText("第二段")
        window._send_chat()
        window._new_chat()
        window.chat_input.setText("第三段")
        window._send_chat()
        self.assertEqual(titles(), ["第三段", "第二段", "★ 第一段"])

        window.conversation_list.setCurrentRow(2)
        self.assertEqual(titles(), ["第三段", "第二段", "★ 第一段"])
        window.chat_input.setText("继续第一段")
        window._send_chat()
        self.assertEqual(titles(), ["★ 第一段", "第三段", "第二段"])
        self.assertEqual(window.conversation_list.currentRow(), 0)
        window._show_page(0)
        window._show_page(3)
        self.assertEqual(titles(), ["★ 第一段", "第三段", "第二段"])

    def test_markdown_bubble_sizes_long_content_without_clipping(self):
        window = self.window
        window._show_page(3)
        window._ai_client.auto_reply = False
        samples = (
            "仍有一颗心",
            "a" * 350,
            "```python\n" + "X" * 300 + "\n```",
            "| A | B |\n| --- | --- |\n| " + "x" * 120 + " | 内容 |",
            (
                "| " + " | ".join(f"column{i}" for i in range(8)) + " |\n"
                "| " + " | ".join("---" for _ in range(8)) + " |\n"
                "| " + " | ".join("abcdefghijklmno" for _ in range(8)) + " |"
            ),
        )
        for text in samples:
            with self.subTest(text=text[:20]):
                window._new_chat()
                window.chat_input.setText("测试")
                window._send_chat()
                window._ai_client.succeeded.emit(text)
                QTest.qWait(50)
                bubble = next(
                    item for item in window.chat_history_content.findChildren(MarkdownChatBubble)
                    if item.isVisible()
                )
                document = bubble._layout_document(bubble.contentsRect().width())
                self.assertGreaterEqual(
                    bubble.contentsRect().height(), document.size().height() - 0.01,
                )
                self.assertLessEqual(
                    document.size().width(), bubble.contentsRect().width() + 0.01,
                )
                parent = bubble.parentWidget().parentWidget()
                if isinstance(parent, MarkdownBubbleScroll):
                    self.assertEqual(
                        window.chat_history_scroll.horizontalScrollBar().maximum(), 0,
                    )
                if text == samples[0]:
                    self.assertLess(bubble.width(), 200)
                    self.assertLess(bubble.height(), 80)
                elif text == samples[1]:
                    for width in (820, 1100):
                        window.resize(width, 650)
                        QTest.qWait(100)
                        document = bubble._layout_document(bubble.contentsRect().width())
                        self.assertGreaterEqual(
                            bubble.contentsRect().height(), document.size().height() - 0.01,
                        )

    def test_markdown_bubble_content_stays_at_top_when_widget_is_tall(self):
        window = self.window
        window._dark_mode = True
        window._apply_theme()
        bubble = MarkdownChatBubble(
            "今天（2026-12-30）只有 1 个日程：\n\n"
            "| 时间 | 日程 |\n| --- | --- |\n| 16:59 | 项目例会需要汇报 |",
            dark_mode=True,
        )
        bubble.setParent(window.chat_history_content)
        bubble.setFixedSize(560, 230)
        bubble.show()
        self.app.processEvents()

        image = bubble.grab().toImage()
        text_pixels = [
            (x, y)
            for y in range(image.height())
            for x in range(image.width())
            if (color := image.pixelColor(x, y)).red() > 160
            and color.green() > 160
            and color.blue() > 160
        ]
        self.assertTrue(text_pixels)
        self.assertLess(min(y for _x, y in text_pixels), 40)
        bubble.deleteLater()

    def test_wrapped_markdown_reply_uses_qt_required_height(self):
        window = self.window
        window._show_page(3)
        window._ai_client.auto_reply = False
        window.chat_input.setText("今天的天气怎么样？")
        window._send_chat()
        window._ai_client.succeeded.emit(
            "你想查询哪个城市今天的天气？请告诉我城市名，例如“北京”或“上海”。"
        )
        QTest.qWait(100)

        bubble = next(
            item for item in window.chat_history_content.findChildren(MarkdownChatBubble)
            if item.isVisible()
        )
        qt_required_height = super(MarkdownChatBubble, bubble).heightForWidth(bubble.width())
        self.assertGreaterEqual(bubble.height(), qt_required_height)

    def test_wide_markdown_table_scrolls_only_its_own_bubble(self):
        window = self.window
        window._show_page(3)
        window._ai_client.auto_reply = False
        window.chat_input.setText("宽表格")
        window._send_chat()
        table = (
            "| " + " | ".join(f"列{i}" for i in range(30)) + " |\n"
            "| " + " | ".join("---" for _ in range(30)) + " |\n"
            "| " + " | ".join("abcdefghijk" for _ in range(30)) + " |\n\n"
            + "\n\n".join(f"滚动测试 {i}" for i in range(30))
        )
        window._show_page(0)
        window._ai_client.succeeded.emit(table)
        QTest.qWait(100)
        window._show_page(3)
        for _ in range(20):
            QTest.qWait(50)
            containers = window.chat_history_content.findChildren(MarkdownBubbleScroll)
            if containers and containers[-1].horizontalScrollBar().maximum() > 0:
                break
        bubble = next(
            item for item in window.chat_history_content.findChildren(MarkdownChatBubble)
            if item.isVisible()
        )
        document = bubble._layout_document(bubble.contentsRect().width())
        self.assertLessEqual(document.size().width(), bubble.contentsRect().width() + 0.01)
        local_scroll = bubble.parentWidget().parentWidget()
        self.assertIsInstance(local_scroll, MarkdownBubbleScroll)
        self.assertGreater(local_scroll.horizontalScrollBar().maximum(), 0)
        self.assertFalse(local_scroll.horizontalScrollBar().isVisible())
        self.assertLessEqual(local_scroll.width(), window.chat_history_scroll.viewport().width())
        outer_scroll = window.chat_history_scroll.horizontalScrollBar()
        self.assertEqual(outer_scroll.maximum(), 0)
        self.assertFalse(outer_scroll.isVisible())
        local_scroll.horizontalScrollBar().setValue(local_scroll.horizontalScrollBar().maximum())
        self.assertEqual(
            local_scroll.horizontalScrollBar().value(),
            local_scroll.horizontalScrollBar().maximum(),
        )
        self.assertEqual(outer_scroll.value(), 0)
        self.assertEqual(local_scroll.verticalScrollBar().maximum(), 0)
        viewport = local_scroll.viewport()
        position = QPointF(viewport.rect().center())
        for pixel_delta, angle_delta, modifiers in (
            (QPoint(), QPoint(120, 0), Qt.KeyboardModifier.NoModifier),
            (QPoint(), QPoint(0, 120), Qt.KeyboardModifier.ShiftModifier),
            (QPoint(30, 0), QPoint(), Qt.KeyboardModifier.NoModifier),
        ):
            local_scroll.horizontalScrollBar().setValue(local_scroll.horizontalScrollBar().maximum())
            wheel = QWheelEvent(
                position, QPointF(viewport.mapToGlobal(position.toPoint())),
                pixel_delta, angle_delta, Qt.MouseButton.NoButton, modifiers,
                Qt.ScrollPhase.ScrollUpdate, False,
            )
            QApplication.sendEvent(viewport, wheel)
            self.assertLess(
                local_scroll.horizontalScrollBar().value(),
                local_scroll.horizontalScrollBar().maximum(),
            )
            self.assertEqual(outer_scroll.value(), 0)
        local_scroll.horizontalScrollBar().setValue(0)

        wheel = QWheelEvent(
            position, QPointF(viewport.mapToGlobal(position.toPoint())),
            QPoint(-30, 0), QPoint(), Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.ScrollUpdate, False,
        )
        QApplication.sendEvent(viewport, wheel)
        self.assertGreater(local_scroll.horizontalScrollBar().value(), 0)
        bubble.setSelection(1, 2)
        selection = bubble.selectedText()
        self.assertTrue(selection)
        horizontal_position = local_scroll.horizontalScrollBar().value()
        window._dark_mode = True
        window._apply_theme()
        QTest.qWait(100)
        self.assertFalse(local_scroll.horizontalScrollBar().isVisible())
        self.assertEqual(bubble.selectedText(), selection)
        self.assertEqual(local_scroll.horizontalScrollBar().value(), horizontal_position)
        document = bubble._layout_document(bubble.contentsRect().width())
        self.assertGreaterEqual(
            bubble.contentsRect().height(), document.size().height() - 0.01,
        )
        for width in (820, 1100):
            window.resize(width, 650)
            QTest.qWait(100)
            self.assertEqual(outer_scroll.maximum(), 0)
            self.assertGreater(local_scroll.horizontalScrollBar().maximum(), 0)
            self.assertFalse(local_scroll.horizontalScrollBar().isVisible())
            self.assertLessEqual(
                local_scroll.width(), window.chat_history_scroll.viewport().width(),
            )
            self.assertEqual(local_scroll.verticalScrollBar().maximum(), 0)
        vertical_scroll = window.chat_history_scroll.verticalScrollBar()
        vertical_scroll.setValue(vertical_scroll.maximum())
        self.assertGreater(vertical_scroll.value(), 0)
        viewport = local_scroll.viewport()
        position = QPointF(viewport.rect().center())
        wheel = QWheelEvent(
            position, QPointF(viewport.mapToGlobal(position.toPoint())),
            QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False,
        )
        QApplication.sendEvent(viewport, wheel)
        self.assertLess(vertical_scroll.value(), vertical_scroll.maximum())
        window._new_chat()
        QTest.qWait(200)
        self.assertEqual(window.chat_history_scroll.horizontalScrollBar().maximum(), 0)

    def test_last_table_bottom_border_is_painted(self):
        window = self.window
        window._show_page(3)
        window._ai_client.auto_reply = False
        for dark in (False, True):
            for value in ("示例数据", "abcdefghij" * 10):
                with self.subTest(dark=dark, wide=len(value) > 10):
                    window._dark_mode = dark
                    window._apply_theme()
                    window._new_chat()
                    window.chat_input.setText("表格测试")
                    window._send_chat()
                    window._ai_client.succeeded.emit(
                        "| 名称 | 内容 |\n| --- | --- |\n"
                        f"| 最后一行 | {value} |"
                    )
                    QTest.qWait(150)
                    bubble = next(
                        item for item in window.chat_history_content.findChildren(MarkdownChatBubble)
                        if item.isVisible()
                    )
                    document = bubble.findChild(QTextDocument)
                    self.assertIsNotNone(document)
                    table = next(
                        frame for frame in document.rootFrame().childFrames()
                        if isinstance(frame, QTextTable)
                    )
                    layout = document.documentLayout()
                    last_text_bottom = max(
                        layout.blockBoundingRect(
                            table.cellAt(1, column).firstCursorPosition().block()
                        ).bottom()
                        for column in range(table.columns())
                    )
                    parent = bubble.parentWidget().parentWidget()
                    if isinstance(parent, MarkdownBubbleScroll):
                        self.assertEqual(parent.verticalScrollBar().maximum(), 0)
                        viewport = parent.viewport()
                        origin = bubble.mapTo(viewport, QPoint())
                        image = viewport.grab().toImage()
                    else:
                        origin = QPoint()
                        image = bubble.grab().toImage()
                    scale = image.devicePixelRatio()
                    start_y = int((origin.y() + bubble.contentsRect().top() + last_text_bottom) * scale)
                    end_y = int((origin.y() + bubble.contentsRect().bottom() + 1) * scale)
                    left = max(0, int((origin.x() + 30) * scale))
                    right = min(image.width(), int((origin.x() + 200) * scale))
                    border_pixels = max(
                        (
                            sum(
                                100 < color.red() < 190
                                and 120 < color.green() < 195
                                and 130 < color.blue() < 210
                                for x in range(left, right)
                                for color in (image.pixelColor(x, y),)
                            )
                            for y in range(start_y, min(end_y, image.height()))
                        ),
                        default=0,
                    )
                    self.assertGreater(border_pixels, (right - left) // 2)

    def test_long_table_bottom_is_not_clipped(self):
        window = self.window
        window._show_page(3)
        window._ai_client.auto_reply = False
        window.chat_input.setText("表格测试")
        window._send_chat()
        table = (
            "| " + " | ".join(f"列{i}" for i in range(30)) + " |\n"
            "| " + " | ".join("---" for _ in range(30)) + " |\n"
            "| " + " | ".join("abcdefghijk" for _ in range(30)) + " |\n\n"
            + "\n\n".join(f"说明 {i}" for i in range(30))
            + "\n\n| 测试 | 内容 |\n| --- | --- |\n"
            "| 链接 | [最后一行](https://example.com) |"
        )
        window._ai_client.succeeded.emit(table)
        QTest.qWait(150)
        bubble = next(
            item for item in window.chat_history_content.findChildren(MarkdownChatBubble)
            if item.isVisible()
        )
        local_scroll = bubble.parentWidget().parentWidget()
        self.assertIsInstance(local_scroll, MarkdownBubbleScroll)
        for dark, width in ((False, 960), (False, 820), (True, 1100), (False, 960)):
            with self.subTest(dark=dark, width=width):
                window._dark_mode = dark
                window._apply_theme()
                window.resize(width, 650)
                QTest.qWait(150)
                document = bubble.findChild(QTextDocument)
                self.assertIsNotNone(document)
                last_table = [
                    frame for frame in document.rootFrame().childFrames()
                    if isinstance(frame, QTextTable)
                ][-1]
                last_bottom = document.documentLayout().frameBoundingRect(last_table).bottom()
                self.assertEqual(local_scroll.verticalScrollBar().maximum(), 0)
                self.assertGreaterEqual(
                    local_scroll.viewport().height(),
                    bubble.contentsRect().top() + last_bottom,
                )
                self.assertGreaterEqual(
                    bubble.contentsRect().height(), document.size().height() - 0.01,
                )
                outer_scroll = window.chat_history_scroll
                outer_scroll.verticalScrollBar().setValue(
                    outer_scroll.verticalScrollBar().maximum(),
                )
                QTest.qWait(20)
                bottom_in_view = bubble.mapTo(
                    outer_scroll.viewport(),
                    QPoint(0, bubble.contentsRect().top() + int(last_bottom)),
                ).y()
                self.assertGreaterEqual(bottom_in_view, 0)
                self.assertLess(bottom_in_view, outer_scroll.viewport().height())

    def test_regular_reply_bottom_is_not_clipped(self):
        window = self.window
        window._show_page(3)
        window._ai_client.auto_reply = False
        for reply in (
            "\n\n".join(f"普通回复第 {i} 段" for i in range(25)),
            "今天的日程：\n\n| 时间 | 日程 |\n| --- | --- |\n"
            "| 16:59 | 项目例会 |\n\n" + "\n\n".join(f"补充 {i}" for i in range(20)),
        ):
            with self.subTest(reply=reply[:15]):
                window._new_chat()
                window.chat_input.setText("测试")
                window._send_chat()
                window._ai_client.succeeded.emit(reply)
                QTest.qWait(150)
                bubble = next(
                    item for item in window.chat_history_content.findChildren(MarkdownChatBubble)
                    if item.isVisible()
                )
                document = bubble.findChild(QTextDocument)
                self.assertIsNotNone(document)
                self.assertGreaterEqual(
                    bubble.contentsRect().height(), document.size().height() - 0.01,
                )
                outer_scroll = window.chat_history_scroll
                outer_scroll.verticalScrollBar().setValue(
                    outer_scroll.verticalScrollBar().maximum(),
                )
                QTest.qWait(20)
                bottom_in_view = bubble.mapTo(
                    outer_scroll.viewport(),
                    QPoint(0, bubble.contentsRect().top() + int(document.size().height()) - 1),
                ).y()
                self.assertGreaterEqual(bottom_in_view, 0)
                self.assertLess(bottom_in_view, outer_scroll.viewport().height())

    def test_markdown_table_bubble_uses_available_width(self):
        window = self.window
        window._show_page(3)
        window._ai_client.auto_reply = False
        window.chat_input.setText("今天的日程有哪些？")
        window._send_chat()
        window._ai_client.succeeded.emit(
            "今天（2026-12-30）只有 1 个日程：\n\n"
            "| 时间 | 日程 |\n| --- | --- |\n| 16:59 | 项目例会需要汇报 |"
        )
        QTest.qWait(100)

        bubble = next(
            item for item in window.chat_history_content.findChildren(MarkdownChatBubble)
            if item.isVisible()
        )
        self.assertGreaterEqual(bubble.width(), 400)
        self.assertLessEqual(
            bubble.width(), min(bubble._MAX_WIDTH, window.chat_history_scroll.viewport().width()),
        )

    def test_extremely_wide_table_matches_rendered_layout(self):
        window = self.window
        window._show_page(3)
        window._ai_client.auto_reply = False
        for count, value in ((100, "abcdefghijk"), (128, "abcdefghijk"), (70, "x" * 80)):
            with self.subTest(columns=count):
                window._dark_mode = False
                window._apply_theme()
                window._new_chat()
                window.chat_input.setText("超宽表格")
                window._send_chat()
                table = (
                    "| " + " | ".join(f"列{i}" for i in range(count)) + " |\n"
                    "| " + " | ".join("---" for _ in range(count)) + " |\n"
                    "| " + " | ".join(value for _ in range(count)) + " |"
                )
                window._ai_client.succeeded.emit(table)
                QTest.qWait(100)
                bubble = next(
                    item for item in window.chat_history_content.findChildren(MarkdownChatBubble)
                    if item.isVisible()
                )
                local_scroll = bubble.parentWidget().parentWidget()
                self.assertIsInstance(local_scroll, MarkdownBubbleScroll)
                document = bubble.findChild(QTextDocument)
                self.assertIsNotNone(document)
                tables = [
                    frame for frame in document.rootFrame().childFrames()
                    if isinstance(frame, QTextTable)
                ]
                self.assertEqual(len(tables), 1)
                table_frame = tables[0]
                last_block = table_frame.cellAt(1, count - 1).firstCursorPosition().block()
                last_rect = document.documentLayout().blockBoundingRect(last_block)
                self.assertLessEqual(last_rect.right(), document.textWidth())
                self.assertLessEqual(
                    bubble.contentsRect().height(), rendered_document_bottom(document) + 4,
                )
                local_scroll.horizontalScrollBar().setValue(
                    local_scroll.horizontalScrollBar().maximum(),
                )
                self.assertGreater(local_scroll.horizontalScrollBar().maximum(), 0)
                self.assertFalse(local_scroll.horizontalScrollBar().isVisible())
                self.assertGreaterEqual(
                    local_scroll.viewport().width() + local_scroll.horizontalScrollBar().value(),
                    bubble.contentsRect().left() + last_rect.right(),
                )
                QTest.qWait(50)
                viewport = local_scroll.viewport()
                position = bubble.mapTo(viewport, QPoint())
                text_rect = last_rect.translated(
                    position.x() + bubble.contentsRect().left(),
                    position.y() + bubble.contentsRect().top(),
                )
                image = viewport.grab().toImage()
                scale = image.devicePixelRatio()
                dark_pixels = sum(
                    max(color.red(), color.green(), color.blue()) < 150
                    for x in range(
                        max(0, int((text_rect.left() + 2) * scale)),
                        min(image.width(), int((text_rect.right() - 2) * scale)),
                    )
                    for y in range(
                        max(0, int((text_rect.top() + 2) * scale)),
                        min(image.height(), int((text_rect.bottom() - 2) * scale)),
                    )
                    for color in (image.pixelColor(x, y),)
                )
                self.assertGreater(dark_pixels, 20)
                window._dark_mode = True
                window._apply_theme()
                window.resize(820, 650)
                QTest.qWait(100)
                document = bubble.findChild(QTextDocument)
                self.assertLessEqual(document.size().width(), document.textWidth() + 1)
                self.assertLessEqual(
                    bubble.contentsRect().height(), rendered_document_bottom(document) + 4,
                )
                self.assertEqual(window.chat_history_scroll.horizontalScrollBar().maximum(), 0)

    def test_adjacent_code_blocks_group_by_language(self):
        cases = (
            ("```python\na\n```\n\n```python\nb\n```", 1),
            ("```Python\na\n```\n\n```python title\nb\n```", 1),
            ("```python\na\n```\n\n```javascript\nb\n```", 2),
            ("```\na\n```\n\n```\nb\n```", 1),
            ("```\na\n```\n\n```python\nb\n```", 2),
            ("```python\na\n\nb\n```\n\n说明\n\n```python\nc\n```", 2),
        )
        for markdown, expected_boxes in cases:
            with self.subTest(markdown=markdown):
                bubble = MarkdownChatBubble(markdown)
                self.assertEqual(bubble.text().count("padding:8px;"), expected_boxes)

    def test_code_block_long_lines_fit_their_scrollable_frame(self):
        window = self.window
        window._show_page(3)
        window._ai_client.auto_reply = False
        for markdown in (
            "```python\n" + "X" * 300 + "ENDMARK\n    print('ok')\n```",
            "说明\n\n```python\n" + "X" * 300 + "ENDMARK\n```\n\n后续文字",
            "| A | B |\n| --- | --- |\n| 1 | 2 |\n\n```python\n"
            + "X" * 300 + "ENDMARK\n```",
        ):
            with self.subTest(markdown=markdown[:20]):
                window._dark_mode = False
                window._apply_theme()
                window._new_chat()
                window.chat_input.setText("代码布局")
                window._send_chat()
                window._ai_client.succeeded.emit(markdown)
                QTest.qWait(100)
                bubble = next(
                    item for item in window.chat_history_content.findChildren(MarkdownChatBubble)
                    if item.isVisible()
                )
                local_scroll = bubble.parentWidget().parentWidget()
                self.assertIsInstance(local_scroll, MarkdownBubbleScroll)
                self.assertGreater(local_scroll.horizontalScrollBar().maximum(), 0)
                self.assertFalse(local_scroll.horizontalScrollBar().isVisible())
                bubble.setSelection(1, 1)
                selected_text = bubble.selectedText()
                self.assertTrue(selected_text)
                for dark, width in ((False, 1100), (True, 820)):
                    window._dark_mode = dark
                    window._apply_theme()
                    window.resize(width, 650)
                    QTest.qWait(100)
                    self.assertEqual(bubble.selectedText(), selected_text)
                    document = bubble.findChild(QTextDocument)
                    self.assertIsNotNone(document)
                    code_block = document.find("ENDMARK").block()
                    code_table = document.find("ENDMARK").currentTable()
                    self.assertIsNotNone(code_table)
                    cell_format = code_table.cellAt(0, 0).format().toTableCellFormat()
                    self.assertEqual(cell_format.leftPadding(), cell_format.rightPadding())
                    self.assertEqual(cell_format.topPadding(), cell_format.bottomPadding())
                    self.assertGreaterEqual(cell_format.leftPadding(), 8)
                    block_rect = document.documentLayout().blockBoundingRect(code_block)
                    self.assertLessEqual(block_rect.right(), document.textWidth())
                    label_content_height = (
                        super(MarkdownChatBubble, bubble).heightForWidth(bubble.width())
                        - bubble.height() + bubble.contentsRect().height()
                    )
                    expected_content_height = max(
                        rendered_document_bottom(document), label_content_height,
                    )
                    self.assertLessEqual(
                        bubble.contentsRect().height(), expected_content_height + 4,
                    )
                    self.assertGreaterEqual(
                        bubble.contentsRect().height(), expected_content_height - 4,
                    )
                    local_scroll.horizontalScrollBar().setValue(
                        local_scroll.horizontalScrollBar().maximum(),
                    )
                    self.assertGreaterEqual(
                        local_scroll.viewport().width() + local_scroll.horizontalScrollBar().value(),
                        bubble.contentsRect().left() + block_rect.right(),
                    )
                    QTest.qWait(50)
                    viewport = local_scroll.viewport()
                    position = bubble.mapTo(viewport, QPoint())
                    text_rect = block_rect.translated(
                        position.x() + bubble.contentsRect().left(),
                        position.y() + bubble.contentsRect().top(),
                    )
                    image = viewport.grab().toImage()
                    scale = image.devicePixelRatio()
                    text_pixels = sum(
                        (min(color.red(), color.green(), color.blue()) > 160 if dark
                         else max(color.red(), color.green(), color.blue()) < 110)
                        for x in range(
                            max(0, int((text_rect.right() - 70) * scale)),
                            min(image.width(), int((text_rect.right() - 3) * scale)),
                        )
                        for y in range(
                            max(0, int((text_rect.top() + 2) * scale)),
                            min(image.height(), int((text_rect.bottom() - 2) * scale)),
                        )
                        for color in (image.pixelColor(x, y),)
                    )
                    self.assertGreater(text_pixels, 10)
                    self.assertEqual(window.chat_history_scroll.horizontalScrollBar().maximum(), 0)
                    self.assertFalse(local_scroll.horizontalScrollBar().isVisible())

    def test_short_code_does_not_make_long_prose_scroll(self):
        bubble = MarkdownChatBubble("z" * 300 + "\n\n```python\nprint('ok')\n```")
        self.assertEqual(bubble.minimumWidth(), 0)

    def test_short_code_is_visually_padded_in_both_themes(self):
        window = self.window
        window._show_page(3)
        window._ai_client.auto_reply = False
        window.chat_input.setText("代码")
        window._send_chat()
        window._ai_client.succeeded.emit("```\nMMMMMM\n```")
        QTest.qWait(100)
        bubble = next(
            item for item in window.chat_history_content.findChildren(MarkdownChatBubble)
            if item.isVisible()
        )
        for dark, background, foreground in (
            (False, "#f1f5f6", "#20313a"),
            (True, "#17252c", "#e8f2f5"),
        ):
            with self.subTest(dark=dark):
                window._dark_mode = dark
                window._apply_theme()
                QTest.qWait(50)
                image = bubble.grab().toImage()
                background_points = []
                foreground_points = []
                for x in range(image.width()):
                    for y in range(image.height()):
                        color = image.pixelColor(x, y).name()
                        if color == background:
                            background_points.append((x, y))
                        elif color == foreground:
                            foreground_points.append((x, y))
                self.assertTrue(background_points)
                self.assertTrue(foreground_points)
                bg_left = min(x for x, _ in background_points)
                bg_right = max(x for x, _ in background_points)
                fg_left = min(x for x, _ in foreground_points)
                fg_right = max(x for x, _ in foreground_points)
                left_padding = fg_left - bg_left
                right_padding = bg_right - fg_right
                self.assertGreaterEqual(left_padding, 4)
                self.assertGreaterEqual(right_padding, 4)
                self.assertLessEqual(abs(left_padding - right_padding), 4)

    def test_markdown_links_open_only_valid_http_urls(self):
        bubble = MarkdownChatBubble("[打开文档](https://example.com/docs)")
        bubble.show()
        self.app.processEvents()
        self.assertTrue(
            bubble.textInteractionFlags() & Qt.TextInteractionFlag.LinksAccessibleByMouse
        )
        with patch("floatmate.ui.pages.chat.QDesktopServices.openUrl", return_value=True) as open_url:
            QTest.mouseClick(bubble, Qt.MouseButton.LeftButton, pos=bubble.rect().center())
            open_url.assert_called_once_with(QUrl("https://example.com/docs"))
        with (
            patch("floatmate.ui.pages.chat.QDesktopServices.openUrl") as open_url,
            patch("floatmate.ui.pages.chat.QMessageBox.warning") as warning,
        ):
            bubble.linkActivated.emit("file:///etc/passwd")
            open_url.assert_not_called()
            warning.assert_called_once()
        with (
            patch("floatmate.ui.pages.chat.QDesktopServices.openUrl", return_value=False),
            patch("floatmate.ui.pages.chat.QMessageBox.warning") as warning,
        ):
            bubble.linkActivated.emit("https://example.com/docs")
            warning.assert_called_once()
        bubble.close()

    def test_markdown_text_can_be_selected_and_copied(self):
        window = self.window
        window._show_page(3)
        window._ai_client.auto_reply = False
        window.chat_input.setText("**用户消息**")
        window._send_chat()
        window._ai_client.succeeded.emit("**AI 回复**")
        self.app.processEvents()
        bubble = next(
            item for item in window.chat_history_content.findChildren(MarkdownChatBubble)
            if item.isVisible()
        )
        clipboard = self.app.clipboard()
        original = clipboard.text()
        try:
            bubble.setFocus()
            bubble.setSelection(0, len("AI 回复"))
            QTest.keySequence(bubble, QKeySequence(QKeySequence.StandardKey.Copy))
            self.assertEqual(clipboard.text(), "AI 回复")
        finally:
            clipboard.setText(original)

    def test_markdown_code_theme_updates_preserving_selection(self):
        window = self.window
        window._show_page(3)
        window._ai_client.auto_reply = False
        window.chat_input.setText("代码")
        window._send_chat()
        window._ai_client.succeeded.emit("```python\nprint('hello')\n```")
        self.app.processEvents()
        bubble = next(
            item for item in window.chat_history_content.findChildren(MarkdownChatBubble)
            if item.isVisible()
        )
        self.assertIn("#f1f5f6", bubble.text())
        bubble.setSelection(1, 5)
        selected = bubble.selectedText()
        self.assertTrue(selected)
        window._dark_mode = True
        window._apply_theme()
        self.app.processEvents()
        self.assertIn("#17252c", bubble.text())
        self.assertEqual(bubble.selectedText(), selected)

    def test_user_bubble_background_matches_selected_items_and_is_readable(self):
        window = self.window
        window._show_page(3)
        window.chat_input.setText("颜色测试")
        window._send_chat()
        for dark, background, assistant_background in (
            (False, "#e7f5f7", "#ffffff"),
            (True, "#173746", "#222c32"),
        ):
            with self.subTest(dark=dark):
                window._dark_mode = dark
                window._apply_theme()
                self.app.processEvents()
                bubble = next(
                    label
                    for index in range(window.chat_history_layout.count())
                    if (widget := window.chat_history_layout.itemAt(index).widget()) is not None
                    for label in widget.findChildren(QLabel)
                    if label.objectName() == "chatBubble" and label.text() == "颜色测试"
                )
                image = bubble.grab().toImage()
                self.assertEqual(image.pixelColor(5, image.height() // 2).name(), background)
                assistant = next(
                    label for label in window.chat_history_content.findChildren(QLabel)
                    if isinstance(label, MarkdownChatBubble) and label.toPlainText() == "测试回复"
                )
                image = assistant.grab().toImage()
                self.assertEqual(
                    image.pixelColor(5, image.height() // 2).name(), assistant_background,
                )
                self.assertGreaterEqual(
                    contrast_ratio(
                        bubble.palette().color(QPalette.ColorRole.WindowText),
                        QColor(background),
                    ),
                    4.5,
                )

    def test_chat_titles_are_readable_in_both_themes(self):
        window = self.window
        window._show_page(3)
        window.chat_input.setText("历史标题")
        window._send_chat()
        window._new_chat()
        for dark, background in ((False, "#ffffff"), (True, "#1e262b")):
            window._dark_mode = dark
            window._apply_theme()
            self.app.processEvents()
            self.assertIsNone(window.conversation_list.currentItem())
            self.assertGreaterEqual(
                contrast_ratio(
                    window.conversation_list.palette().color(QPalette.ColorRole.Text),
                    QColor(background),
                ),
                4.5,
            )
        self.assertNotIn(
            "保留最近",
            " ".join(label.text() for label in window.findChildren(QLabel)),
        )

    def test_chat_star_retention_and_delete_confirmation(self):
        window = self.window
        window._show_page(3)
        window.chat_input.setText("收藏的对话")
        window._send_chat()
        starred = window._current_conversation_id
        window.star_chat_button.click()
        self.assertEqual(window.star_chat_button.text(), "保存")
        self.assertTrue(window.star_chat_button.isChecked())
        for index in range(10):
            window._new_chat()
            window.chat_input.setText(f"对话 {index}")
            window._send_chat()
        self.assertEqual(window.conversation_list.count(), 11)
        self.assertIn("对话 0", [row["title"] for row in window.database.conversations()])
        window.conversation_list.setCurrentRow(10)
        self.assertEqual(window._current_conversation_id, starred)

        window.star_chat_button.click()
        self.assertEqual(window._current_conversation_id, starred)
        self.assertFalse(window.database.conversations()[-1]["is_starred"])
        self.assertFalse(window.star_chat_button.isChecked())
        self.assertEqual(len(window.database.conversations()), 11)

        with patch("floatmate.ui.pages.chat.QMessageBox.question", return_value=QMessageBox.StandardButton.No):
            window.delete_chat_button.click()
        self.assertEqual(len(window.database.conversation_messages(starred)), 2)
        with patch("floatmate.ui.pages.chat.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            window.delete_chat_button.click()
        self.assertEqual(window.database.conversation_messages(starred), [])
        self.assertIsNone(window._current_conversation_id)
        self.assertFalse(window.delete_chat_button.isEnabled())

    def test_full_history_blocks_new_chats_without_deleting_anything(self):
        window = self.window
        window._show_page(3)
        for index in range(10):
            window._new_chat()
            window.chat_input.setText(f"对话 {index}")
            window._send_chat()
        existing_ids = [row["id"] for row in window.database.conversations()]
        selected = window._current_conversation_id
        requests = len(window._ai_client.requests)
        with patch("floatmate.ui.pages.chat.QMessageBox.information") as info:
            window.new_chat_button.click()
            self.assertEqual(window._current_conversation_id, selected)
            window._show_page(0)
            window.quick_chat_input.setText("保留首页草稿")
            window.quick_chat_button.click()
            self.assertEqual(window.quick_chat_input.text(), "保留首页草稿")
            self.assertEqual(window.pages.currentIndex(), 0)
            self.assertEqual(info.call_count, 2)
        self.assertEqual(len(window._ai_client.requests), requests)
        self.assertEqual([row["id"] for row in window.database.conversations()], existing_ids)

        window._show_page(3)
        window.chat_input.setText("继续已有对话")
        window._send_chat()
        self.assertEqual(window._current_conversation_id, selected)
        self.assertEqual(len(window.database.conversation_messages(selected)), 4)
        window.star_chat_button.click()
        window.new_chat_button.click()
        self.assertIsNone(window._current_conversation_id)
        window.chat_input.setText("新对话")
        window._send_chat()
        self.assertEqual(window.conversation_list.count(), 11)
        self.assertTrue(set(existing_ids).issubset({row["id"] for row in window.database.conversations()}))
        with patch(
            "floatmate.ui.pages.chat.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            window.delete_chat_button.click()
        window.new_chat_button.click()
        self.assertIsNone(window._current_conversation_id)
        window.chat_input.setText("删除后新建")
        window._send_chat()
        self.assertEqual(len(window.database.conversations()), 11)

    def test_full_history_blocks_an_existing_new_chat_draft(self):
        window = self.window
        window._show_page(3)
        window._new_chat()
        window.chat_input.setText("保留草稿")
        for index in range(10):
            window.database.create_conversation_with_exchange(str(index), "回复")
        with patch("floatmate.ui.pages.chat.QMessageBox.information") as info:
            window._send_chat()
        info.assert_called_once()
        self.assertEqual(window.chat_input.text(), "保留草稿")
        self.assertEqual(window._ai_client.requests, [])
        self.assertEqual(len(window.database.conversations()), 10)

    def test_limit_reached_while_waiting_preserves_draft_and_reply(self):
        window = self.window
        window._show_page(3)
        window._ai_client.auto_reply = False
        window.chat_input.setText("请求中的消息")
        window._send_chat()
        for index in range(10):
            window.database.create_conversation_with_exchange(str(index), "回复")
        with (
            patch("floatmate.ui.pages.chat.QMessageBox.exec", return_value=QMessageBox.StandardButton.Ok) as dialog,
            patch("floatmate.ui.pages.chat.QMessageBox.setDetailedText") as details,
        ):
            window._ai_client.succeeded.emit("AI 返回内容")
        dialog.assert_called_once()
        details.assert_called_once_with("AI 返回内容")
        self.assertEqual(window.chat_input.text(), "请求中的消息")
        self.assertFalse(window._chat_busy)
        self.assertEqual(len(window.database.conversations()), 10)


if __name__ == "__main__":
    unittest.main()
