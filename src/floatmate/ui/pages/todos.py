from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from floatmate.database import Database
from floatmate.ui.widgets import configure_character_limit, make_button, make_card, make_label


TODO_TITLE_LIMIT = 100


def configure_todo_input(field: QLineEdit, limit: int = TODO_TITLE_LIMIT) -> None:
    configure_character_limit(field, TODO_TITLE_LIMIT, limit)


class CompletionRing(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.percentage = 0
        self.dark_mode = False
        self.setFixedSize(112, 112)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(10, 10, -10, -10)
        background = QColor("#344148" if self.dark_mode else "#e8eef0")
        painter.setPen(QPen(background, 8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(rect, 90 * 16, -360 * 16)
        if self.percentage:
            painter.setPen(
                QPen(
                    QColor("#35c796" if self.dark_mode else "#36b89a"),
                    8,
                    Qt.PenStyle.SolidLine,
                    Qt.PenCapStyle.RoundCap,
                )
            )
            painter.drawArc(rect, 90 * 16, -round(360 * 16 * self.percentage / 100))

        painter.setPen(QColor("#edf4f6" if self.dark_mode else "#20313a"))
        font = QFont(painter.font())
        font.setPixelSize(21)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, f"{self.percentage}%")


class TodoPageMixin:
    database: Database
    _dark_mode: bool
    todo_metric: QLabel
    todo_summary_hint: QLabel
    todo_summary_progress: QProgressBar

    def _build_todo_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        heading = QHBoxLayout()
        heading.addWidget(make_label("待办清单", "sectionTitle"))
        heading.addStretch()
        self.todo_progress_label = make_label("", "accent")
        heading.addWidget(self.todo_progress_label)
        layout.addLayout(heading)

        progress_card = make_card()
        progress_layout = QHBoxLayout(progress_card)
        progress_layout.setContentsMargins(16, 10, 16, 10)
        progress_layout.addWidget(make_label("今日进度"))
        self.todo_progress_bar = QProgressBar()
        self.todo_progress_bar.setTextVisible(False)
        self.todo_progress_bar.setFixedHeight(8)
        progress_layout.addWidget(self.todo_progress_bar, 1)
        layout.addWidget(progress_card)

        add_row = QHBoxLayout()
        self.todo_input = QLineEdit()
        configure_todo_input(self.todo_input)
        self.todo_input.setPlaceholderText("写下要做的事（最多 100 字），按回车添加")
        self.todo_input.returnPressed.connect(self._add_todo)
        add_row.addWidget(self.todo_input, 1)
        add_button = make_button("＋ 添加待办", primary=True)
        add_button.clicked.connect(self._add_todo)
        add_row.addWidget(add_button)
        layout.addLayout(add_row)

        main_row = QHBoxLayout()
        main_row.setSpacing(12)
        list_card = make_card()
        list_layout = QVBoxLayout(list_card)
        list_layout.setContentsMargins(14, 12, 14, 12)
        filter_row = QHBoxLayout()
        filter_row.setSpacing(6)
        self.todo_filter = "all"
        self.todo_filter_buttons: dict[str, QPushButton] = {}
        for key, title in (("all", "全部"), ("open", "未完成"), ("done", "已完成")):
            button = QPushButton(title)
            button.setObjectName("todoFilter")
            button.setCheckable(True)
            button.clicked.connect(
                lambda checked=False, selected=key: self._set_todo_filter(selected)
            )
            self.todo_filter_buttons[key] = button
            filter_row.addWidget(button)
        filter_row.addStretch()
        self.todo_filter_count = make_label("", "subtle")
        filter_row.addWidget(self.todo_filter_count)
        list_layout.addLayout(filter_row)

        self.todo_list_scroll = QScrollArea()
        self.todo_list_scroll.setObjectName("todoListScroll")
        self.todo_list_scroll.setWidgetResizable(True)
        self.todo_list_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.todo_list_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.todo_list_scroll.viewport().setObjectName("todoListViewport")
        self.todo_list_content = QWidget()
        self.todo_list_content.setObjectName("todoListContent")
        self.todo_list_layout = QVBoxLayout(self.todo_list_content)
        self.todo_list_layout.setContentsMargins(2, 8, 2, 4)
        self.todo_list_layout.setSpacing(8)
        self.todo_list_scroll.setWidget(self.todo_list_content)
        list_layout.addWidget(self.todo_list_scroll, 1)
        main_row.addWidget(list_card, 3)

        summary_card = make_card()
        summary_layout = QVBoxLayout(summary_card)
        summary_layout.setContentsMargins(16, 16, 16, 16)
        summary_layout.setSpacing(10)
        summary_layout.addWidget(make_label("完成率", "subtle"))
        self.todo_completion_ring = CompletionRing()
        ring_row = QHBoxLayout()
        ring_row.addStretch()
        ring_row.addWidget(self.todo_completion_ring)
        ring_row.addStretch()
        summary_layout.addLayout(ring_row)
        self.todo_completion_count = make_label("0 / 0 已完成", "subtle")
        self.todo_completion_count.setAlignment(Qt.AlignmentFlag.AlignCenter)
        summary_layout.addWidget(self.todo_completion_count)
        summary_layout.addStretch()
        clear_button = make_button("清理已完成")
        clear_button.clicked.connect(self._clear_completed_todos)
        summary_layout.addWidget(clear_button)
        main_row.addWidget(summary_card, 1)
        layout.addLayout(main_row, 1)

        self._refresh_todos()
        return page

    def _set_todo_filter(self, selected: str) -> None:
        self.todo_filter = selected
        self._refresh_todos()

    def _refresh_todos(self) -> None:
        rows = self.database.todos()
        completed = sum(int(row["done"]) for row in rows)
        total = len(rows)
        percentage = round(completed / total * 100) if total else 0
        self.todo_metric.setText(f"{completed} / {total}")
        self.todo_summary_hint.setText(f"完成率 {percentage}% · 点击查看详情")
        self.todo_summary_progress.setValue(percentage)
        self.todo_progress_label.setText(f"{completed} / {total} 完成 · {percentage}%")
        self.todo_progress_bar.setRange(0, max(total, 1))
        self.todo_progress_bar.setValue(completed)
        self.todo_completion_ring.dark_mode = self._dark_mode
        self.todo_completion_ring.percentage = percentage
        self.todo_completion_ring.update()
        self.todo_completion_count.setText(f"{completed} / {total} 已完成")

        visible_rows = [
            row
            for row in rows
            if self.todo_filter == "all"
            or (self.todo_filter == "open" and not row["done"])
            or (self.todo_filter == "done" and bool(row["done"]))
        ]
        self.todo_filter_count.setText(f"{len(visible_rows)} 项")
        for key, button in self.todo_filter_buttons.items():
            button.setChecked(key == self.todo_filter)

        while self.todo_list_layout.count():
            item = self.todo_list_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

        if not visible_rows:
            if not rows:
                message = "还没有待办，添加一条开始吧。"
            elif self.todo_filter == "open":
                message = "太棒了，所有待办都完成了。"
            else:
                message = "还没有已完成的待办。"
            empty_state = make_label(message, "subtle")
            empty_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.todo_list_layout.addWidget(empty_state)
            self.todo_list_layout.addStretch()
            return

        for row in visible_rows:
            task_card = make_card()
            task_card.setObjectName("todoTask")
            item_layout = QHBoxLayout(task_card)
            item_layout.setContentsMargins(12, 6, 8, 6)
            checkbox = QCheckBox(row["title"])
            checkbox.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            checkbox.setToolTip(row["title"])
            checkbox.setChecked(bool(row["done"]))
            checkbox.setProperty("done", bool(row["done"]))
            checkbox.stateChanged.connect(
                lambda state, todo_id=row["id"]: self._toggle_todo(todo_id, state)
            )
            item_layout.addWidget(checkbox, 1)
            edit = make_button("编辑")
            edit.setAccessibleName(f"编辑待办：{row['title']}")
            edit.clicked.connect(
                lambda checked=False, todo_id=row["id"], title=row["title"]:
                self._edit_todo(todo_id, title)
            )
            item_layout.addWidget(edit)
            delete = make_button("删除")
            delete.setAccessibleName(f"删除待办：{row['title']}")
            delete.clicked.connect(
                lambda checked=False, todo_id=row["id"]: self._delete_todo(todo_id)
            )
            item_layout.addWidget(delete)
            self.todo_list_layout.addWidget(task_card)
        self.todo_list_layout.addStretch()

    def _add_todo(self) -> None:
        title = self.todo_input.text().strip()
        if not title:
            return
        if len(title) > TODO_TITLE_LIMIT:
            if not isinstance(self, QWidget):
                raise TypeError("TodoPageMixin requires a QWidget host")
            QMessageBox.information(self, "内容过长", f"待办内容不能超过 {TODO_TITLE_LIMIT} 个字符。")
            return
        self.database.add_todo(title)
        self.todo_input.clear()
        self._refresh_todos()

    def _toggle_todo(self, todo_id: int, state: int) -> None:
        self.database.set_todo_done(
            todo_id, state == int(Qt.CheckState.Checked.value)
        )
        self._refresh_todos()

    def _edit_todo(self, todo_id: int, title: str) -> None:
        if not isinstance(self, QWidget):
            raise TypeError("TodoPageMixin requires a QWidget host")
        dialog = QInputDialog(self)
        dialog.setWindowTitle("编辑待办")
        dialog.setLabelText(f"待办内容（最多 {TODO_TITLE_LIMIT} 字）：")
        dialog.setTextValue(title)
        field = dialog.findChild(QLineEdit)
        if field is None:
            raise RuntimeError("编辑待办输入框未创建")
        configure_todo_input(field, max(TODO_TITLE_LIMIT, len(title)))
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        new_title = dialog.textValue().strip()
        if not new_title:
            QMessageBox.information(self, "需要填写内容", "请先输入待办内容。")
            return
        if len(new_title) > TODO_TITLE_LIMIT:
            QMessageBox.information(self, "内容过长", f"待办内容不能超过 {TODO_TITLE_LIMIT} 个字符。")
            return
        self.database.update_todo(todo_id, new_title)
        self._refresh_todos()

    def _delete_todo(self, todo_id: int) -> None:
        self.database.delete_todo(todo_id)
        self._refresh_todos()

    def _clear_completed_todos(self) -> None:
        self.database.clear_completed_todos()
        self._refresh_todos()
