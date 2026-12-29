from datetime import datetime, timezone
from typing import Callable, NamedTuple, cast

from PySide6.QtCore import QModelIndex, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from floatmate.ai import AIClient
from floatmate.database import Database
from floatmate.ui.widgets import make_button, make_card, make_label


class ChatMessage(NamedTuple):
    role: str
    content: str
    local_time: str | None
    thinking: bool = False


class ConversationItemDelegate(QStyledItemDelegate):
    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        size = super().sizeHint(option, index)
        # Let the view constrain item width to its viewport before eliding text.
        size.setWidth(0)
        return size


def _chat_navigation_arrow(*, up: bool, dark: bool) -> QIcon:
    icon = QIcon()
    for mode, color in (
        (QIcon.Mode.Normal, "#adbbc2" if dark else "#607981"),
        (QIcon.Mode.Disabled, "#52616a" if dark else "#bdcbd0"),
    ):
        pixmap = QPixmap(16, 16)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(color))
        pen.setWidthF(1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawLine(3, 10, 8, 5)
        painter.drawLine(8, 5, 13, 10)
        painter.end()
        if not up:
            pixmap = QPixmap.fromImage(pixmap.toImage().mirrored(False, True))
        icon.addPixmap(pixmap, mode)
    return icon


class ChatPageMixin:
    database: Database
    _dark_mode: bool
    quick_chat_input: QLineEdit
    quick_chat_button: QPushButton
    _show_page: Callable[[int], None]

    def _build_chat_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        header = QHBoxLayout()
        header.addWidget(make_label("FloatMate 对话", "sectionTitle"))
        header.addStretch()
        self.chat_status = make_label("消息将发送至 BOCAI 接口", "subtle")
        header.addWidget(self.chat_status)
        layout.addLayout(header)

        body = QHBoxLayout()
        body.setSpacing(12)
        sidebar = make_card()
        sidebar.setFixedWidth(210)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(12, 14, 12, 14)
        sidebar_layout.addWidget(make_label("历史对话", "sectionTitle"))
        self.new_chat_button = make_button("＋ 新对话", primary=True)
        self.new_chat_button.clicked.connect(self._new_chat)
        sidebar_layout.addWidget(self.new_chat_button)
        self.conversation_list = QListWidget()
        self.conversation_list.setObjectName("conversationList")
        self.conversation_list.setAccessibleName("历史对话")
        self.conversation_list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.conversation_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.conversation_list.setItemDelegate(ConversationItemDelegate(self.conversation_list))
        self.conversation_list.currentItemChanged.connect(self._select_conversation)
        sidebar_layout.addWidget(self.conversation_list, 1)
        body.addWidget(sidebar)

        chat_card = make_card()
        chat_layout = QVBoxLayout(chat_card)
        chat_layout.setContentsMargins(16, 14, 16, 14)
        chat_header = QHBoxLayout()
        self.chat_title = make_label("新对话", "sectionTitle")
        self.chat_title.setTextFormat(Qt.TextFormat.PlainText)
        chat_header.addWidget(self.chat_title, 1)
        self.star_chat_button = make_button("保存")
        self.star_chat_button.setObjectName("saveConversation")
        self.star_chat_button.setCheckable(True)
        self.star_chat_button.clicked.connect(self._toggle_conversation_star)
        chat_header.addWidget(self.star_chat_button)
        self.delete_chat_button = make_button("删除")
        self.delete_chat_button.clicked.connect(self._delete_conversation)
        chat_header.addWidget(self.delete_chat_button)
        chat_layout.addLayout(chat_header)
        self.chat_history_scroll = QScrollArea()
        self.chat_history_scroll.setWidgetResizable(True)
        self.chat_history_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.chat_history_scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.chat_history_scroll.setObjectName("chatHistory")
        self.chat_history_scroll.viewport().setObjectName("chatHistoryViewport")
        self.chat_history_content = QWidget()
        self.chat_history_content.setObjectName("chatHistoryContent")
        self.chat_history_layout = QVBoxLayout(self.chat_history_content)
        self.chat_history_layout.setContentsMargins(6, 8, 6, 8)
        self.chat_history_layout.setSpacing(10)
        self.chat_history_scroll.setWidget(self.chat_history_content)
        self._chat_scroll_pending = False
        self._chat_scroll_target: int | None = None
        self._chat_scroll_anchor: QWidget | None = None
        self._chat_scroll_timer = QTimer(cast(QWidget, self))
        self._chat_scroll_timer.setSingleShot(True)
        self._chat_scroll_timer.setInterval(100)
        self._chat_scroll_timer.timeout.connect(self._finish_chat_scroll)
        self.chat_history_scroll.verticalScrollBar().rangeChanged.connect(
            self._chat_scroll_range_changed
        )
        self.chat_history_scroll.verticalScrollBar().actionTriggered.connect(
            self._cancel_chat_scroll
        )
        self.chat_history_scroll.verticalScrollBar().sliderPressed.connect(
            self._cancel_chat_scroll
        )
        self.chat_history_scroll.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        history_row = QHBoxLayout()
        history_row.setSpacing(2)
        history_row.addWidget(self.chat_history_scroll, 1)
        self.chat_navigation = QWidget()
        self.chat_navigation.setObjectName("chatNavigation")
        self.chat_navigation.setFixedWidth(28)
        navigation_layout = QVBoxLayout(self.chat_navigation)
        navigation_layout.setContentsMargins(0, 0, 0, 0)
        navigation_layout.setSpacing(0)
        self.chat_nav_up = QPushButton()
        self.chat_nav_up.setObjectName("chatNavArrow")
        self.chat_nav_up.setIconSize(QSize(16, 16))
        self.chat_nav_up.setAccessibleName("向上查看更多消息导航")
        self.chat_nav_up.setFixedHeight(18)
        navigation_layout.addWidget(self.chat_nav_up)
        self.chat_nav_scroll = QScrollArea()
        self.chat_nav_scroll.setObjectName("chatNavScroll")
        self.chat_nav_scroll.setWidgetResizable(True)
        self.chat_nav_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.chat_nav_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.chat_nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.chat_nav_scroll.setToolTip("滚动查看更多消息导航")
        self.chat_nav_scroll.viewport().setObjectName("chatNavViewport")
        nav_content = QWidget()
        nav_content.setObjectName("chatNavContent")
        self.chat_nav_layout = QVBoxLayout(nav_content)
        self.chat_nav_layout.setContentsMargins(0, 0, 0, 0)
        self.chat_nav_layout.setSpacing(6)
        self.chat_nav_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.chat_nav_scroll.setWidget(nav_content)
        self._chat_nav_group = QButtonGroup(self.chat_navigation)
        self._chat_selected_marker: int | None = None
        navigation_layout.addWidget(self.chat_nav_scroll, 1)
        self.chat_nav_down = QPushButton()
        self.chat_nav_down.setObjectName("chatNavArrow")
        self.chat_nav_down.setIconSize(QSize(16, 16))
        self.chat_nav_down.setAccessibleName("向下查看更多消息导航")
        self.chat_nav_down.setFixedHeight(18)
        navigation_layout.addWidget(self.chat_nav_down)
        nav_bar = self.chat_nav_scroll.verticalScrollBar()
        self.chat_nav_up.clicked.connect(
            lambda: nav_bar.setValue(nav_bar.value() - nav_bar.pageStep())
        )
        self.chat_nav_down.clicked.connect(
            lambda: nav_bar.setValue(nav_bar.value() + nav_bar.pageStep())
        )
        nav_bar.rangeChanged.connect(self._update_chat_nav_arrows)
        nav_bar.valueChanged.connect(self._update_chat_nav_arrows)
        self.chat_navigation.hide()
        self._update_chat_navigation_theme()
        history_row.addWidget(self.chat_navigation)
        chat_layout.addLayout(history_row, 1)
        composer = QHBoxLayout()
        self.chat_input = QLineEdit()
        self.chat_input.setPlaceholderText("输入消息…（Enter 发送）")
        self.chat_input.returnPressed.connect(self._send_chat)
        composer.addWidget(self.chat_input, 1)
        self.chat_send_button = make_button("发送", primary=True)
        self.chat_send_button.setMinimumWidth(84)
        self.chat_send_button.clicked.connect(self._send_chat)
        composer.addWidget(self.chat_send_button)
        chat_layout.addLayout(composer)
        body.addWidget(chat_card, 1)
        layout.addLayout(body, 1)
        rows = self.database.conversations()
        self._current_conversation_id: int | None = int(rows[0]["id"]) if rows else None
        self._chat_drafts: dict[int | None, str] = {}
        self._chat_scroll_positions: dict[int | None, int | None] = {}
        self._rendered_conversation_id: int | None = None
        self._chat_rendered = False
        self._rendered_messages: list[ChatMessage] = []
        self._chat_busy = False
        self._pending_chat_text = ""
        self._pending_chat_draft = ""
        self._pending_chat_created_at = ""
        self._pending_chat_local_time = ""
        self._pending_chat_conversation_id: int | None = None
        self._pending_chat_quick = False
        self._thinking_label: QLabel | None = None
        self._thinking_dots = 0
        self._thinking_timer = QTimer(cast(QWidget, self))
        self._thinking_timer.setInterval(500)
        self._thinking_timer.timeout.connect(self._animate_thinking)
        self._ai_client = AIClient(cast(QWidget, self))
        self._ai_client.succeeded.connect(self._chat_succeeded)
        self._ai_client.failed.connect(self._chat_failed)
        self._refresh_chat()
        return page

    def _refresh_chat(
        self, rebuild_list: bool = True, *, scroll_to_bottom: bool = False
    ) -> None:
        rows = self.database.conversations()
        current = next(
            (row for row in rows if row["id"] == self._current_conversation_id),
            None,
        )
        if current is None and self._current_conversation_id is not None:
            self._switch_chat_conversation(None)
        conversation_ids = {row["id"] for row in rows}
        self._chat_drafts = {
            key: value for key, value in self._chat_drafts.items()
            if key is None or key in conversation_ids
        }
        self._chat_scroll_positions = {
            key: value for key, value in self._chat_scroll_positions.items()
            if key is None or key in conversation_ids
        }
        if rebuild_list:
            self.conversation_list.blockSignals(True)
            try:
                self.conversation_list.clear()
                for row in rows:
                    title = str(row["title"]).replace("\n", " ")
                    short_title = title if len(title) <= 24 else title[:24] + "…"
                    item = QListWidgetItem(("★ " if row["is_starred"] else "") + short_title)
                    item.setData(Qt.ItemDataRole.UserRole, row["id"])
                    item.setToolTip(title)
                    self.conversation_list.addItem(item)
                    if row["id"] == self._current_conversation_id:
                        self.conversation_list.setCurrentItem(item)
            finally:
                self.conversation_list.blockSignals(False)

        title = str(current["title"]).replace("\n", " ") if current else "新对话"
        self.chat_title.setText(title if len(title) <= 24 else title[:24] + "…")
        self.chat_title.setToolTip(title)
        self.star_chat_button.setEnabled(current is not None and not self._chat_busy)
        is_saved = bool(current and current["is_starred"])
        self.star_chat_button.setChecked(is_saved)
        self.star_chat_button.setToolTip(
            "已保存，点击取消保存" if is_saved else "保存此对话，不受历史数量限制"
        )
        self.star_chat_button.setAccessibleDescription(self.star_chat_button.toolTip())
        self.delete_chat_button.setEnabled(current is not None and not self._chat_busy)
        saved_messages = (
            self.database.conversation_messages(self._current_conversation_id)
            if self._current_conversation_id is not None
            else []
        )
        messages = [
            ChatMessage(str(row["role"]), str(row["content"]), row["local_time"])
            for row in saved_messages
        ]
        if self._chat_busy and self._current_conversation_id == self._pending_chat_conversation_id:
            messages.extend([
                ChatMessage("user", self._pending_chat_text, self._pending_chat_local_time),
                ChatMessage("assistant", "", None, thinking=True),
            ])
        conversation_changed = (
            not self._chat_rendered
            or self._rendered_conversation_id != self._current_conversation_id
        )
        scrollbar = self.chat_history_scroll.verticalScrollBar()
        follow_bottom = self._chat_scroll_pending and self._chat_scroll_target is None
        follow_bottom = follow_bottom or scrollbar.value() >= scrollbar.maximum() - 2
        if conversation_changed:
            self._cancel_chat_scroll()
            self._clear_chat_layout()
            self._chat_selected_marker = None
            self._rendered_messages = []
            self._thinking_label = None
            self._rendered_conversation_id = self._current_conversation_id
            self._chat_rendered = True
        elif messages == self._rendered_messages:
            if scroll_to_bottom:
                self._queue_chat_scroll(None)
            return

        if self._chat_scroll_anchor is not None:
            self._cancel_chat_scroll()
        common = 0
        for old, new in zip(self._rendered_messages, messages):
            if old != new:
                break
            common += 1
        if not conversation_changed:
            self.chat_history_layout.takeAt(self.chat_history_layout.count() - 1)
            if not self._rendered_messages:
                item = self.chat_history_layout.takeAt(0)
                if item and item.widget():
                    item.widget().hide()
                    item.widget().deleteLater()
            for _ in range(len(self._rendered_messages) - common):
                for _ in range(2):
                    item = self.chat_history_layout.takeAt(self.chat_history_layout.count() - 1)
                    if item and item.widget():
                        item.widget().hide()
                        item.widget().deleteLater()
            if any(message.thinking for message in self._rendered_messages[common:]):
                self._thinking_label = None

        if not messages:
            empty_state = make_label(
                "还没有历史对话，发送一条消息开始吧。", "subtle"
            )
            empty_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.chat_history_layout.addWidget(empty_state)
            self.chat_history_layout.addStretch()
        for row in messages[common:]:
            is_user = row.role == "user"
            is_thinking = row.thinking
            if is_user:
                time_label = make_label(str(row.local_time or "时间未知"), "hint")
                time_label.setAccessibleName("发送时间")
                time_label.setAlignment(Qt.AlignmentFlag.AlignRight)
                self.chat_history_layout.addWidget(time_label)
            else:
                assistant_header = QWidget()
                assistant_header_layout = QHBoxLayout(assistant_header)
                assistant_header_layout.setContentsMargins(0, 0, 0, 0)
                assistant_header_layout.setSpacing(8)
                assistant_tag = make_label("BOCAI", "chatAssistantName")
                assistant_header_layout.addWidget(assistant_tag)
                if not is_thinking:
                    time_label = make_label(str(row.local_time or "时间未知"), "hint")
                    time_label.setAccessibleName("回复时间")
                    assistant_header_layout.addWidget(time_label)
                assistant_header_layout.addStretch()
                self.chat_history_layout.addWidget(assistant_header)
            message_container = QWidget()
            message_row = QHBoxLayout(message_container)
            message_row.setContentsMargins(0, 0, 0, 0)
            if is_user:
                message_row.addStretch()
            bubble = self._make_chat_bubble(
                "." * (self._thinking_dots + 1) if is_thinking else row.content,
                is_user=is_user,
            )
            if is_thinking:
                bubble.setObjectName("chatThinking")
                bubble.setAccessibleName("AI 正在回答")
                self._thinking_label = bubble
            message_row.addWidget(bubble)
            if not is_user:
                message_row.addStretch()
            self.chat_history_layout.addWidget(message_container)

        if messages:
            self.chat_history_layout.addStretch()
        self._rendered_messages = messages
        self._refresh_chat_navigation()
        if conversation_changed:
            self._queue_chat_scroll(
                self._chat_scroll_positions.get(self._current_conversation_id)
            )
        elif scroll_to_bottom or follow_bottom:
            self._queue_chat_scroll(None)

    def _refresh_chat_navigation(self) -> None:
        nav_bar = self.chat_nav_scroll.verticalScrollBar()
        old_position = nav_bar.value()
        for button in self._chat_nav_group.buttons():
            self._chat_nav_group.removeButton(button)
        ChatPageMixin._clear_layout(self.chat_nav_layout)
        count = 0
        for index, message in enumerate(self._rendered_messages):
            if message.role != "user":
                continue
            item = self.chat_history_layout.itemAt(index * 2)
            anchor = item.widget() if item is not None else None
            if anchor is None:
                raise RuntimeError("用户消息缺少导航位置")
            count += 1
            marker = QPushButton()
            marker.setObjectName("chatNavMarker")
            marker.setFixedHeight(18)
            marker.setCheckable(True)
            self._chat_nav_group.addButton(marker, count - 1)
            marker.setChecked(self._chat_selected_marker == count - 1)
            marker.toggled.connect(self._update_chat_navigation_markers)
            marker.setText("●" if self._dark_mode or marker.isChecked() else "○")
            marker.setCursor(Qt.CursorShape.PointingHandCursor)
            preview = " ".join(message.content.split())
            preview = preview if len(preview) <= 80 else preview[:80] + "…"
            marker.setToolTip(preview)
            marker.setAccessibleName(f"跳转到第 {count} 条用户消息：{preview}")
            marker.clicked.connect(
                lambda checked=False, target=anchor, position=count - 1:
                self._select_chat_marker(position, target)
            )
            self.chat_nav_layout.addWidget(marker)
        self.chat_navigation.setVisible(count > 0)
        if self._chat_selected_marker is not None and self._chat_selected_marker >= count:
            self._chat_selected_marker = None
        nav_bar.setValue(old_position)
        self._update_chat_nav_arrows()

    def _update_chat_navigation_markers(self, *_args: bool) -> None:
        for marker in self._chat_nav_group.buttons():
            marker.setText("●" if self._dark_mode or marker.isChecked() else "○")

    def _update_chat_navigation_theme(self) -> None:
        self._update_chat_navigation_markers()
        self.chat_nav_up.setIcon(_chat_navigation_arrow(up=True, dark=self._dark_mode))
        self.chat_nav_down.setIcon(_chat_navigation_arrow(up=False, dark=self._dark_mode))

    def _select_chat_marker(self, position: int, anchor: QWidget) -> None:
        self._chat_selected_marker = position
        self._jump_to_chat_message(anchor)

    def _jump_to_chat_message(self, anchor: QWidget) -> None:
        self._cancel_chat_scroll()
        self.chat_history_layout.activate()
        self._queue_chat_scroll(anchor.y())
        self._chat_scroll_anchor = anchor

    def _update_chat_nav_arrows(self, *_args: int) -> None:
        bar = self.chat_nav_scroll.verticalScrollBar()
        self.chat_nav_up.setEnabled(bar.value() > bar.minimum())
        self.chat_nav_down.setEnabled(bar.value() < bar.maximum())

    def _queue_chat_scroll(self, target: int | None) -> None:
        self._chat_scroll_pending = True
        self._chat_scroll_target = target
        self._chat_scroll_anchor = None
        QTimer.singleShot(0, self._scroll_chat_to_bottom)

    def _scroll_chat_to_bottom(self) -> None:
        if not self._chat_scroll_pending:
            return
        scrollbar = self.chat_history_scroll.verticalScrollBar()
        if self._chat_scroll_anchor is not None:
            self._chat_scroll_target = self._chat_scroll_anchor.y()
        scrollbar.setValue(
            scrollbar.maximum() if self._chat_scroll_target is None else self._chat_scroll_target
        )
        self._chat_scroll_timer.start()

    def _chat_scroll_range_changed(self, _minimum: int, _maximum: int) -> None:
        self._scroll_chat_to_bottom()

    def _finish_chat_scroll(self) -> None:
        if self._chat_scroll_anchor is not None:
            self._chat_scroll_target = self._chat_scroll_anchor.y()
            self.chat_history_scroll.verticalScrollBar().setValue(self._chat_scroll_target)
        self._chat_scroll_anchor = None
        self._chat_scroll_pending = False

    def _cancel_chat_scroll(self, *_args: object) -> None:
        self._chat_scroll_pending = False
        self._chat_scroll_anchor = None
        self._chat_scroll_timer.stop()

    @staticmethod
    def _clear_layout(layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.hide()
                widget.deleteLater()

    def _clear_chat_layout(self) -> None:
        self._clear_layout(self.chat_history_layout)

    @staticmethod
    def _make_chat_bubble(
        text: str,
        *,
        is_user: bool,
    ) -> QLabel:
        bubble = QLabel(text)
        bubble.setObjectName("chatBubble")
        bubble.setProperty("chatRole", "user" if is_user else "assistant")
        bubble.setTextFormat(Qt.TextFormat.PlainText)
        bubble.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        bubble.setWordWrap(True)
        bubble.setMaximumWidth(560)
        bubble.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        return bubble

    def _switch_chat_conversation(self, conversation_id: int | None) -> None:
        if conversation_id == self._current_conversation_id:
            return
        self._chat_drafts[self._current_conversation_id] = self.chat_input.text()
        if self._chat_rendered and self._rendered_conversation_id == self._current_conversation_id:
            self._chat_scroll_positions[self._current_conversation_id] = (
                self._chat_scroll_target if self._chat_scroll_pending
                else self.chat_history_scroll.verticalScrollBar().value()
            )
        self._current_conversation_id = conversation_id
        self.chat_input.setText(self._chat_drafts.get(conversation_id, ""))

    def _new_chat(self) -> None:
        self._switch_chat_conversation(None)
        self._refresh_chat()
        self.chat_input.setFocus()

    def _select_conversation(
        self, current: QListWidgetItem | None, _previous: QListWidgetItem | None
    ) -> None:
        if current is None:
            return
        self._switch_chat_conversation(int(current.data(Qt.ItemDataRole.UserRole)))
        self._refresh_chat(rebuild_list=False)

    def _toggle_conversation_star(self) -> None:
        if self._current_conversation_id is None:
            return
        rows = self.database.conversations()
        index = next(
            index for index, row in enumerate(rows)
            if row["id"] == self._current_conversation_id
        )
        row = rows[index]
        unstarred = [item for item in rows if not item["is_starred"]]
        if row["is_starred"] and len(unstarred) >= self.database.CHAT_CONVERSATION_LIMIT:
            deleted_is_current = sum(
                not bool(item["is_starred"]) for item in rows[:index]
            ) >= self.database.CHAT_CONVERSATION_LIMIT
            consequence = (
                "这段对话将超出保留范围并被删除。"
                if deleted_is_current
                else "最早的未保存对话将超出保留范围并被删除。"
            )
            result = QMessageBox.question(
                cast(QWidget, self),
                "取消保存",
                f"取消保存后，{consequence}是否继续？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if result != QMessageBox.StandardButton.Yes:
                self.star_chat_button.setChecked(True)
                return
        self.database.set_conversation_starred(
            self._current_conversation_id, not bool(row["is_starred"])
        )
        self._refresh_chat()

    def _delete_conversation(self) -> None:
        if self._current_conversation_id is None:
            return
        result = QMessageBox.question(
            cast(QWidget, self),
            "删除对话",
            "确定删除整段对话及其所有消息吗？此操作无法撤销。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if result != QMessageBox.StandardButton.Yes:
            return
        conversation_id = self._current_conversation_id
        self.database.delete_conversation(conversation_id)
        self._switch_chat_conversation(None)
        self._chat_drafts.pop(conversation_id, None)
        self._refresh_chat()

    def _send_chat(self) -> None:
        text = self.chat_input.text().strip()
        if not text or self._chat_busy:
            return
        self._start_chat_exchange(text, quick=False)

    def _send_quick_chat(self) -> None:
        text = self.quick_chat_input.text().strip()
        if not text or self._chat_busy:
            return
        self._switch_chat_conversation(None)
        self._refresh_chat()
        self._show_page(3)
        self._start_chat_exchange(text, quick=True)

    def _start_chat_exchange(self, text: str, quick: bool) -> None:
        conversation_id = self._current_conversation_id
        rows = (
            self.database.conversation_messages(conversation_id)
            if conversation_id is not None else []
        )
        messages = [{"role": str(row["role"]), "content": str(row["content"])} for row in rows]
        messages.append({"role": "user", "content": text})
        sent_at = datetime.now(timezone.utc)
        self._pending_chat_created_at = sent_at.isoformat(timespec="seconds")
        self._pending_chat_local_time = sent_at.astimezone().strftime("%Y-%m-%d %H:%M")
        self._pending_chat_text = text
        self._pending_chat_draft = (
            self.quick_chat_input.text() if quick else self.chat_input.text()
        )
        self._pending_chat_conversation_id = conversation_id
        self._pending_chat_quick = quick
        if quick:
            self.quick_chat_input.clear()
        else:
            self.chat_input.clear()
        self._set_chat_busy(True)
        self._refresh_chat(scroll_to_bottom=True)
        self._ai_client.send(messages)

    def _set_chat_busy(self, busy: bool) -> None:
        self._chat_busy = busy
        if busy:
            self._thinking_dots = 0
            self._thinking_timer.start()
        else:
            self._thinking_timer.stop()
        self.chat_status.setText("AI 正在回复…" if busy else "消息将发送至 BOCAI 接口")
        for widget in (
            self.chat_input, self.chat_send_button, self.quick_chat_input,
            self.quick_chat_button, self.new_chat_button, self.conversation_list,
        ):
            widget.setEnabled(not busy)
        self.star_chat_button.setEnabled(not busy and self._current_conversation_id is not None)
        self.delete_chat_button.setEnabled(not busy and self._current_conversation_id is not None)

    def _animate_thinking(self) -> None:
        self._thinking_dots = (self._thinking_dots + 1) % 3
        if self._thinking_label is not None:
            self._thinking_label.setText("." * (self._thinking_dots + 1))

    def _chat_succeeded(self, reply: str) -> None:
        conversation_id = self._pending_chat_conversation_id
        if conversation_id is None:
            conversation_id = self.database.create_conversation()
            self._switch_chat_conversation(conversation_id)
            self._rendered_conversation_id = conversation_id
        self.database.add_conversation_exchange(
            conversation_id, self._pending_chat_text, reply,
            user_created_at=self._pending_chat_created_at,
        )
        self._set_chat_busy(False)
        self._refresh_chat()

    def _chat_failed(self, message: str) -> None:
        self._set_chat_busy(False)
        if self._pending_chat_quick:
            self.quick_chat_input.setText(self._pending_chat_draft)
            message += "\n首页输入内容已保留，可返回后重试。"
        else:
            self.chat_input.setText(self._pending_chat_draft)
        self._refresh_chat()
        QMessageBox.warning(cast(QWidget, self), "AI 对话失败", message)
