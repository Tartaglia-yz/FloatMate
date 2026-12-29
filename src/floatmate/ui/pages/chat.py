from typing import Callable, cast

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from floatmate.database import Database
from floatmate.ui.widgets import make_button, make_card, make_label


class ChatPageMixin:
    database: Database
    _dark_mode: bool
    quick_chat_input: QLineEdit
    _show_page: Callable[[int], None]

    def _build_chat_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        header = QHBoxLayout()
        header.addWidget(make_label("FloatMate 对话", "sectionTitle"))
        header.addStretch()
        header.addWidget(make_label("本地演示回复 · 可替换为 AI 服务", "subtle"))
        layout.addLayout(header)

        body = QHBoxLayout()
        body.setSpacing(12)
        sidebar = make_card()
        sidebar.setFixedWidth(210)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(12, 14, 12, 14)
        sidebar_layout.addWidget(make_label("历史对话", "sectionTitle"))
        new_chat = make_button("＋ 新对话", primary=True)
        new_chat.clicked.connect(self._new_chat)
        sidebar_layout.addWidget(new_chat)
        self.conversation_list = QListWidget()
        self.conversation_list.setObjectName("conversationList")
        self.conversation_list.setAccessibleName("历史对话")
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
        self.chat_history_scroll.setObjectName("chatHistory")
        self.chat_history_scroll.viewport().setObjectName("chatHistoryViewport")
        self.chat_history_content = QWidget()
        self.chat_history_content.setObjectName("chatHistoryContent")
        self.chat_history_layout = QVBoxLayout(self.chat_history_content)
        self.chat_history_layout.setContentsMargins(6, 8, 6, 8)
        self.chat_history_layout.setSpacing(10)
        self.chat_history_scroll.setWidget(self.chat_history_content)
        self.chat_history_scroll.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        chat_layout.addWidget(self.chat_history_scroll, 1)
        composer = QHBoxLayout()
        self.chat_input = QLineEdit()
        self.chat_input.setPlaceholderText("输入消息…（Enter 发送）")
        self.chat_input.returnPressed.connect(self._send_chat)
        composer.addWidget(self.chat_input, 1)
        send = make_button("发送", primary=True)
        send.setMinimumWidth(84)
        send.clicked.connect(self._send_chat)
        composer.addWidget(send)
        chat_layout.addLayout(composer)
        body.addWidget(chat_card, 1)
        layout.addLayout(body, 1)
        rows = self.database.conversations()
        self._current_conversation_id: int | None = int(rows[0]["id"]) if rows else None
        self._refresh_chat()
        return page

    def _refresh_chat(self, rebuild_list: bool = True) -> None:
        rows = self.database.conversations()
        current = next(
            (row for row in rows if row["id"] == self._current_conversation_id),
            None,
        )
        if current is None:
            self._current_conversation_id = None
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
        self.star_chat_button.setEnabled(current is not None)
        is_saved = bool(current and current["is_starred"])
        self.star_chat_button.setChecked(is_saved)
        self.star_chat_button.setToolTip(
            "已保存，点击取消保存" if is_saved else "保存此对话，不受历史数量限制"
        )
        self.star_chat_button.setAccessibleDescription(self.star_chat_button.toolTip())
        self.delete_chat_button.setEnabled(current is not None)
        self._clear_chat_layout()
        if self._dark_mode:
            user_background = "#173746"
            assistant_background = "#222c32"
            assistant_border = "#344148"
            text_color = "#e1e9ed"
            assistant_name_color = "#75d2f5"
        else:
            user_background = "#e4f3f5"
            assistant_background = "#ffffff"
            assistant_border = "#e8eef0"
            text_color = "#20313a"
            assistant_name_color = "#087f91"

        messages = (
            self.database.conversation_messages(self._current_conversation_id)
            if self._current_conversation_id is not None
            else []
        )
        if not messages:
            empty_state = make_label(
                "还没有历史对话，发送一条消息开始吧。", "subtle"
            )
            empty_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.chat_history_layout.addWidget(empty_state)
            self.chat_history_layout.addStretch()
            return

        for row in messages:
            is_user = row["role"] == "user"
            if not is_user:
                assistant_tag = make_label("FloatMate", "accent")
                assistant_tag.setStyleSheet(f"color:{assistant_name_color}; font-weight:700;")
                self.chat_history_layout.addWidget(assistant_tag)
            message_container = QWidget()
            message_row = QHBoxLayout(message_container)
            message_row.setContentsMargins(0, 0, 0, 0)
            if is_user:
                message_row.addStretch()
            bubble = self._make_chat_bubble(
                str(row["content"]),
                background=user_background if is_user else assistant_background,
                border="transparent" if is_user else assistant_border,
                text_color=text_color,
                radius="16px 16px 4px 16px" if is_user else "4px 16px 16px 16px",
            )
            message_row.addWidget(bubble)
            if not is_user:
                message_row.addStretch()
            self.chat_history_layout.addWidget(message_container)

        self.chat_history_layout.addStretch()
        scrollbar = self.chat_history_scroll.verticalScrollBar()
        QTimer.singleShot(0, lambda: scrollbar.setValue(scrollbar.maximum()))

    @staticmethod
    def _clear_layout(layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

    def _clear_chat_layout(self) -> None:
        self._clear_layout(self.chat_history_layout)

    @staticmethod
    def _make_chat_bubble(
        text: str,
        *,
        background: str,
        border: str,
        text_color: str,
        radius: str,
    ) -> QLabel:
        bubble = QLabel(text)
        bubble.setTextFormat(Qt.TextFormat.PlainText)
        bubble.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        bubble.setWordWrap(True)
        bubble.setMaximumWidth(560)
        bubble.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        bubble.setStyleSheet(
            "QLabel {"
            f"background:{background};"
            f"border:1px solid {border};"
            f"color:{text_color};"
            "padding:10px 12px;"
            f"border-radius:{radius};"
            "line-height:1.5;"
            "}"
        )
        return bubble

    def _new_chat(self) -> None:
        self._current_conversation_id = None
        self._refresh_chat()
        self.chat_input.setFocus()

    def _select_conversation(
        self, current: QListWidgetItem | None, _previous: QListWidgetItem | None
    ) -> None:
        if current is None:
            return
        self._current_conversation_id = int(current.data(Qt.ItemDataRole.UserRole))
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
        self.database.delete_conversation(self._current_conversation_id)
        self._current_conversation_id = None
        self._refresh_chat()

    def _send_chat(self) -> None:
        text = self.chat_input.text().strip()
        if not text:
            return
        self._save_chat_exchange(text)
        self.chat_input.clear()
        self._refresh_chat()

    def _send_quick_chat(self) -> None:
        text = self.quick_chat_input.text().strip()
        if not text:
            return
        self._save_chat_exchange(text)
        self.quick_chat_input.clear()
        self._show_page(3)

    def _save_chat_exchange(self, text: str) -> None:
        reply = self._demo_reply(text)
        if self._current_conversation_id is None:
            self._current_conversation_id = self.database.create_conversation()
        self.database.add_conversation_exchange(
            self._current_conversation_id, text, reply
        )

    def _demo_reply(self, message: str) -> str:
        normalized = message.lower()
        if any(word in normalized for word in ("待办", "任务", "todo")):
            pending = sum(not bool(row["done"]) for row in self.database.todos())
            return f"你现在还有 {pending} 项未完成待办。可以先挑一件 15 分钟内能完成的小事开始。"
        if any(word in normalized for word in ("日程", "会议", "安排")):
            events = self.database.events()
            if events:
                return (
                    f"最近的一项安排是「{events[0]['title']}」，"
                    f"时间为 {events[0]['starts_at']}。"
                )
            return "你的日程目前是空的，可以去「日程」页添加一个提醒。"
        return (
            f"收到：「{message}」。我是本地演示助手；"
            "接入真实 AI 后，这里就可以生成智能回复。"
        )
