import sqlite3
from datetime import datetime, timedelta

from PySide6.QtCore import QDateTime, Qt
from PySide6.QtWidgets import (
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from floatmate.database import Database
from floatmate.ui.widgets import (
    ElidedLabel, configure_character_limit, make_button, make_card, make_label,
)


EVENT_TITLE_LIMIT = 50


class SchedulePageMixin:
    database: Database
    agenda_preview_list: QVBoxLayout
    next_event_title: QLabel
    next_event_time: QLabel
    _reminder_dialog: QDialog | None
    _reminder_event: sqlite3.Row

    def _check_schedule_reminders(self) -> None:
        if self._reminder_dialog is not None:
            current = self.database.event_reminder(self._reminder_event["id"])
            if current is not None and dict(current) == dict(self._reminder_event):
                return
            self._reminder_dialog.finished.disconnect()
            self._reminder_dialog.close()
            self._reminder_dialog.deleteLater()
            self._reminder_dialog = None

        row = self.database.due_reminder(datetime.now())
        if row is None:
            return
        if not isinstance(self, QWidget):
            raise TypeError("SchedulePageMixin requires a QWidget host")
        self._reminder_event = row
        dialog = QDialog(self, Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint)
        dialog.setObjectName("scheduleReminder")
        dialog.setWindowTitle("日程提醒")
        dialog.setModal(False)
        dialog.setMinimumWidth(340)
        layout = QVBoxLayout(dialog)
        title = QLabel(row["title"])
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setWordWrap(True)
        title.setMaximumWidth(440)
        layout.addWidget(title)
        layout.addWidget(QLabel(f"开始时间：{row['starts_at']}"))
        hint = make_label("若超过开始时间，将不再提醒。", "subtle")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        buttons = QHBoxLayout()
        snooze = make_button("5 分钟后提醒")
        dismiss = make_button("知道了", primary=True)
        snooze.clicked.connect(lambda: dialog.done(2))
        dismiss.clicked.connect(dialog.accept)
        buttons.addWidget(snooze)
        buttons.addWidget(dismiss)
        layout.addLayout(buttons)
        self._reminder_dialog = dialog
        dialog.finished.connect(self._finish_schedule_reminder)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def _finish_schedule_reminder(self, result: int) -> None:
        dialog = self._reminder_dialog
        row = self._reminder_event
        self._reminder_dialog = None
        if dialog is not None:
            dialog.deleteLater()
        reminder_at = None
        if result == 2:
            snooze_at = datetime.now() + timedelta(minutes=5)
            if snooze_at <= datetime.fromisoformat(row["starts_at"]):
                reminder_at = snooze_at.isoformat(sep=" ")
        self.database.reschedule_reminder(row["id"], row["reminder_at"], reminder_at)
        self._check_schedule_reminders()

    def _build_calendar_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        heading = QHBoxLayout()
        heading.addWidget(make_label("日程安排", "sectionTitle"))
        heading.addStretch()
        heading.addWidget(make_label("提前 15 分钟提醒 · 数据保存在本机", "subtle"))
        layout.addLayout(heading)

        add_card = make_card()
        form = QHBoxLayout(add_card)
        form.setContentsMargins(14, 12, 14, 12)
        self.event_input = QLineEdit()
        configure_character_limit(self.event_input, EVENT_TITLE_LIMIT)
        self.event_input.setPlaceholderText("例如：和团队同步本周进展（最多 50 字）")
        form.addWidget(self.event_input, 1)
        self.event_datetime = QDateTimeEdit(QDateTime.currentDateTime().addSecs(3600))
        self.event_datetime.setDisplayFormat("yyyy-MM-dd HH:mm")
        self.event_datetime.setCalendarPopup(True)
        form.addWidget(self.event_datetime)
        add_event = make_button("＋ 添加日程", primary=True)
        add_event.clicked.connect(self._add_event)
        form.addWidget(add_event)
        layout.addWidget(add_card)
        layout.addWidget(make_label(
            "不足 15 分钟的日程保存后立即提醒；过去的日程不提醒。应用关闭期间不会提醒。",
            "subtle",
        ))

        list_card = make_card()
        list_layout = QVBoxLayout(list_card)
        list_layout.setContentsMargins(16, 14, 16, 14)
        self.event_list_scroll = QScrollArea()
        self.event_list_scroll.setWidgetResizable(True)
        self.event_list_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.event_list_scroll.viewport().setObjectName("eventListViewport")
        event_list_content = QWidget()
        event_list_content.setObjectName("eventListContent")
        self.event_list_layout = QVBoxLayout(event_list_content)
        self.event_list_layout.setContentsMargins(2, 2, 2, 2)
        self.event_list_layout.setSpacing(8)
        self.event_list_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.event_list_scroll.setWidget(event_list_content)
        list_layout.addWidget(self.event_list_scroll)
        layout.addWidget(list_card, 1)
        self._refresh_events()
        return page

    def _refresh_events(self) -> None:
        self.database.purge_expired_events(datetime.now())
        self._clear_layout(self.event_list_layout)
        rows = self.database.events()
        self._refresh_home_schedule(rows)
        if not rows:
            self.event_list_layout.addWidget(
                make_label("还没有日程，添加一条试试。", "subtle")
            )
            return

        for row in rows:
            self.event_list_layout.addWidget(
                self._event_row(row["title"], row["starts_at"], row["id"])
            )

    def _upcoming_events(self, rows: list[sqlite3.Row]) -> list[sqlite3.Row]:
        now = datetime.now()
        upcoming = [
            (datetime.fromisoformat(row["starts_at"]), row) for row in rows
        ]
        return [
            row for start, row in sorted(upcoming, key=lambda item: item[0])
            if start >= now
        ]

    def _refresh_home_schedule(self, rows: list[sqlite3.Row] | None = None) -> None:
        if rows is None:
            rows = self.database.events()
        upcoming = self._upcoming_events(rows)
        self._clear_layout(self.agenda_preview_list)
        self.next_event_title.setText(upcoming[0]["title"] if upcoming else "暂无日程")
        self.next_event_time.setText(
            upcoming[0]["starts_at"] if upcoming else "添加一个提醒，让安排更清晰"
        )

        for row in upcoming[:3]:
            self.agenda_preview_list.addWidget(
                self._event_row(row["title"], row["starts_at"], compact=True)
            )
        if not upcoming:
            self.agenda_preview_list.addWidget(
                make_label("暂无即将开始的日程。", "subtle")
            )

    @staticmethod
    def _clear_layout(layout: QVBoxLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()

    def _event_row(
        self,
        title: str,
        starts_at: str,
        event_id: int | None = None,
        compact: bool = False,
    ) -> QFrame:
        row = QFrame()
        row.setObjectName("surface")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(12, 8, 12, 8)
        time_label = QLabel(datetime.fromisoformat(starts_at).strftime("%m月%d日  %H:%M"))
        time_label.setObjectName("accent")
        time_label.setMinimumWidth(112)
        row_layout.addWidget(time_label)
        if compact:
            title_label = ElidedLabel(title)
        else:
            title_label = make_label(title)
            title_label.setTextFormat(Qt.TextFormat.PlainText)
            title_label.setWordWrap(True)
        row_layout.addWidget(title_label, 1)
        if event_id is not None and not compact:
            edit = make_button("编辑")
            edit.setAccessibleName(f"编辑日程：{title}")
            edit.clicked.connect(
                lambda checked=False, eid=event_id, old_title=title, old_time=starts_at:
                self._edit_event(eid, old_title, old_time)
            )
            row_layout.addWidget(edit)
            delete = make_button("删除")
            delete.setAccessibleName(f"删除日程：{title}")
            delete.clicked.connect(lambda: self._delete_event(event_id))
            row_layout.addWidget(delete)
        return row

    def _add_event(self) -> None:
        title = self.event_input.text().strip()
        if not title:
            if not isinstance(self, QWidget):
                raise TypeError("SchedulePageMixin requires a QWidget host")
            QMessageBox.information(self, "需要填写标题", "请先输入日程标题。")
            self.event_input.setFocus()
            return
        if len(title) > EVENT_TITLE_LIMIT:
            if not isinstance(self, QWidget):
                raise TypeError("SchedulePageMixin requires a QWidget host")
            QMessageBox.information(self, "标题过长", f"日程标题不能超过 {EVENT_TITLE_LIMIT} 个字符。")
            self.event_input.setFocus()
            return
        starts_at = self.event_datetime.dateTime().toString("yyyy-MM-dd HH:mm")
        self.database.add_event(title, starts_at)
        self.event_input.clear()
        self._refresh_events()
        self._check_schedule_reminders()

    def _edit_event(self, event_id: int, title: str, starts_at: str) -> None:
        if not isinstance(self, QWidget):
            raise TypeError("SchedulePageMixin requires a QWidget host")
        dialog = QDialog(self)
        dialog.setWindowTitle("编辑日程")
        dialog_layout = QVBoxLayout(dialog)

        dialog_layout.addWidget(QLabel(f"日程名称（最多 {EVENT_TITLE_LIMIT} 字）"))
        title_input = QLineEdit(dialog)
        title_input.setText(title)
        configure_character_limit(title_input, EVENT_TITLE_LIMIT, len(title))
        dialog_layout.addWidget(title_input)

        dialog_layout.addWidget(QLabel("开始时间"))
        datetime_input = QDateTimeEdit(dialog)
        datetime_input.setDisplayFormat("yyyy-MM-dd HH:mm")
        datetime_input.setCalendarPopup(True)
        current = QDateTime.fromString(starts_at, "yyyy-MM-dd HH:mm")
        datetime_input.setDateTime(
            current if current.isValid() else QDateTime.currentDateTime()
        )
        dialog_layout.addWidget(datetime_input)
        dialog_layout.addWidget(make_label(
            "提前 15 分钟提醒；不足 15 分钟立即提醒，过去的日程不提醒。",
            "subtle",
        ))

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel,
            parent=dialog,
        )

        def valid_title() -> bool:
            if not title_input.text().strip():
                QMessageBox.information(dialog, "需要填写标题", "请先输入日程标题。")
                title_input.setFocus()
                return False
            if len(title_input.text().strip()) > EVENT_TITLE_LIMIT:
                QMessageBox.information(dialog, "标题过长", f"日程标题不能超过 {EVENT_TITLE_LIMIT} 个字符。")
                title_input.setFocus()
                return False
            return True

        def accept_edit() -> None:
            if valid_title():
                dialog.accept()

        buttons.accepted.connect(accept_edit)
        buttons.rejected.connect(dialog.reject)
        dialog_layout.addWidget(buttons)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        if not valid_title():
            return
        new_title = title_input.text().strip()
        new_starts_at = datetime_input.dateTime().toString("yyyy-MM-dd HH:mm")
        self.database.update_event(event_id, new_title, new_starts_at)
        self._refresh_events()
        self._check_schedule_reminders()

    def _delete_event(self, event_id: int) -> None:
        self.database.delete_event(event_id)
        self._refresh_events()
        self._check_schedule_reminders()
