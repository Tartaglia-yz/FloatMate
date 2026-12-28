from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from floatmate.ui.widgets import make_button, make_card, make_label


class ChatPageMixin:
    def _build_chat_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        header = QHBoxLayout()
        header.addWidget(make_label("FloatMate 对话", "sectionTitle"))
        header.addStretch()
        header.addWidget(make_label("本地演示回复 · 可替换为 AI 服务", "subtle"))
        layout.addLayout(header)

        chat_card = make_card()
        chat_layout = QVBoxLayout(chat_card)
        chat_layout.setContentsMargins(16, 14, 16, 14)
        self.chat_history = QTextEdit()
        self.chat_history.setReadOnly(True)
        self.chat_history.setObjectName("chatHistory")
        self.chat_history.setFrameShape(QFrame.Shape.NoFrame)
        self.chat_history.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        chat_layout.addWidget(self.chat_history, 1)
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
        layout.addWidget(chat_card, 1)
        self._refresh_chat()
        return page

    def _refresh_chat(self) -> None:
        lines = []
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
        for row in self.database.messages():
            content = self._escape_html(row["content"])
            if row["role"] == "user":
                lines.append(
                    f'<div style="text-align:right;margin:16px 0">'
                    f'<span style="display:inline-block;max-width:72%;text-align:left;'
                    f'background:{user_background};color:{text_color};padding:12px 16px;'
                    f'border-radius:16px 16px 4px 16px;line-height:1.6">{content}</span>'
                    f"</div>"
                )
            else:
                lines.append(
                    f'<div style="margin:16px 0"><b style="color:{assistant_name_color}">'
                    f'FloatMate</b><br>'
                    f'<span style="display:inline-block;max-width:78%;'
                    f'background:{assistant_background};'
                    f'border:1px solid {assistant_border};color:{text_color};'
                    f'padding:12px 16px;border-radius:4px 16px 16px 16px;'
                    f'line-height:1.6">{content}</span>'
                    f"</div>"
                )
        self.chat_history.setHtml("".join(lines))
        scrollbar = self.chat_history.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    @staticmethod
    def _escape_html(text: str) -> str:
        return (
            text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
            .replace("'", "&#39;")
        )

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
        self.database.add_message("user", text)
        self.database.add_message("assistant", self._demo_reply(text))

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
