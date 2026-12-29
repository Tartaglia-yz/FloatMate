import os
import sqlite3
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QKeySequence, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QLabel, QMessageBox, QPushButton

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

class UIConsistencyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")

    def setUp(self):
        self.database_patch = patch("floatmate.ui.window.Database", FakeDatabase)
        self.settings_patch = patch("floatmate.ui.window.QSettings")
        self.database_patch.start()
        settings = self.settings_patch.start()
        settings.return_value.value.return_value = False
        self.window = FloatMateWindow()
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        self.window.close()
        self.settings_patch.stop()
        self.database_patch.stop()
        self.app.processEvents()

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

        window.quick_chat_input.setText("从首页继续")
        window._send_quick_chat()
        self.assertEqual(window.pages.currentIndex(), 3)
        self.assertEqual(len(window.database.conversation_messages(first)), 6)
        self.assertEqual(len(window.database.conversation_messages(second)), 2)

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
        ]
        self.assertEqual(len(bubbles), 2)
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
