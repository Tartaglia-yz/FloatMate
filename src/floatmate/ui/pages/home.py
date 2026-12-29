from typing import Protocol, cast

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from floatmate.ui.widgets import make_button, make_card, make_label


class _HomePageHost(Protocol):
    _dark_mode: bool
    _focus_timer: QTimer
    status_label: QLabel

    def _show_page(self, index: int) -> None: ...

    def _send_quick_chat(self) -> None: ...


class HomePageMixin:
    def _home_page_host(self) -> _HomePageHost:
        return cast(_HomePageHost, self)

    def _build_home_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        welcome_row = QHBoxLayout()
        welcome_copy = QVBoxLayout()
        welcome_copy.setSpacing(3)
        welcome_copy.addWidget(
            make_label("今天，也为自己留一点专注时间", "pageTitle")
        )
        welcome_copy.addWidget(
            make_label("把重要的事安排好，也给专注留出空间。", "pageSubtitle")
        )
        welcome_row.addLayout(welcome_copy)
        welcome_row.addStretch()
        layout.addLayout(welcome_row)

        card_row = QHBoxLayout()
        card_row.setSpacing(14)
        card_row.addWidget(self._build_focus_card(), 1)
        card_row.addWidget(self._build_todo_summary_card(), 1)
        card_row.addWidget(self._build_event_summary_card(), 1)
        layout.addLayout(card_row)

        lower = QHBoxLayout()
        lower.setSpacing(14)
        lower.addWidget(self._build_agenda_preview(), 3)
        lower.addWidget(self._build_quick_chat_card(), 2)
        layout.addLayout(lower, 1)
        return page

    def _build_focus_card(self) -> QFrame:
        card = make_card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)
        top = QHBoxLayout()
        top.addWidget(make_label("◷  专注计时", "sectionTitle"))
        top.addStretch()
        top.addWidget(make_label("番茄钟", "subtle"))
        layout.addLayout(top)
        self.focus_display = make_label("25:00", "metric")
        self.focus_display.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.focus_display, 1)
        self.focus_progress = make_label("专注 · 第 1 轮", "subtle")
        self.focus_progress.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.focus_progress)
        actions = QHBoxLayout()
        actions.addStretch()
        self.focus_button = make_button("开始专注", primary=True)
        self.focus_button.clicked.connect(self._toggle_focus)
        actions.addWidget(self.focus_button)
        reset = make_button("重置")
        reset.clicked.connect(self._reset_focus)
        actions.addWidget(reset)
        actions.addStretch()
        layout.addLayout(actions)
        return card

    def _build_todo_summary_card(self) -> QFrame:
        card = make_card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.addWidget(make_label("☑  今日待办", "sectionTitle"))
        self.todo_metric = make_label("0 / 0", "metric")
        layout.addWidget(self.todo_metric, 1)
        self.todo_summary_progress = QProgressBar()
        self.todo_summary_progress.setTextVisible(False)
        self.todo_summary_progress.setFixedHeight(6)
        self.todo_summary_progress.setRange(0, 100)
        layout.addWidget(self.todo_summary_progress)
        self.todo_summary_hint = make_label("已完成事项", "subtle")
        layout.addWidget(self.todo_summary_hint)
        button = make_button("查看待办")
        button.clicked.connect(lambda: self._home_page_host()._show_page(1))
        layout.addWidget(button)
        return card

    def _build_event_summary_card(self) -> QFrame:
        card = make_card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)
        layout.addWidget(make_label("▦  下一日程", "sectionTitle"))
        self.next_event_title = make_label("暂无日程", "metric")
        self.next_event_title.setTextFormat(Qt.TextFormat.PlainText)
        self.next_event_title.setWordWrap(True)
        self.next_event_title.setStyleSheet("font-size: 19px; font-weight: 700;")
        layout.addWidget(self.next_event_title, 1)
        self.next_event_time = make_label("添加一个提醒，让安排更清晰", "subtle")
        self.next_event_time.setWordWrap(True)
        layout.addWidget(self.next_event_time)
        button = make_button("打开日程")
        button.clicked.connect(lambda: self._home_page_host()._show_page(2))
        layout.addWidget(button)
        return card

    def _build_agenda_preview(self) -> QFrame:
        card = make_card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        heading = QHBoxLayout()
        heading.addWidget(make_label("接下来", "sectionTitle"))
        heading.addStretch()
        view_all = make_button("全部日程  ›")
        view_all.clicked.connect(lambda: self._home_page_host()._show_page(2))
        heading.addWidget(view_all)
        layout.addLayout(heading)
        self.agenda_preview_list = QVBoxLayout()
        self.agenda_preview_list.setSpacing(8)
        layout.addLayout(self.agenda_preview_list, 1)
        return card

    def _build_quick_chat_card(self) -> QFrame:
        card = make_card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)
        self.quick_chat_title = make_label("", "assistantTitle")
        self._update_quick_chat_title()
        layout.addWidget(self.quick_chat_title)
        layout.addWidget(
            make_label("记录想法、拆解任务，或问问今天先做什么。", "subtle")
        )
        self.quick_chat_input = QLineEdit()
        self.quick_chat_input.setPlaceholderText("输入一句话开始对话…")
        self.quick_chat_input.setMinimumHeight(42)
        self.quick_chat_input.returnPressed.connect(
            self._home_page_host()._send_quick_chat
        )
        layout.addWidget(self.quick_chat_input)
        self.quick_chat_button = make_button("开始对话", primary=True)
        self.quick_chat_button.clicked.connect(self._home_page_host()._send_quick_chat)
        layout.addWidget(self.quick_chat_button)
        layout.addWidget(make_label("模型功能由 BOCAI 提供支持", "hint"))
        return card

    def _update_quick_chat_title(self) -> None:
        sparkle_color = "#b99adf" if self._home_page_host()._dark_mode else "#6941A5"
        self.quick_chat_title.setText(
            f'<span style="color:{sparkle_color}">✦</span>'
            "&nbsp;&nbsp;随时聊两句"
        )

    def _toggle_focus(self) -> None:
        focus_timer = self._home_page_host()._focus_timer
        if focus_timer.isActive():
            focus_timer.stop()
            self.focus_button.setText("继续专注")
            self.focus_progress.setText("已暂停 · 休息一下也可以")
        else:
            if self._remaining_seconds == 0:
                self._reset_focus()
            focus_timer.start(1000)
            self.focus_button.setText("暂停")
            self.focus_progress.setText("专注 · 第 1 轮")

    def _tick_focus(self) -> None:
        self._remaining_seconds = max(0, self._remaining_seconds - 1)
        minutes, seconds = divmod(self._remaining_seconds, 60)
        self.focus_display.setText(f"{minutes:02d}:{seconds:02d}")
        if self._remaining_seconds == 0:
            self._home_page_host()._focus_timer.stop()
            self.focus_button.setText("开始下一轮")
            self.focus_progress.setText("本轮完成，起来活动一下吧")
            self._home_page_host().status_label.setText("专注时间到啦")

    def _reset_focus(self) -> None:
        self._home_page_host()._focus_timer.stop()
        self._remaining_seconds = 25 * 60
        self.focus_display.setText("25:00")
        self.focus_button.setText("开始专注")
        self.focus_progress.setText("专注 · 第 1 轮")
