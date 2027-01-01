from datetime import datetime, timezone
import json
import logging
from math import ceil
import re
import sqlite3
from typing import Callable, NamedTuple, cast

from PySide6.QtCore import QModelIndex, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QDesktopServices, QResizeEvent, QTextDocument, QTextFormat, QTextOption, QTextTable, QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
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

from floatmate.ai import AIClient, WriteRequest
from floatmate.ai_actions import apply_action, prepare_action
from floatmate.database import ConversationLimitError, Database
from floatmate.ui.widgets import make_button, make_card, make_label


logger = logging.getLogger(__name__)


class ChatMessage(NamedTuple):
    role: str
    content: str
    local_time: str | None
    thinking: bool = False


def _format_conversation_title(title: str) -> tuple[str, str]:
    title = title.replace("\n", " ")
    short_title = title if len(title) <= 24 else title[:24] + "…"
    return title, short_title


class ConversationItemDelegate(QStyledItemDelegate):
    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        size = super().sizeHint(option, index)
        # Let the view constrain item width to its viewport before eliding text.
        size.setWidth(0)
        return size


class MarkdownChatBubble(QLabel):
    _MARKDOWN_STYLE = """
        table {
            border: 1px solid #91a6af;
            border-collapse: collapse;
        }
        td {
            border: 1px solid #91a6af;
            padding: 5px 8px;
        }
    """
    _MAX_WIDTH = 560

    def __init__(self, text: str, dark_mode: bool = False) -> None:
        super().__init__()
        self._markdown_text = text
        self._plain_text = ""
        self._dark_mode = dark_mode
        self._use_native_wrap = False
        self._height_cache: dict[tuple[int, int, int, str], int] = {}
        self.setObjectName("chatBubble")
        self.setProperty("chatRole", "assistant")
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
            | Qt.TextInteractionFlag.LinksAccessibleByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByKeyboard
        )
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.linkActivated.connect(self._open_link)
        self.setWordWrap(True)
        self.setMaximumWidth(self._MAX_WIDTH)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        size_policy = self.sizePolicy()
        size_policy.setHeightForWidth(True)
        self.setSizePolicy(size_policy)
        self._render_markdown()

    def _render_markdown(self) -> None:
        markdown_document = QTextDocument()
        markdown_document.setMarkdown(self._markdown_text)
        self._plain_text = markdown_document.toPlainText()
        html = markdown_document.toHtml()
        html = re.sub(
            r"<table\b[^>]*>",
            lambda match: (
                match.group(0) if re.search(r"\bwidth\s*=", match.group(0))
                else match.group(0).replace("<table", '<table width="99%"', 1)
            ),
            html,
        )
        code_background = "#17252c" if self._dark_mode else "#f1f5f6"
        code_foreground = "#e8f2f5" if self._dark_mode else "#20313a"
        code_border = "#536a73" if self._dark_mode else "#c5d2d7"

        languages = []
        block = markdown_document.begin()
        while block.isValid():
            block_format = block.blockFormat()
            if block_format.nonBreakableLines():
                language = block_format.property(QTextFormat.Property.BlockCodeLanguage)
                languages.append(next(iter(str(language or "").lower().split()), ""))
            block = block.next()
        language_iter = iter(languages)

        def code_box(content: str) -> str:
            return (
                '<table style="border:1px solid '
                f'{code_border}; border-collapse:collapse; margin-top:4px; '
                'margin-bottom:4px;"><tr><td style="'
                f'background-color:{code_background}; color:{code_foreground}; '
                f'border:1px solid {code_border}; padding:8px;">'
                f"{content}</td></tr></table>"
            )

        def wrap_code_block(match: re.Match[str]) -> str:
            groups: list[str] = []
            lines: list[str] = []
            current_language: str | None = None
            for line in re.findall(r"<pre\b[^>]*>.*?</pre>", match.group(), re.DOTALL):
                language = next(language_iter)
                if lines and language != current_language:
                    groups.append(code_box("\n".join(lines)))
                    lines = []
                current_language = language
                lines.append(line)
            if lines:
                groups.append(code_box("\n".join(lines)))
            return "\n".join(groups)

        html = re.sub(
            r"(?:<pre\b[^>]*>.*?</pre>\s*)+",
            wrap_code_block,
            html,
            flags=re.DOTALL,
        )
        def wrap_code_lines(match: re.Match[str]) -> str:
            opening_tag = match.group(0)
            if re.search(r'\bstyle="', opening_tag):
                return re.sub(
                    r'\bstyle="([^"]*)"',
                    lambda style: (
                        f'style="{style.group(1)} white-space:pre-wrap;"'
                    ),
                    opening_tag,
                    count=1,
                )
            return opening_tag[:-1] + ' style="white-space:pre-wrap;">'

        html = re.sub(r"<pre\b[^>]*>", wrap_code_lines, html)
        html = html.replace(
            "</head>",
            f"<style>{self._MARKDOWN_STYLE}</style></head>",
            1,
        )
        self._height_cache.clear()
        self.setText(html)
        self._use_native_wrap = False
        minimum_document = self._layout_document(80)
        horizontal_margin = max(26, self.width() - self.contentsRect().width())
        has_markdown_table = any(
            isinstance(frame, QTextTable) for frame in markdown_document.rootFrame().childFrames()
        )
        if languages or has_markdown_table:
            # QLabel renders tables and code blocks with WordWrap.
            self._use_native_wrap = True
            natural_document = self._layout_document(80)
            if has_markdown_table:
                natural_width = natural_document.size().width()
            else:
                natural_width = max(
                    (
                        natural_document.documentLayout().frameBoundingRect(frame).right()
                        for frame in natural_document.rootFrame().childFrames()
                        if isinstance(frame, QTextTable)
                    ),
                    default=0,
                )
            if natural_width + horizontal_margin > self._MAX_WIDTH:
                minimum_document = natural_document
            else:
                self._use_native_wrap = False
        minimum_content_width = minimum_document.size().width()
        if self._use_native_wrap:
            for frame in minimum_document.rootFrame().childFrames():
                minimum_content_width = max(
                    minimum_content_width,
                    minimum_document.documentLayout().frameBoundingRect(frame).right(),
                )
            minimum_content_width += 4
        minimum_width = (
            ceil(minimum_content_width) + horizontal_margin
            if minimum_content_width > 80 else 0
        )
        self.setMaximumWidth(max(self._MAX_WIDTH, minimum_width))
        self.setMinimumWidth(minimum_width)
        if has_markdown_table:
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

    def _layout_document(self, width: int) -> QTextDocument:
        document = QTextDocument()
        document.setDefaultFont(self.font())
        document.setDocumentMargin(0)
        option = document.defaultTextOption()
        option.setWrapMode(
            QTextOption.WrapMode.WordWrap if self._use_native_wrap
            else QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere
        )
        document.setDefaultTextOption(option)
        document.setHtml(self.text())
        document.setTextWidth(max(1, width))
        return document

    def heightForWidth(self, width: int) -> int:
        horizontal_margin = max(0, self.width() - self.contentsRect().width())
        vertical_margin = max(0, self.height() - self.contentsRect().height())
        key = (width, horizontal_margin, vertical_margin, self.font().toString())
        if key in self._height_cache:
            return self._height_cache[key]
        document = self._layout_document(width - horizontal_margin)
        layout = document.documentLayout()
        content_bottom = max(
            (layout.frameBoundingRect(frame).bottom()
             for frame in document.rootFrame().childFrames()),
            default=0,
        )
        height = ceil(max(document.size().height(), content_bottom)) + vertical_margin
        height = max(height, super().heightForWidth(width))
        self._height_cache[key] = height
        return height

    def sizeHint(self) -> QSize:
        hint = super().sizeHint()
        width = max(self.minimumWidth(), min(hint.width(), self.maximumWidth()))
        return QSize(width, self.heightForWidth(width))

    def minimumSizeHint(self) -> QSize:
        # Height is determined by heightForWidth, not QLabel's narrow-width estimate.
        return QSize(self.minimumWidth(), 0)

    def _open_link(self, link: str) -> None:
        url = QUrl(link)
        if not url.isValid() or url.scheme().lower() not in ("http", "https") or not url.host():
            QMessageBox.warning(self, "无法打开链接", "只允许打开有效的 HTTP 或 HTTPS 链接。")
        elif not QDesktopServices.openUrl(url):
            QMessageBox.warning(self, "无法打开链接", "系统无法打开此链接，请检查默认浏览器设置。")

    def toPlainText(self) -> str:
        return self._plain_text

    def setDarkMode(self, dark_mode: bool) -> None:
        if self._dark_mode == dark_mode:
            return
        selection_start = self.selectionStart()
        selection_length = (
            len(self.selectedText().encode("utf-16-le")) // 2 if selection_start >= 0 else 0
        )
        self._dark_mode = dark_mode
        self._render_markdown()
        if selection_start >= 0:
            self.setSelection(selection_start, selection_length)


class MarkdownBubbleScroll(QScrollArea):
    def __init__(self, bubble: MarkdownChatBubble, history_scroll: QScrollArea) -> None:
        super().__init__()
        self._history_scroll = history_scroll
        self._horizontal_wheel_remainder = 0.0
        self.setObjectName("markdownBubbleScroll")
        bubble.setProperty("insideScroll", True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMaximumWidth(bubble._MAX_WIDTH)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy = self.sizePolicy()
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.setWidget(bubble)

    def heightForWidth(self, width: int) -> int:
        bubble = self.widget()
        if not isinstance(bubble, MarkdownChatBubble):
            return 0
        available = max(1, width - 2 * self.frameWidth())
        content_width = max(available, bubble.minimumWidth())
        return bubble.heightForWidth(content_width) + 2 * self.frameWidth()

    def sizeHint(self) -> QSize:
        bubble = self.widget()
        if not isinstance(bubble, MarkdownChatBubble):
            return QSize()
        width = min(bubble.sizeHint().width(), self.maximumWidth())
        return QSize(width, self.heightForWidth(width))

    def minimumSizeHint(self) -> QSize:
        return QSize(0, 0)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        height = self.heightForWidth(event.size().width())
        if self.height() != height:
            self.setFixedHeight(height)

    def wheelEvent(self, event: QWheelEvent) -> None:
        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        pixel_delta = event.pixelDelta().x() or (event.pixelDelta().y() if shift else 0)
        angle_delta = event.angleDelta().x() or (event.angleDelta().y() if shift else 0)
        if pixel_delta or angle_delta:
            distance = (
                pixel_delta if pixel_delta
                else angle_delta * self.horizontalScrollBar().singleStep()
                * QApplication.wheelScrollLines() / 120
            )
            distance += self._horizontal_wheel_remainder
            whole_distance = int(distance)
            self._horizontal_wheel_remainder = distance - whole_distance
            scrollbar = self.horizontalScrollBar()
            scrollbar.setValue(scrollbar.value() - whole_distance)
            event.accept()
        if not shift and (event.angleDelta().y() or event.pixelDelta().y()):
            QApplication.sendEvent(self._history_scroll.viewport(), event)
        elif not (pixel_delta or angle_delta):
            super().wheelEvent(event)


class ChatPageMixin:
    database: Database
    _refresh_todos: Callable[[], None]
    _refresh_events: Callable[[], None]
    _refresh_capsule_schedule: Callable[[], None]
    _check_schedule_reminders: Callable[[], None]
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
        self.chat_history_scroll.setHorizontalScrollBarPolicy(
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
        chat_layout.addWidget(self.chat_history_scroll, 1)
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
        self._chat_page_opened = False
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
        self._ai_client = AIClient(cast(QWidget, self), self.database.path)
        self._ai_client.succeeded.connect(self._chat_succeeded)
        self._ai_client.failed.connect(self._chat_failed)
        self._ai_client.write_requested.connect(self._handle_ai_write)
        self._refresh_chat()
        return page

    def _handle_ai_write(self, request: WriteRequest) -> None:
        try:
            if request.cancelled.is_set():
                request.result = json.dumps({"status": "cancelled", "message": "请求已取消。"}, ensure_ascii=False)
                return
            prepared = prepare_action(self.database, request.action, request.arguments)
            dialog = QMessageBox(cast(QWidget, self))
            dialog.setWindowTitle("确认 AI 操作")
            dialog.setIcon(QMessageBox.Icon.Question)
            dialog.setTextFormat(Qt.TextFormat.PlainText)
            dialog.setText(prepared.description)
            dialog.setInformativeText("确认执行此操作吗？")
            dialog.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
            dialog.setDefaultButton(QMessageBox.StandardButton.No)
            approved = dialog.exec() == QMessageBox.StandardButton.Yes
            if not approved or request.cancelled.is_set():
                request.result = json.dumps({"status": "cancelled", "message": "用户未确认，未执行。"}, ensure_ascii=False)
                return
            summary = apply_action(self.database, prepared)
            request.result = json.dumps({"status": "applied", "summary": summary}, ensure_ascii=False)
            try:
                if prepared.category == "todo":
                    self._refresh_todos()
                else:
                    self._refresh_events()
                    self._refresh_capsule_schedule()
                    self._check_schedule_reminders()
            except sqlite3.Error:
                logger.exception("AI 操作成功，但刷新界面失败")
                QMessageBox.warning(cast(QWidget, self), "刷新失败", "操作已执行，但界面刷新失败。")
        except ValueError as error:
            request.result = json.dumps({"status": "error", "message": str(error)}, ensure_ascii=False)
        except sqlite3.Error:
            logger.exception("执行 AI 操作失败")
            request.result = json.dumps({"status": "error", "message": "数据库操作失败，请检查应用日志。"}, ensure_ascii=False)
        finally:
            if not request.result:
                logger.error("处理 AI 操作时发生未预期错误")
                request.result = json.dumps({"status": "error", "message": "操作处理失败，请检查应用日志。"}, ensure_ascii=False)
            request.completed.set()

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
        pending_new_chat = (
            self._chat_busy
            and self._pending_chat_conversation_id is None
            and self._current_conversation_id is None
        )
        if rebuild_list:
            self.conversation_list.blockSignals(True)
            try:
                self.conversation_list.clear()
                if pending_new_chat:
                    pending_title, short_title = _format_conversation_title(
                        self._pending_chat_text
                    )
                    item = QListWidgetItem(short_title)
                    item.setToolTip(pending_title)
                    self.conversation_list.addItem(item)
                    self.conversation_list.setCurrentItem(item)
                for row in rows:
                    title, short_title = _format_conversation_title(str(row["title"]))
                    item = QListWidgetItem(("★ " if row["is_starred"] else "") + short_title)
                    item.setData(Qt.ItemDataRole.UserRole, row["id"])
                    item.setToolTip(title)
                    self.conversation_list.addItem(item)
                    if row["id"] == self._current_conversation_id:
                        self.conversation_list.setCurrentItem(item)
            finally:
                self.conversation_list.blockSignals(False)

        if pending_new_chat:
            title, short_title = _format_conversation_title(self._pending_chat_text)
        elif current:
            title, short_title = _format_conversation_title(str(current["title"]))
        else:
            title = "新对话"
            short_title = title
        self.chat_title.setText(short_title)
        self.chat_title.setToolTip(title)
        self._update_chat_action_buttons()
        is_saved = bool(current and current["is_starred"])
        self.star_chat_button.setChecked(is_saved)
        self.star_chat_button.setToolTip(
            "已保存，点击取消保存" if is_saved else "保存此对话，不受历史数量限制"
        )
        self.star_chat_button.setAccessibleDescription(self.star_chat_button.toolTip())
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
            self._rendered_messages = []
            self._thinking_label = None
            self._rendered_conversation_id = self._current_conversation_id
            self._chat_rendered = True
        elif messages == self._rendered_messages:
            QTimer.singleShot(0, self._sync_chat_content_size)
            if scroll_to_bottom:
                self._queue_chat_scroll(None)
            return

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
                is_thinking=is_thinking,
            )
            if is_thinking:
                bubble.setObjectName("chatThinking")
                bubble.setAccessibleName("AI 正在回答")
                self._thinking_label = bubble
            expand_bubble = (
                isinstance(bubble, MarkdownChatBubble)
                and bubble.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Expanding
            )
            if isinstance(bubble, MarkdownChatBubble) and bubble.minimumWidth() > 0:
                message_row.addWidget(
                    MarkdownBubbleScroll(bubble, self.chat_history_scroll),
                    1 if expand_bubble else 0,
                )
            else:
                message_row.addWidget(bubble, 1 if expand_bubble else 0)
            if not is_user:
                message_row.addStretch()
            self.chat_history_layout.addWidget(message_container)

        if messages:
            self.chat_history_layout.addStretch()
        self._rendered_messages = messages
        QTimer.singleShot(0, self._sync_chat_content_size)
        if conversation_changed:
            self._queue_chat_scroll(
                self._chat_scroll_positions.get(self._current_conversation_id)
            )
        elif scroll_to_bottom or follow_bottom:
            self._queue_chat_scroll(None)

    def _sync_chat_content_size(self) -> None:
        self.chat_history_layout.activate()
        self.chat_history_content.setMinimumWidth(self.chat_history_layout.minimumSize().width())
        self.chat_history_content.adjustSize()
        self.chat_history_content.updateGeometry()

    def _queue_chat_scroll(self, target: int | None) -> None:
        self._chat_scroll_pending = True
        self._chat_scroll_target = target
        QTimer.singleShot(0, self._scroll_chat_to_bottom)

    def _scroll_chat_to_bottom(self) -> None:
        if not self._chat_scroll_pending:
            return
        scrollbar = self.chat_history_scroll.verticalScrollBar()
        scrollbar.setValue(
            scrollbar.maximum() if self._chat_scroll_target is None else self._chat_scroll_target
        )
        self._chat_scroll_timer.start()

    def _chat_scroll_range_changed(self, _minimum: int, _maximum: int) -> None:
        self._scroll_chat_to_bottom()

    def _finish_chat_scroll(self) -> None:
        self._chat_scroll_pending = False

    def _cancel_chat_scroll(self, *_args: object) -> None:
        self._chat_scroll_pending = False
        self._chat_scroll_timer.stop()

    def _clear_chat_layout(self) -> None:
        while self.chat_history_layout.count():
            item = self.chat_history_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.hide()
                widget.deleteLater()

    def _update_chat_bubble_theme(self) -> None:
        for bubble in self.chat_history_content.findChildren(MarkdownChatBubble):
            bubble.setDarkMode(bool(self._dark_mode))

    def _make_chat_bubble(
        self,
        text: str,
        *,
        is_user: bool,
        is_thinking: bool = False,
    ) -> QLabel | MarkdownChatBubble:
        if not is_user and not is_thinking:
            return MarkdownChatBubble(text, dark_mode=bool(self._dark_mode))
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
        if not self._can_create_conversation():
            return
        self._switch_chat_conversation(None)
        self._refresh_chat()
        self.chat_input.setFocus()

    def _select_conversation(
        self, current: QListWidgetItem | None, _previous: QListWidgetItem | None
    ) -> None:
        if current is None or self._chat_busy:
            return
        conversation_id = current.data(Qt.ItemDataRole.UserRole)
        if conversation_id is None:
            return
        self._switch_chat_conversation(int(conversation_id))
        self._refresh_chat(rebuild_list=False)

    def _toggle_conversation_star(self) -> None:
        if self._current_conversation_id is None:
            return
        row = next(
            row for row in self.database.conversations()
            if row["id"] == self._current_conversation_id
        )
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
        if self._current_conversation_id is None and not self._can_create_conversation():
            return
        self._start_chat_exchange(text, quick=False)

    def _send_quick_chat(self) -> None:
        text = self.quick_chat_input.text().strip()
        if not text or self._chat_busy:
            return
        if not self._can_create_conversation():
            return
        self._switch_chat_conversation(None)
        self._start_chat_exchange(text, quick=True)

    def _can_create_conversation(self) -> bool:
        if self.database.unstarred_conversation_count() < self.database.CHAT_CONVERSATION_LIMIT:
            return True
        QMessageBox.information(
            cast(QWidget, self),
            "历史对话已满",
            f"未保存的历史对话已达到 {self.database.CHAT_CONVERSATION_LIMIT} 段，"
            "请先保存或手动删除部分历史对话，再新建对话。",
        )
        return False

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
        if quick:
            self._show_page(3)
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
        self._update_chat_action_buttons()

    def _update_chat_action_buttons(self) -> None:
        enabled = not self._chat_busy and self._current_conversation_id is not None
        self.star_chat_button.setEnabled(enabled)
        self.delete_chat_button.setEnabled(enabled)

    def _animate_thinking(self) -> None:
        self._thinking_dots = (self._thinking_dots + 1) % 3
        if self._thinking_label is not None:
            self._thinking_label.setText("." * (self._thinking_dots + 1))

    def _chat_succeeded(self, reply: str) -> None:
        conversation_id = self._pending_chat_conversation_id
        try:
            if conversation_id is None:
                conversation_id = self.database.create_conversation_with_exchange(
                    self._pending_chat_text, reply,
                    user_created_at=self._pending_chat_created_at,
                )
            else:
                self.database.add_conversation_exchange(
                    conversation_id, self._pending_chat_text, reply,
                    user_created_at=self._pending_chat_created_at,
                )
        except ConversationLimitError:
            self._set_chat_busy(False)
            self._restore_pending_chat_draft()
            self._refresh_chat()
            save_hint = (
                "本次操作可能已执行，请展开详细信息查看，勿直接重试。"
                if "本次已执行的操作：" in reply
                else "请展开详细信息复制回复，并保存或手动删除部分历史对话后重试。"
            )
            dialog = QMessageBox(
                QMessageBox.Icon.Warning, "历史对话已满",
                "AI 已回复，但未保存的历史对话已达到上限。输入内容已保留，"
                + save_hint,
                QMessageBox.StandardButton.Ok, cast(QWidget, self),
            )
            dialog.setDetailedText(reply)
            dialog.exec()
            return
        except sqlite3.Error:
            logger.exception("保存 AI 对话失败")
            self._set_chat_busy(False)
            self._restore_pending_chat_draft()
            self._refresh_chat()
            save_hint = (
                "本次操作可能已执行，请展开详细信息查看，勿直接重试。"
                if "本次已执行的操作：" in reply
                else "请展开详细信息复制回复，并检查数据库后重试。"
            )
            dialog = QMessageBox(
                QMessageBox.Icon.Warning, "保存对话失败",
                "AI 已回复，但对话未能保存。输入内容已保留，" + save_hint,
                QMessageBox.StandardButton.Ok, cast(QWidget, self),
            )
            dialog.setDetailedText(reply)
            dialog.exec()
            return
        if self._pending_chat_conversation_id is None:
            self._switch_chat_conversation(conversation_id)
            self._rendered_conversation_id = conversation_id
        self._set_chat_busy(False)
        self._refresh_chat()

    def _restore_pending_chat_draft(self) -> None:
        if self._pending_chat_quick:
            self.quick_chat_input.setText(self._pending_chat_draft)
        else:
            self.chat_input.setText(self._pending_chat_draft)

    def _chat_failed(self, message: str) -> None:
        self._set_chat_busy(False)
        self._restore_pending_chat_draft()
        if self._pending_chat_quick:
            message += (
                "\n首页输入内容已保留，请先核对已执行的操作。"
                if "本次已执行的操作：" in message
                else "\n首页输入内容已保留，可返回后重试。"
            )
        self._refresh_chat()
        QMessageBox.warning(cast(QWidget, self), "AI 对话失败", message)
