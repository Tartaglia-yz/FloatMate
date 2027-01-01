from datetime import date, datetime
import sqlite3
from typing import cast

from PySide6.QtCore import QElapsedTimer, QSize, QSettings, QTimer, Qt
from PySide6.QtGui import (
    QColor,
    QCloseEvent,
    QFont,
    QFontMetrics,
    QIcon,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QFrame,
    QDialog,
    QHBoxLayout,
    QPushButton,
    QStackedWidget,
    QSpacerItem,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from floatmate.database import Database
from floatmate.ui.pages.chat import ChatPageMixin
from floatmate.ui.pages.home import HomePageMixin
from floatmate.ui.pages.schedule import SchedulePageMixin
from floatmate.ui.pages.todos import TodoPageMixin
from floatmate.ui.styles import APP_STYLE, DARK_OVERRIDES
from floatmate.ui.widgets import make_label


NAV_ITEMS = [
    ("home", "首页"),
    ("todos", "待办"),
    ("schedule", "日程"),
    ("assistant", "AI 助手"),
]


class ScheduleMarquee(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._text = ""
        self._phase = 0.0
        self._dark_mode = False
        self._elapsed = QElapsedTimer()
        font = self.font()
        font.setWeight(QFont.Weight.DemiBold)
        self.setFont(font)
        self.setMinimumWidth(80)
        self.setFixedHeight(30)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._advance)

    def setText(self, text: str) -> None:
        if text == self._text:
            return
        self._text = text
        text_width = QFontMetrics(self.font()).horizontalAdvance(self._text)
        self._phase = float(self.width()) if text_width > self.width() else 0.0
        self.update()

    def setDarkMode(self, dark_mode: bool) -> None:
        self._dark_mode = dark_mode
        self.update()

    def start(self) -> None:
        text_width = QFontMetrics(self.font()).horizontalAdvance(self._text)
        self._phase = float(self.width()) if text_width > self.width() else 0.0
        self._elapsed.start()
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def _advance(self) -> None:
        elapsed_ms = self._elapsed.restart()
        if not self._text or elapsed_ms <= 0:
            return
        text_width = QFontMetrics(self.font()).horizontalAdvance(self._text)
        if text_width <= self.width():
            self._phase = 0.0
            return
        cycle_width = text_width + 48
        self._phase = (self._phase + elapsed_ms * 0.024) % cycle_width
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setClipRect(self.rect())
        painter.setPen(QColor("#e1e9ed" if self._dark_mode else "#20313a"))
        font = painter.font()
        metrics = QFontMetrics(font)
        baseline = (self.height() - metrics.height()) // 2 + metrics.ascent()
        text_width = metrics.horizontalAdvance(self._text)
        if text_width <= self.width():
            painter.drawText(0, baseline, self._text)
            return
        cycle_width = text_width + 48
        x = round(self.width() - self._phase)
        painter.drawText(x - cycle_width, baseline, self._text)
        painter.drawText(x, baseline, self._text)
        painter.drawText(round(x + cycle_width), baseline, self._text)


def _navigation_icon(name: str, color: str) -> QIcon:
    pixmap = QPixmap(48, 48)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(
        QPen(
            QColor(color),
            3.5,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
    )

    if name == "home":
        path = QPainterPath()
        path.moveTo(7, 22)
        path.lineTo(24, 8)
        path.lineTo(41, 22)
        path.moveTo(12, 20)
        path.lineTo(12, 39)
        path.lineTo(36, 39)
        path.lineTo(36, 20)
        path.moveTo(21, 39)
        path.lineTo(21, 27)
        path.lineTo(28, 27)
        path.lineTo(28, 39)
        painter.drawPath(path)
    elif name == "todos":
        painter.drawRoundedRect(8, 7, 32, 34, 7, 7)
        path = QPainterPath()
        path.moveTo(15, 18)
        path.lineTo(19, 22)
        path.lineTo(25, 15)
        path.moveTo(29, 19)
        path.lineTo(35, 19)
        path.moveTo(15, 31)
        path.lineTo(35, 31)
        painter.drawPath(path)
    elif name == "schedule":
        painter.drawRoundedRect(7, 10, 34, 30, 6, 6)
        path = QPainterPath()
        path.moveTo(7, 19)
        path.lineTo(41, 19)
        path.moveTo(16, 6)
        path.lineTo(16, 14)
        path.moveTo(32, 6)
        path.lineTo(32, 14)
        painter.drawPath(path)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        painter.drawRoundedRect(15, 24, 5, 5, 1, 1)
        painter.drawRoundedRect(25, 24, 5, 5, 1, 1)
    else:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        sparkle = QPainterPath()
        sparkle.moveTo(24, 5)
        sparkle.cubicTo(26, 17, 30, 21, 43, 24)
        sparkle.cubicTo(30, 27, 26, 31, 24, 43)
        sparkle.cubicTo(22, 31, 18, 27, 5, 24)
        sparkle.cubicTo(18, 21, 22, 17, 24, 5)
        painter.drawPath(sparkle)
        small = QPainterPath()
        small.moveTo(40, 5)
        small.cubicTo(41, 10, 42, 11, 47, 12)
        small.cubicTo(42, 13, 41, 14, 40, 19)
        small.cubicTo(39, 14, 38, 13, 33, 12)
        small.cubicTo(38, 11, 39, 10, 40, 5)
        painter.drawPath(small)

    painter.end()
    return QIcon(pixmap)


class FloatMateWindow(
    QWidget,
    HomePageMixin,
    TodoPageMixin,
    SchedulePageMixin,
    ChatPageMixin,
):
    def __init__(self) -> None:
        super().__init__()
        self.database = Database()
        now = datetime.now()
        self.database.discard_missed_reminders(now)
        self._reminder_dialog: QDialog | None = None
        self._reminder_event: sqlite3.Row
        self._drag_offset = None
        self._collapsed = False
        self._dark_mode = cast(
            bool,
            QSettings("FloatMate", "FloatMate").value(
                "appearance/darkMode", False, type=bool
            ),
        )
        self._remaining_seconds = 25 * 60
        self._focus_timer = QTimer(self)
        self._focus_timer.timeout.connect(self._tick_focus)
        self._build_ui()
        self._schedule_refresh_timer = QTimer(self)
        self._schedule_refresh_timer.setInterval(60_000)
        self._schedule_refresh_timer.timeout.connect(self._refresh_visible_schedule)
        self._schedule_refresh_timer.start()
        self._reminder_timer = QTimer(self)
        self._reminder_timer.setInterval(1000)
        self._reminder_timer.timeout.connect(self._check_schedule_reminders)
        self._reminder_timer.start()
        self._apply_theme()
        self._place_window()

    def _build_ui(self) -> None:
        self.setWindowTitle("FloatMate")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumSize(820, 560)
        self.root = QWidget()
        self.root.setObjectName("root")
        self.root.setProperty("collapsed", False)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.root)

        self.root_layout = QVBoxLayout(self.root)
        self.root_layout.setContentsMargins(0, 0, 0, 0)
        self.root_layout.setSpacing(0)
        self.header = self._build_header()
        self.header.setProperty("collapsed", False)
        self.root_layout.addWidget(self.header)

        self.content = QWidget()
        content_layout = QVBoxLayout(self.content)
        content_layout.setContentsMargins(24, 18, 24, 22)
        content_layout.setSpacing(16)
        self.nav_row = QHBoxLayout()
        self.nav_row.setSpacing(7)
        self.nav_buttons: list[QPushButton] = []
        for index, (icon, title) in enumerate(NAV_ITEMS):
            button = QPushButton(title)
            button.setObjectName("nav")
            button.setCheckable(True)
            button.setIconSize(QSize(19, 19))
            button.clicked.connect(
                lambda checked=False, page_index=index: self._show_page(page_index)
            )
            self.nav_buttons.append(button)
            self.nav_row.addWidget(button)
        self.nav_row.addStretch()
        self.date_label = make_label(
            date.today().strftime("%Y年%m月%d日"), "dateBadge"
        )
        self.nav_row.addWidget(self.date_label)
        content_layout.addLayout(self.nav_row)

        self.pages = QStackedWidget()
        self.pages.addWidget(self._build_home_page())
        self.pages.addWidget(self._build_todo_page())
        self.pages.addWidget(self._build_calendar_page())
        self.pages.addWidget(self._build_chat_page())
        content_layout.addWidget(self.pages, 1)
        self.root_layout.addWidget(self.content, 1)
        self._show_page(0)

    def _build_header(self) -> QFrame:
        header = QFrame()
        header.setObjectName("topbar")
        header.setFixedHeight(58)
        row = QHBoxLayout(header)
        self.header_layout = row
        row.setContentsMargins(20, 0, 14, 0)
        row.setSpacing(10)
        row.addWidget(make_label("●", "accent"))
        self.brand_label = make_label("FloatMate", "brand")
        row.addWidget(self.brand_label)
        self.capsule_schedule = ScheduleMarquee()
        self.capsule_schedule.hide()
        row.addWidget(self.capsule_schedule)
        self.tagline_label = make_label("轻巧 · 专注 · 随手记", "subtle")
        row.addWidget(self.tagline_label)
        self.header_spacer = QSpacerItem(
            0, 0, QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum
        )
        row.addItem(self.header_spacer)
        self.status_label = make_label("SQLite数据已保存", "subtle")
        row.addWidget(self.status_label)
        self.theme_button = QPushButton("☾")
        self.theme_button.setObjectName("theme")
        self.theme_button.setToolTip("切换到深色模式")
        self.theme_button.clicked.connect(self._toggle_theme)
        row.addWidget(self.theme_button)
        self.collapse_button = QPushButton("—")
        self.collapse_button.setFixedSize(34, 34)
        self.collapse_button.setToolTip("折叠到桌面顶部")
        self.collapse_button.clicked.connect(self._collapse)
        row.addWidget(self.collapse_button)
        return header

    def _apply_theme(self) -> None:
        self.setStyleSheet(APP_STYLE + (DARK_OVERRIDES if self._dark_mode else ""))
        self._update_chat_bubble_theme()
        self.theme_button.setText("☀" if self._dark_mode else "☾")
        self.theme_button.setToolTip(
            "切换到浅色模式" if self._dark_mode else "切换到深色模式"
        )
        self._refresh_navigation_icons()
        self._update_quick_chat_title()
        self.capsule_schedule.setDarkMode(bool(self._dark_mode))
        self.todo_completion_ring.dark_mode = bool(self._dark_mode)
        self.todo_completion_ring.update()
        self._refresh_calendar_marks()

    def _refresh_navigation_icons(self) -> None:
        inactive_color = "#9eacb3" if self._dark_mode else "#71828a"
        active_color = "#75d2f5" if self._dark_mode else "#087d91"
        for index, (name, _) in enumerate(NAV_ITEMS):
            color = active_color if index == self.pages.currentIndex() else inactive_color
            self.nav_buttons[index].setIcon(_navigation_icon(name, color))

    def _toggle_theme(self) -> None:
        self._dark_mode = not self._dark_mode
        QSettings("FloatMate", "FloatMate").setValue(
            "appearance/darkMode", self._dark_mode
        )
        self._apply_theme()

    def _show_page(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        for button_index, button in enumerate(self.nav_buttons):
            button.setChecked(button_index == index)
        self._refresh_navigation_icons()
        if index == 0:
            self._refresh_home_schedule()
        elif index == 1:
            self._refresh_todos()
        elif index == 2:
            self._refresh_events()
        elif index == 3:
            self._refresh_chat()
            if not self._chat_page_opened:
                self._chat_page_opened = True
                self._queue_chat_scroll(None)

    def _place_window(self) -> None:
        screen = self.screen().availableGeometry()
        self.resize(960, 650)
        self.move(
            screen.x() + (screen.width() - self.width()) // 2,
            screen.y() + 26,
        )

    def _collapse(self) -> None:
        if self._collapsed:
            return
        self._collapsed = True
        self.content.hide()
        self.header_layout.removeItem(self.header_spacer)
        self.brand_label.hide()
        self.capsule_schedule.show()
        self._refresh_capsule_schedule()
        self.tagline_label.hide()
        self.status_label.hide()
        self.theme_button.hide()
        self.collapse_button.setText("⌃")
        self.collapse_button.setToolTip("展开 FloatMate")
        self.collapse_button.clicked.disconnect()
        self.collapse_button.clicked.connect(self._expand)
        self.header.setFixedHeight(48)
        self.header.setProperty("collapsed", True)
        self.setMinimumSize(180, 48)
        self.resize(280, 48)
        screen = self.screen().availableGeometry()
        self.move(
            screen.x() + (screen.width() - self.width()) // 2,
            screen.y() + 8,
        )
        self.root.setProperty("collapsed", True)
        self.style().unpolish(self.header)
        self.style().polish(self.header)
        self.style().unpolish(self.root)
        self.style().polish(self.root)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.show()
        self.capsule_schedule.start()

    def _expand(self) -> None:
        if not self._collapsed:
            return
        self._collapsed = False
        self.capsule_schedule.stop()
        self.capsule_schedule.hide()
        self.brand_label.show()
        self.header_layout.insertItem(
            self.header_layout.indexOf(self.status_label), self.header_spacer
        )
        self.root.setProperty("collapsed", False)
        self.header.setProperty("collapsed", False)
        self.style().unpolish(self.header)
        self.style().polish(self.header)
        self.style().unpolish(self.root)
        self.style().polish(self.root)
        self.setMinimumSize(820, 560)
        self.header.setFixedHeight(58)
        self.content.show()
        self.tagline_label.show()
        self.status_label.show()
        self.theme_button.show()
        self.collapse_button.setText("—")
        self.collapse_button.setToolTip("折叠到桌面顶部")
        self.collapse_button.clicked.disconnect()
        self.collapse_button.clicked.connect(self._collapse)
        self.resize(960, 650)
        screen = self.screen().availableGeometry()
        self.move(
            screen.x() + (screen.width() - self.width()) // 2,
            screen.y() + 26,
        )
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, False)
        self.show()
        if self.pages.currentIndex() == 0:
            self._refresh_home_schedule()

    def _refresh_visible_schedule(self) -> None:
        if self._collapsed:
            self._refresh_capsule_schedule()
        elif self.pages.currentIndex() == 0:
            self._refresh_home_schedule()

    def _refresh_capsule_schedule(self) -> None:
        upcoming = self._upcoming_events(
            self.database.upcoming_events(datetime.now())
        )
        if not upcoming:
            self.capsule_schedule.setText("暂无即将开始的日程")
            return

        next_event = upcoming[0]
        event_time = datetime.fromisoformat(next_event["starts_at"])
        self.capsule_schedule.setText(
            f"{event_time.strftime('%m月%d日 %H:%M')} · {next_event['title']}"
        )

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = (
                event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            )
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        self._schedule_refresh_timer.stop()
        self._reminder_timer.stop()
        if self._reminder_dialog is not None:
            self._reminder_dialog.finished.disconnect()
            self._reminder_dialog.close()
            self._reminder_dialog = None
        self._ai_client.cancel()
        self.database.close()
        event.accept()
