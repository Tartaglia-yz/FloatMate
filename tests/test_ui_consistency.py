import os
import sqlite3
import unittest
from datetime import datetime
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QDateTime, QObject, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractSlider, QApplication, QCheckBox, QDateTimeEdit, QDialog, QLabel, QLineEdit,
    QMessageBox, QPushButton,
)

from floatmate.database import Database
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


class FakeDatabase(Database):
    def __init__(self) -> None:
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

    def __init__(self, parent):
        super().__init__(parent)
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
        with (
            patch("floatmate.ui.pages.todos.QInputDialog.getText", return_value=("", True)) as get_text,
            patch("floatmate.ui.pages.todos.QMessageBox.information") as information,
        ):
            self.window._edit_todo(1, "待办")

        get_text.assert_called_once_with(self.window, "编辑待办", "待办内容：", text="待办")
        information.assert_called_once_with(self.window, "需要填写内容", "请先输入待办内容。")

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

    def test_chat_message_text_can_be_selected_and_copied(self):
        window = self.window
        window._show_page(3)
        window.chat_input.setText("测试消息")
        window._send_chat()
        self.app.processEvents()
        bubbles = [
            label
            for index in range(window.chat_history_layout.count())
            if (widget := window.chat_history_layout.itemAt(index).widget()) is not None
            for label in widget.findChildren(QLabel)
            if label.objectName() == "chatBubble"
        ]
        self.assertEqual(len(bubbles), 2)
        user_bubble, assistant_bubble = bubbles
        self.assertEqual(user_bubble.property("chatRole"), "user")
        self.assertEqual(assistant_bubble.property("chatRole"), "assistant")
        clipboard = self.app.clipboard()
        original_text = clipboard.text()
        try:
            for bubble in bubbles:
                with self.subTest(message=bubble.text()):
                    flags = bubble.textInteractionFlags()
                    self.assertTrue(flags & Qt.TextInteractionFlag.TextSelectableByMouse)
                    self.assertTrue(flags & Qt.TextInteractionFlag.TextSelectableByKeyboard)
                    bubble.setFocus()
                    bubble.setSelection(0, len(bubble.text()))
                    QTest.keySequence(bubble, QKeySequence(QKeySequence.StandardKey.Copy))
                    self.assertEqual(clipboard.text(), bubble.text())
        finally:
            clipboard.setText(original_text)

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
                    if label.objectName() == "chatBubble" and label.text() == "测试回复"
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
        for index in range(11):
            window._new_chat()
            window.chat_input.setText(f"对话 {index}")
            window._send_chat()
        self.assertEqual(window.conversation_list.count(), 11)
        self.assertNotIn("对话 0", [row["title"] for row in window.database.conversations()])
        window.conversation_list.setCurrentRow(10)
        self.assertEqual(window._current_conversation_id, starred)

        with patch("floatmate.ui.pages.chat.QMessageBox.question", return_value=QMessageBox.StandardButton.No):
            window.star_chat_button.click()
        self.assertEqual(window._current_conversation_id, starred)
        self.assertTrue(window.database.conversations()[-1]["is_starred"])
        self.assertTrue(window.star_chat_button.isChecked())

        with patch("floatmate.ui.pages.chat.QMessageBox.question", return_value=QMessageBox.StandardButton.No):
            window.delete_chat_button.click()
        self.assertEqual(len(window.database.conversation_messages(starred)), 2)
        with patch("floatmate.ui.pages.chat.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            window.delete_chat_button.click()
        self.assertEqual(window.database.conversation_messages(starred), [])
        self.assertIsNone(window._current_conversation_id)
        self.assertFalse(window.delete_chat_button.isEnabled())

    def test_unstar_warns_before_evicting_another_conversation(self):
        window = self.window
        window._show_page(3)
        for index in range(10):
            window._new_chat()
            window.chat_input.setText(f"对话 {index}")
            window._send_chat()
        oldest = window.database.conversations()[-1]["id"]
        window.star_chat_button.click()
        window._new_chat()
        window.chat_input.setText("最新对话")
        window._send_chat()
        window.conversation_list.setCurrentRow(1)
        with patch(
            "floatmate.ui.pages.chat.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ) as question:
            window.star_chat_button.click()
        self.assertIn("最早的未保存对话", question.call_args.args[2])
        self.assertEqual(window.database.conversation_messages(oldest), [])
        self.assertEqual(window.conversation_list.count(), 10)
        self.assertEqual(window.star_chat_button.text(), "保存")
        self.assertFalse(window.star_chat_button.isChecked())


if __name__ == "__main__":
    unittest.main()
