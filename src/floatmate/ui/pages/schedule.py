from datetime import date, datetime, timedelta

from PySide6.QtCore import QDate, QDateTime, Qt
from PySide6.QtGui import QColor, QFont, QTextCharFormat
from PySide6.QtWidgets import (
    QCalendarWidget,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDateTimeEdit,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QLayout,
    QMessageBox,
    QPlainTextEdit,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from floatmate.database import Database, EventOccurrence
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
    _reminder_event: EventOccurrence

    def _check_schedule_reminders(self) -> None:
        if self._reminder_dialog is not None:
            current = self.database.event_reminder(
                self._reminder_event["id"],
                self._reminder_event.get("occurrence_start"),
            )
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
        expected_at = row["reminder_at"]
        if expected_at is None:
            raise RuntimeError("A due reminder must have a scheduled reminder time.")
        self.database.reschedule_reminder(
            row["id"],
            expected_at,
            reminder_at,
            row.get("occurrence_start"),
        )
        self._check_schedule_reminders()

    def _build_calendar_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        heading = QHBoxLayout()
        title_block = QVBoxLayout()
        title_block.setSpacing(2)
        title_block.addWidget(make_label("日程安排", "pageTitle"))
        title_block.addWidget(
            make_label("浏览整月概况，聚焦本周计划。", "pageSubtitle")
        )
        heading.addLayout(title_block, 1)
        add_event = make_button("＋ 新增日程", primary=True)
        add_event.setObjectName("primary")
        add_event.clicked.connect(lambda: self._add_event())
        heading.addWidget(add_event, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(heading)

        columns = QHBoxLayout()
        columns.setSpacing(12)

        calendar_card = make_card()
        calendar_layout = QVBoxLayout(calendar_card)
        calendar_layout.setContentsMargins(12, 12, 12, 12)
        calendar_layout.setSpacing(6)
        calendar_toolbar = QHBoxLayout()
        self.calendar_previous_button = make_button("‹")
        self.calendar_previous_button.setObjectName("calendarNav")
        self.calendar_previous_button.setAccessibleName("上个月")
        self.calendar_previous_button.clicked.connect(
            lambda: self._change_calendar_month(-1)
        )
        self.calendar_month_label = make_label("", "sectionTitle")
        self.calendar_today_button = make_button("今天")
        self.calendar_today_button.setObjectName("calendarToday")
        self.calendar_today_button.clicked.connect(self._go_to_today)
        self.calendar_next_button = make_button("›")
        self.calendar_next_button.setObjectName("calendarNav")
        self.calendar_next_button.setAccessibleName("下个月")
        self.calendar_next_button.clicked.connect(
            lambda: self._change_calendar_month(1)
        )
        calendar_toolbar.addWidget(self.calendar_previous_button)
        calendar_toolbar.addWidget(self.calendar_month_label)
        calendar_toolbar.addStretch(1)
        calendar_toolbar.addWidget(self.calendar_today_button)
        calendar_toolbar.addWidget(self.calendar_next_button)
        calendar_layout.addLayout(calendar_toolbar)

        self.schedule_calendar = QCalendarWidget()
        self.schedule_calendar.setObjectName("scheduleCalendar")
        self.schedule_calendar.setNavigationBarVisible(False)
        self.schedule_calendar.setGridVisible(False)
        self.schedule_calendar.setFirstDayOfWeek(Qt.DayOfWeek.Monday)
        for day in (Qt.DayOfWeek.Saturday, Qt.DayOfWeek.Sunday):
            self.schedule_calendar.setWeekdayTextFormat(day, QTextCharFormat())
        self.schedule_calendar.setVerticalHeaderFormat(
            QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader
        )
        self.schedule_calendar.setFixedHeight(196)
        self.schedule_calendar.setMinimumWidth(240)
        today = QDate.currentDate()
        self.schedule_calendar.setCurrentPage(today.year(), today.month())
        self.schedule_calendar.setSelectedDate(today)
        self.selected_schedule_date = today
        self._highlighted_calendar_dates: set[QDate] = set()
        self.schedule_calendar.clicked.connect(self._select_schedule_day)
        self.schedule_calendar.currentPageChanged.connect(
            self._schedule_calendar_page_changed
        )
        self.calendar_month_label.setText(self._calendar_month_text())
        statistics = QHBoxLayout()
        statistics.setSpacing(8)
        self.month_event_count, self.month_event_count_value = self._month_stat(
            "0", "场日程"
        )
        self.month_active_days, self.month_active_days_value = self._month_stat(
            "0", "安排天数"
        )
        self.month_total_time, self.month_total_time_value = self._month_stat(
            "0 分钟", "总时长"
        )
        statistics.addWidget(self.month_event_count, 1)
        statistics.addWidget(self.month_active_days, 1)
        statistics.addWidget(self.month_total_time, 1)
        calendar_layout.addLayout(statistics)
        calendar_layout.addWidget(self.schedule_calendar)
        columns.addWidget(calendar_card, 4)

        week_card = make_card()
        week_layout = QVBoxLayout(week_card)
        week_layout.setContentsMargins(16, 14, 16, 14)
        week_layout.setSpacing(10)
        week_heading = QHBoxLayout()
        self.selected_day_heading = make_label("本周日程", "sectionTitle")
        self.selected_day_count = make_label("", "subtle")
        week_heading.addWidget(self.selected_day_heading)
        week_heading.addStretch(1)
        week_heading.addWidget(self.selected_day_count)
        week_layout.addLayout(week_heading)
        week_navigation = QHBoxLayout()
        self.week_previous_button = make_button("‹")
        self.week_previous_button.setObjectName("calendarNav")
        self.week_previous_button.setAccessibleName("上一周")
        self.week_previous_button.clicked.connect(
            lambda: self._shift_selected_week(-7)
        )
        self.week_range_label = make_label("", "subtle")
        self.week_today_button = make_button("本周")
        self.week_today_button.clicked.connect(self._go_to_today)
        self.week_next_button = make_button("›")
        self.week_next_button.setObjectName("calendarNav")
        self.week_next_button.setAccessibleName("下一周")
        self.week_next_button.clicked.connect(
            lambda: self._shift_selected_week(7)
        )
        week_navigation.addWidget(self.week_previous_button)
        week_navigation.addWidget(self.week_range_label, 1)
        week_navigation.addWidget(self.week_today_button)
        week_navigation.addWidget(self.week_next_button)
        week_layout.addLayout(week_navigation)

        self.event_list_scroll = QScrollArea()
        self.event_list_scroll.setWidgetResizable(True)
        self.event_list_scroll.setMinimumHeight(220)
        self.event_list_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.event_list_scroll.viewport().setObjectName("eventListViewport")
        event_list_content = QWidget()
        event_list_content.setObjectName("eventListContent")
        self.event_list_layout = QVBoxLayout(event_list_content)
        self.event_list_layout.setContentsMargins(2, 4, 4, 4)
        self.event_list_layout.setSpacing(12)
        self.event_list_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.event_list_scroll.setWidget(event_list_content)
        week_layout.addWidget(self.event_list_scroll, 1)
        columns.addWidget(week_card, 7)
        layout.addLayout(columns, 1)
        self._refresh_events()
        return page

    @staticmethod
    def _month_stat(value: str, caption: str) -> tuple[QFrame, QLabel]:
        card = QFrame()
        card.setObjectName("monthStat")
        stat_layout = QVBoxLayout(card)
        stat_layout.setContentsMargins(8, 8, 7, 8)
        stat_layout.setSpacing(2)
        value_label = make_label(value, "monthMetric")
        value_label.setObjectName("monthMetric")
        caption_label = make_label(caption, "subtle")
        caption_label.setWordWrap(True)
        stat_layout.addWidget(value_label)
        stat_layout.addWidget(caption_label)
        return card, value_label

    def _calendar_month_text(self) -> str:
        return f"{self.schedule_calendar.yearShown()}年{self.schedule_calendar.monthShown()}月"

    def _change_calendar_month(self, amount: int) -> None:
        selected_day = self.selected_schedule_date.day()
        first = QDate(
            self.schedule_calendar.yearShown(),
            self.schedule_calendar.monthShown(),
            1,
        ).addMonths(amount)
        selected = QDate(
            first.year(),
            first.month(),
            min(selected_day, first.daysInMonth()),
        )
        self.schedule_calendar.setCurrentPage(first.year(), first.month())
        self.selected_schedule_date = selected
        self.schedule_calendar.setSelectedDate(selected)
        self._refresh_calendar_marks()
        self._refresh_month_statistics()
        self._refresh_week_agenda()

    def _go_to_today(self) -> None:
        today = QDate.currentDate()
        self.schedule_calendar.setCurrentPage(today.year(), today.month())
        self.selected_schedule_date = today
        self.schedule_calendar.setSelectedDate(today)
        self._refresh_calendar_marks()
        self._refresh_month_statistics()
        self._refresh_week_agenda()

    def _refresh_events(self) -> None:
        self._refresh_home_schedule(self.database.upcoming_events(datetime.now()))
        self._refresh_calendar_marks()
        self._refresh_month_statistics()
        self._refresh_week_agenda()

    def _refresh_calendar_marks(self) -> None:
        for marked_date in self._highlighted_calendar_dates:
            self.schedule_calendar.setDateTextFormat(marked_date, QTextCharFormat())
        first = QDate(self.schedule_calendar.yearShown(), self.schedule_calendar.monthShown(), 1)
        month_start = datetime.combine(
            date(first.year(), first.month(), first.day()), datetime.min.time()
        )
        next_month = first.addMonths(1)
        month_end = datetime.combine(
            date(next_month.year(), next_month.month(), next_month.day()),
            datetime.min.time(),
        )
        rows = self.database.events_between(month_start, month_end)
        days = {
            QDate.fromString(str(row["starts_at"])[:10], "yyyy-MM-dd")
            for row in rows
        }
        format_with_events = QTextCharFormat()
        format_with_events.setFontWeight(QFont.Weight.Bold)
        dark = bool(getattr(self, "_dark_mode", False))
        format_with_events.setForeground(QColor("#69c9ef" if dark else "#087f91"))
        for event_date in days:
            self.schedule_calendar.setDateTextFormat(event_date, format_with_events)
        self._highlighted_calendar_dates = days

    def _refresh_month_statistics(self) -> None:
        first = QDate(
            self.schedule_calendar.yearShown(),
            self.schedule_calendar.monthShown(),
            1,
        )
        month_start = datetime(
            first.year(), first.month(), first.day()
        )
        next_month = first.addMonths(1)
        month_end = datetime(next_month.year(), next_month.month(), next_month.day())
        rows = self.database.events_between(month_start, month_end)
        active_days = {
            datetime.fromisoformat(str(row["starts_at"])).date() for row in rows
        }
        duration_minutes = sum(int(row["duration_minutes"]) for row in rows)
        self.month_event_count_value.setText(str(len(rows)))
        self.month_active_days_value.setText(str(len(active_days)))
        hours, minutes = divmod(duration_minutes, 60)
        self.month_total_time_value.setText(
            f"{hours} 小时 {minutes} 分钟"
            if hours and minutes
            else f"{hours} 小时"
            if hours
            else f"{minutes} 分钟"
        )

    def _refresh_week_agenda(self) -> None:
        self._clear_layout(self.event_list_layout)
        selected = date(
            self.selected_schedule_date.year(),
            self.selected_schedule_date.month(),
            self.selected_schedule_date.day(),
        )
        week_start = selected - timedelta(days=selected.weekday())
        week_end = week_start + timedelta(days=7)
        self.week_range_label.setText(
            f"{week_start.strftime('%m月%d日')} — "
            f"{(week_end - timedelta(days=1)).strftime('%m月%d日')}"
        )
        rows = self.database.events_between(
            datetime.combine(week_start, datetime.min.time()),
            datetime.combine(week_end, datetime.min.time()),
        )
        self.selected_day_count.setText(f"{len(rows)} 条安排")
        if not rows:
            self.event_list_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            is_past = selected < date.today()
            empty_title = make_label(
                "本周没有安排日程" if is_past else "本周还没有日程", "sectionTitle"
            )
            self.event_list_layout.addWidget(empty_title, 0, Qt.AlignmentFlag.AlignHCenter)
            if not is_past:
                add_selected_day = make_button("添加本周日程", primary=True)
                add_selected_day.clicked.connect(self._prepare_add_for_selected_day)
                self.event_list_layout.addWidget(
                    add_selected_day, 0, Qt.AlignmentFlag.AlignHCenter
                )
            return
        self.event_list_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        grouped: dict[date, list[EventOccurrence]] = {}
        for row in rows:
            day = datetime.fromisoformat(str(row["starts_at"])).date()
            grouped.setdefault(day, []).append(row)
        day = week_start
        while day < week_end:
            day_rows = grouped.get(day)
            if day_rows:
                today = day == date.today()
                heading = QHBoxLayout()
                weekday = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][day.weekday()]
                day_label = make_label(
                    f"{weekday} · {day.strftime('%m月%d日')}"
                    + (" · 今天" if today else ""),
                    "sectionTitle",
                )
                heading.addWidget(day_label)
                heading.addStretch(1)
                heading.addWidget(make_label(f"{len(day_rows)} 条", "subtle"))
                self.event_list_layout.addLayout(heading)
                for row in day_rows:
                    self.event_list_layout.addWidget(self._week_event_card(row))
            day += timedelta(days=1)

    def _week_event_card(self, row: EventOccurrence) -> QFrame:
        card = QFrame()
        card.setObjectName("scheduleEventCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(14, 12, 14, 12)
        card_layout.setSpacing(7)

        title_row = QHBoxLayout()
        title = make_label(str(row["title"]))
        title.setObjectName("scheduleEventTitle")
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setWordWrap(True)
        title_row.addWidget(title, 1)
        edit = make_button("编辑")
        if row["recurrence"] != "none":
            edit.setText("编辑本次")
        edit.setAccessibleName(f"编辑日程：{row['title']}")
        if row["recurrence"] != "none":
            edit.setAccessibleName(f"编辑本次重复日程：{row['title']}")
        edit.clicked.connect(
            lambda checked=False, event=row: self._edit_event(
                int(event["id"]),
                str(event["title"]),
                str(event["starts_at"]),
                int(event["duration_minutes"]),
                str(event["recurrence"]),
                str(event["occurrence_start"]),
                str(event.get("details", "")),
            )
        )
        title_row.addWidget(edit)
        delete = make_button("删除")
        delete.setAccessibleName(f"删除日程：{row['title']}")
        if row["recurrence"] != "none":
            delete.setText("删除本次")
            delete.setAccessibleName(f"删除本次重复日程：{row['title']}")
        delete.clicked.connect(
            lambda checked=False, event=row: self._delete_event(
                int(event["id"]), str(event["occurrence_start"])
            )
        )
        title_row.addWidget(delete)
        card_layout.addLayout(title_row)

        start = datetime.fromisoformat(str(row["starts_at"]))
        end = start + timedelta(minutes=int(row["duration_minutes"]))
        end_text = end.strftime("%H:%M")
        if end.date() != start.date():
            end_text = f"{end.strftime('%m月%d日')} {end_text}"
        time_label = make_label(
            f"{start.strftime('%H:%M')} — {end_text}", "accent"
        )
        card_layout.addWidget(time_label)

        details = make_label(str(row.get("details", "")).strip() or "未添加详情", "subtle")
        details.setObjectName("eventDetails")
        details.setTextFormat(Qt.TextFormat.PlainText)
        details.setWordWrap(True)
        card_layout.addWidget(details)

        recurrence_text = {
            "daily": "每天重复",
            "weekly": "每周重复",
            "monthly": "每月重复",
        }.get(str(row["recurrence"]))
        if recurrence_text is not None:
            card_layout.addWidget(make_label(recurrence_text, "subtle"))
        return card

    def _select_schedule_day(self, selected: QDate) -> None:
        self.selected_schedule_date = selected
        self._refresh_week_agenda()

    def _prepare_add_for_selected_day(self) -> None:
        self._add_event(self.selected_schedule_date)

    def _shift_selected_week(self, days: int) -> None:
        selected = self.selected_schedule_date.addDays(days)
        if (
            selected.year() != self.schedule_calendar.yearShown()
            or selected.month() != self.schedule_calendar.monthShown()
        ):
            self.schedule_calendar.setCurrentPage(selected.year(), selected.month())
        self.selected_schedule_date = selected
        self.schedule_calendar.setSelectedDate(selected)
        self._refresh_week_agenda()

    def _schedule_calendar_page_changed(self, year: int, month: int) -> None:
        self.calendar_month_label.setText(self._calendar_month_text())
        self._refresh_calendar_marks()
        self._refresh_month_statistics()
        if (
            self.selected_schedule_date.year() != year
            or self.selected_schedule_date.month() != month
        ):
            self.selected_schedule_date = QDate(
                year,
                month,
                min(self.selected_schedule_date.day(), QDate(year, month, 1).daysInMonth()),
            )
            self.schedule_calendar.setSelectedDate(self.selected_schedule_date)
            self._refresh_week_agenda()

    def _upcoming_events(
        self, rows: list[EventOccurrence]
    ) -> list[EventOccurrence]:
        now = datetime.now()
        upcoming = [
            (datetime.fromisoformat(row["starts_at"]), row) for row in rows
        ]
        return [
            row for start, row in sorted(upcoming, key=lambda item: item[0])
            if start >= now
        ]

    def _refresh_home_schedule(
        self, rows: list[EventOccurrence] | None = None
    ) -> None:
        if rows is None:
            rows = self.database.upcoming_events(datetime.now())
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
    def _clear_layout(layout: QLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
            elif item.layout():
                SchedulePageMixin._clear_layout(item.layout())

    def _event_row(
        self,
        title: str,
        starts_at: str,
        event_id: int | None = None,
        compact: bool = False,
        duration_minutes: int = 30,
        recurrence: str = "none",
        occurrence_start: str | None = None,
    ) -> QFrame:
        row = QFrame()
        row.setObjectName("surface")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(12, 8, 12, 8)
        start = datetime.fromisoformat(starts_at)
        time_text = (
            start.strftime("%H:%M")
            if not compact
            else start.strftime("%m月%d日  %H:%M")
        )
        time_label = QLabel(time_text)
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
        if not compact:
            recurrence_text = {
                "daily": "每天",
                "weekly": "每周",
                "monthly": "每月",
            }.get(recurrence)
            details = f"{duration_minutes} 分钟"
            if recurrence_text is not None:
                details = f"{details} · {recurrence_text}"
            row_layout.addWidget(make_label(details, "subtle"))
        if event_id is not None and not compact:
            edit = make_button("编辑")
            edit.setAccessibleName(f"编辑日程：{title}")
            if recurrence != "none":
                edit.setText("编辑本次")
                edit.setAccessibleName(f"编辑本次重复日程：{title}")
            edit.clicked.connect(
                lambda checked=False, eid=event_id, old_title=title, old_time=starts_at,
                duration=duration_minutes, rule=recurrence, occurrence=occurrence_start:
                self._edit_event(
                    eid, old_title, old_time, duration, rule, occurrence
                )
            )
            row_layout.addWidget(edit)
            delete = make_button("删除")
            delete.setAccessibleName(f"删除日程：{title}")
            if recurrence != "none":
                delete.setText("删除本次")
                delete.setAccessibleName(f"删除本次重复日程：{title}")
            delete.clicked.connect(
                lambda checked=False, eid=event_id, occurrence=occurrence_start:
                self._delete_event(eid, occurrence)
            )
            row_layout.addWidget(delete)
        return row

    def _add_event(self, event_date: QDate | None = None) -> None:
        if not isinstance(self, QWidget):
            raise TypeError("SchedulePageMixin requires a QWidget host")
        dialog = QDialog(self)
        dialog.setObjectName("eventDialog")
        dialog.setWindowTitle("新增日程")
        dialog.setMinimumWidth(420)
        dialog_layout = QVBoxLayout(dialog)
        dialog_layout.setContentsMargins(22, 20, 22, 18)
        dialog_layout.setSpacing(12)
        dialog_layout.addWidget(make_label("安排一件新日程", "sectionTitle"))

        form = QFormLayout()
        form.setVerticalSpacing(10)
        title_input = QLineEdit(dialog)
        title_input.setObjectName("eventTitleInput")
        title_input.setPlaceholderText("例如：产品需求同步")
        configure_character_limit(title_input, EVENT_TITLE_LIMIT)
        form.addRow("日程名称", title_input)

        details_input = QPlainTextEdit(dialog)
        details_input.setObjectName("eventDetailsInput")
        details_input.setPlaceholderText("补充地点、议题或其他说明（选填）")
        details_input.setFixedHeight(82)
        form.addRow("详情", details_input)

        datetime_input = QDateTimeEdit(dialog)
        datetime_input.setObjectName("eventStartInput")
        datetime_input.setDisplayFormat("yyyy-MM-dd HH:mm")
        datetime_input.setCalendarPopup(True)
        initial = QDateTime.currentDateTime().addSecs(3600)
        if event_date is not None:
            initial = QDateTime(event_date, initial.time())
        datetime_input.setDateTime(initial)
        form.addRow("开始时间", datetime_input)

        duration_input = QSpinBox(dialog)
        duration_input.setObjectName("eventDurationInput")
        duration_input.setRange(15, 1440)
        duration_input.setSingleStep(15)
        duration_input.setValue(30)
        duration_input.setSuffix(" 分钟")
        duration_input.setToolTip("日程持续时间（15 分钟至 24 小时）")
        form.addRow("持续时间", duration_input)

        recurrence_input = QComboBox(dialog)
        recurrence_input.setObjectName("eventRecurrenceInput")
        recurrence_input.addItem("不重复", "none")
        recurrence_input.addItem("每天", "daily")
        recurrence_input.addItem("每周", "weekly")
        recurrence_input.addItem("每月", "monthly")
        form.addRow("重复", recurrence_input)

        recurrence_end = QWidget(dialog)
        recurrence_end_layout = QHBoxLayout(recurrence_end)
        recurrence_end_layout.setContentsMargins(0, 0, 0, 0)
        recurrence_end_enabled = QCheckBox("设置结束日期", recurrence_end)
        recurrence_end_date = QDateEdit(
            datetime_input.dateTime().date().addMonths(1), recurrence_end
        )
        recurrence_end_date.setCalendarPopup(True)
        recurrence_end_date.setDisplayFormat("yyyy-MM-dd")
        recurrence_end_date.setMinimumDate(datetime_input.dateTime().date())
        recurrence_end_date.setVisible(False)
        recurrence_end_enabled.toggled.connect(recurrence_end_date.setVisible)
        datetime_input.dateChanged.connect(recurrence_end_date.setMinimumDate)
        recurrence_end_layout.addWidget(recurrence_end_enabled)
        recurrence_end_layout.addWidget(recurrence_end_date)
        recurrence_end_layout.addStretch(1)
        recurrence_end.setVisible(False)
        recurrence_input.currentIndexChanged.connect(
            lambda: recurrence_end.setVisible(
                recurrence_input.currentData() != "none"
            )
        )
        form.addRow("", recurrence_end)
        dialog_layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel,
            parent=dialog,
        )

        def accept_add() -> None:
            title = title_input.text().strip()
            if not title:
                QMessageBox.information(dialog, "需要填写标题", "请先输入日程标题。")
                title_input.setFocus()
                return
            if len(title) > EVENT_TITLE_LIMIT:
                QMessageBox.information(
                    dialog, "标题过长", f"日程标题不能超过 {EVENT_TITLE_LIMIT} 个字符。"
                )
                title_input.setFocus()
                return
            if (
                recurrence_input.currentData() != "none"
                and recurrence_end_enabled.isChecked()
                and recurrence_end_date.date().toJulianDay()
                < datetime_input.dateTime().date().toJulianDay()
            ):
                QMessageBox.information(
                    dialog, "结束日期无效", "重复日程的结束日期不能早于开始日期。"
                )
                return
            dialog.accept()

        buttons.accepted.connect(accept_add)
        buttons.rejected.connect(dialog.reject)
        dialog_layout.addWidget(buttons)
        title_input.setFocus()
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        recurrence = str(recurrence_input.currentData())
        recurrence_until = (
            recurrence_end_date.date().toString("yyyy-MM-dd")
            if recurrence != "none" and recurrence_end_enabled.isChecked()
            else None
        )
        start_qdate = datetime_input.dateTime().date()
        self.database.add_event(
            title_input.text().strip(),
            datetime_input.dateTime().toString("yyyy-MM-dd HH:mm"),
            duration_input.value(),
            recurrence,
            recurrence_until,
            details_input.toPlainText().strip(),
        )
        if (
            self.schedule_calendar.yearShown() != start_qdate.year()
            or self.schedule_calendar.monthShown() != start_qdate.month()
        ):
            self.schedule_calendar.setCurrentPage(start_qdate.year(), start_qdate.month())
        self.selected_schedule_date = start_qdate
        self.schedule_calendar.setSelectedDate(start_qdate)
        self._refresh_events()
        self._check_schedule_reminders()

    def _edit_event(
        self,
        event_id: int,
        title: str,
        starts_at: str,
        duration_minutes: int = 30,
        recurrence: str = "none",
        occurrence_start: str | None = None,
        details: str = "",
    ) -> None:
        if not isinstance(self, QWidget):
            raise TypeError("SchedulePageMixin requires a QWidget host")
        dialog = QDialog(self)
        dialog.setObjectName("eventDialog")
        dialog.setWindowTitle("编辑日程")
        dialog.setMinimumWidth(420)
        dialog_layout = QVBoxLayout(dialog)
        dialog_layout.setContentsMargins(22, 20, 22, 18)
        dialog_layout.setSpacing(12)
        dialog_layout.addWidget(make_label("编辑日程", "sectionTitle"))
        form = QFormLayout()
        form.setVerticalSpacing(10)
        title_input = QLineEdit(dialog)
        title_input.setObjectName("eventTitleInput")
        title_input.setText(title)
        configure_character_limit(title_input, EVENT_TITLE_LIMIT, len(title))
        form.addRow("日程名称", title_input)

        details_input = QPlainTextEdit(dialog)
        details_input.setObjectName("eventDetailsInput")
        details_input.setPlainText(details)
        details_input.setPlaceholderText("补充地点、议题或其他说明（选填）")
        details_input.setFixedHeight(82)
        form.addRow("详情", details_input)

        datetime_input = QDateTimeEdit(dialog)
        datetime_input.setObjectName("eventStartInput")
        datetime_input.setDisplayFormat("yyyy-MM-dd HH:mm")
        datetime_input.setCalendarPopup(True)
        current = QDateTime.fromString(starts_at, "yyyy-MM-dd HH:mm")
        datetime_input.setDateTime(
            current if current.isValid() else QDateTime.currentDateTime()
        )
        form.addRow("开始时间", datetime_input)
        duration_input = QSpinBox(dialog)
        duration_input.setObjectName("eventDurationInput")
        duration_input.setRange(15, 1440)
        duration_input.setSingleStep(15)
        duration_input.setSuffix(" 分钟")
        duration_input.setValue(duration_minutes)
        form.addRow("持续时间", duration_input)
        dialog_layout.addLayout(form)
        if recurrence != "none":
            dialog_layout.addWidget(
                make_label("仅修改这一次，不影响该重复日程的其他日期。", "subtle")
            )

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
        if recurrence != "none" and occurrence_start is not None:
            self.database.update_event_occurrence(
                event_id,
                occurrence_start,
                new_title,
                new_starts_at,
                duration_input.value(),
                details_input.toPlainText().strip(),
            )
        else:
            self.database.update_event(
                event_id,
                new_title,
                new_starts_at,
                duration_input.value(),
                details_input.toPlainText().strip(),
            )
        new_date = datetime_input.dateTime().date()
        if (
            self.schedule_calendar.yearShown() != new_date.year()
            or self.schedule_calendar.monthShown() != new_date.month()
        ):
            self.schedule_calendar.setCurrentPage(new_date.year(), new_date.month())
        self.selected_schedule_date = new_date
        self.schedule_calendar.setSelectedDate(new_date)
        self._refresh_events()
        self._check_schedule_reminders()

    def _delete_event(
        self, event_id: int, occurrence_start: str | None = None
    ) -> None:
        if occurrence_start is None:
            self.database.delete_event(event_id)
        else:
            self.database.delete_event_occurrence(event_id, occurrence_start)
        self._refresh_events()
        self._check_schedule_reminders()
