import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QPushButton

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


class FakeDatabase:
    def __init__(self) -> None:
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

    def messages(self):
        return []

    def close(self):
        pass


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


if __name__ == "__main__":
    unittest.main()
