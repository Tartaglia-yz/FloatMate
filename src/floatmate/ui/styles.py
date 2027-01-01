APP_STYLE = """
* {
    font-family: "Noto Sans CJK SC", "Microsoft YaHei", sans-serif;
    color: #20313a;
    font-size: 13px;
}
QWidget#root {
    background: #f4f7f8;
    border: 1px solid #e5ecef;
    border-radius: 28px;
}
QWidget#root[collapsed="true"] {
    border-radius: 28px;
}
QDialog {
    background: #f4f7f8;
}
QFrame#topbar {
    background: #ffffff;
    border: none;
    border-bottom: 1px solid #eaf0f2;
    border-top-left-radius: 27px;
    border-top-right-radius: 27px;
}
QFrame#topbar[collapsed="true"] {
    border: none;
    border-radius: 27px;
}
QFrame#card, QFrame#surface {
    background: #ffffff;
    border: 1px solid #e7eef0;
    border-radius: 22px;
}
QFrame#surface {
    background: #f8fafb;
    border-radius: 17px;
}
QFrame#todoTask {
    background: #f7f9fa;
    border: 1px solid #e7eef0;
    border-radius: 16px;
}
QLabel#brand {
    color: #172a33;
    font-size: 17px;
    font-weight: 700;
}
QLabel#subtle, QLabel#hint {
    color: #586c75;
}
QLabel#hint {
    font-size: 12px;
}
QLabel#pageTitle {
    color: #1b3039;
    font-size: 21px;
    font-weight: 700;
}
QLabel#pageSubtitle {
    color: #586c75;
    font-size: 13px;
}
QLabel#dateBadge {
    color: #60747d;
    background: #ffffff;
    border: 1px solid #e6edef;
    border-radius: 14px;
    padding: 8px 12px;
}
QLabel#sectionTitle {
    font-size: 16px;
    font-weight: 700;
}
QLabel#metric {
    color: #1c3039;
    font-size: 30px;
    font-weight: 700;
}
QLabel#accent {
    color: #087f91;
    font-weight: 700;
}
QLabel#assistantTitle {
    color: #20313a;
    font-size: 16px;
    font-weight: 700;
}
QPushButton {
    background: #f2f6f7;
    color: #43565e;
    border: 1px solid transparent;
    border-radius: 12px;
    padding: 9px 14px;
}
QPushButton:hover {
    background: #e6f4f6;
    color: #087c91;
}
QPushButton:pressed {
    background: #d8edf0;
}
QPushButton:focus {
    border: 1px solid #087688;
}
QPushButton:disabled {
    background: #e9eef0;
    color: #9aa8ad;
}
QPushButton#primary {
    background: #087688;
    color: white;
    font-weight: 700;
}
QPushButton#primary:hover {
    background: #066474;
}
QPushButton#primary:disabled {
    background: #b9cdd1;
    color: #ffffff;
}
QPushButton#theme {
    min-width: 34px;
    max-width: 34px;
    min-height: 34px;
    max-height: 34px;
    padding: 0;
    font-size: 17px;
}
QPushButton#nav {
    background: transparent;
    color: #71828a;
    border-radius: 14px;
    padding: 10px 14px;
}
QPushButton#nav:checked {
    background: #e7f5f7;
    color: #087d91;
    font-weight: 700;
}
QPushButton#todoFilter {
    background: transparent;
    color: #71828a;
    padding: 8px 12px;
}
QPushButton#todoFilter:checked {
    background: #e7f5f7;
    color: #087d91;
    font-weight: 700;
}
QPushButton#saveConversation:checked {
    background: #e7f5f7;
    color: #087d91;
    font-weight: 700;
}
QLineEdit, QDateTimeEdit, QDateEdit, QSpinBox, QComboBox, QPlainTextEdit {
    background: #f8fafb;
    color: #20313a;
    border: 1px solid #e2eaed;
    border-radius: 12px;
    padding: 10px 13px;
    selection-background-color: #0b899c;
}
QLineEdit:focus, QDateTimeEdit:focus, QDateEdit:focus, QSpinBox:focus,
QComboBox:focus, QPlainTextEdit:focus {
    background: #ffffff;
    border: 1px solid #71b8c2;
    border-radius: 12px;
}
QFrame#monthStat {
    background: #f7f9fa;
    border: 1px solid #e8eef0;
    border-radius: 15px;
}
QLabel#monthMetric {
    color: #087f91;
    font-size: 18px;
    font-weight: 700;
}
QFrame#scheduleEventCard {
    background: #f8fafb;
    border: 1px solid #e5edef;
    border-left: 3px solid #0b899c;
    border-radius: 16px;
}
QLabel#scheduleEventTitle {
    color: #20313a;
    font-size: 14px;
    font-weight: 700;
}
QLabel#eventDetails {
    color: #586c75;
}
QCalendarWidget#scheduleCalendar {
    background: transparent;
    border: none;
}
QCalendarWidget#scheduleCalendar QTableView {
    background: #ffffff;
    alternate-background-color: #f8fafb;
    color: #20313a;
    border: none;
    gridline-color: #edf2f3;
    outline: none;
    selection-background-color: #e7f5f7;
    selection-color: #087d91;
}
QCalendarWidget#scheduleCalendar QTableView::item:selected {
    background: #e7f5f7;
    color: #087d91;
    border: none;
    outline: none;
}
QCalendarWidget#scheduleCalendar QTableView:disabled {
    color: #a4b3b9;
}
QCalendarWidget#scheduleCalendar QHeaderView::section {
    background: transparent;
    color: #71828a;
    border: none;
    padding: 5px 0;
    font-weight: 700;
}
QPushButton#calendarNav {
    min-width: 34px;
    max-width: 34px;
    min-height: 34px;
    max-height: 34px;
    padding: 0;
    font-size: 19px;
}
QPushButton#calendarToday {
    padding: 7px 12px;
}
QProgressBar {
    background: #e8eff1;
    border: none;
    border-radius: 3px;
}
QProgressBar::chunk {
    background: #36b89a;
    border-radius: 3px;
}
QScrollArea#chatHistory {
    background: #f8fafb;
    border: 1px solid #e7eef0;
    border-radius: 20px;
    padding: 12px;
}
QListWidget#conversationList {
    background: transparent;
    color: #20313a;
    border: none;
    outline: none;
}
QListWidget#conversationList::item {
    border-radius: 10px;
    padding: 10px;
}
QListWidget#conversationList::item:selected {
    background: #e7f5f7;
    color: #087d91;
}
QWidget#chatHistoryViewport, QWidget#chatHistoryContent {
    background: transparent;
}
QLabel#chatAssistantName {
    color: #087f91;
    font-weight: 700;
}
QLabel[chatRole="user"], QLabel[chatRole="assistant"] {
    color: #20313a;
    padding: 10px 12px;
    border: 1px solid transparent;
    border-top-left-radius: 16px;
    border-top-right-radius: 16px;
}
QLabel[chatRole="user"] {
    background: #e7f5f7;
    border-bottom-right-radius: 4px;
    border-bottom-left-radius: 16px;
}
QLabel[chatRole="assistant"] {
    background: #ffffff;
    border-color: #e8eef0;
    border-bottom-right-radius: 16px;
    border-bottom-left-radius: 4px;
}
QScrollArea#markdownBubbleScroll {
    background: #ffffff;
    border: 1px solid #e8eef0;
    border-top-left-radius: 16px;
    border-top-right-radius: 16px;
    border-bottom-right-radius: 16px;
    border-bottom-left-radius: 4px;
}
QLabel[chatRole="assistant"][insideScroll="true"] {
    background: transparent;
    border: none;
}
QCheckBox {
    spacing: 10px;
    color: #20313a;
}
QCheckBox[done="true"] {
    color: #60737c;
}
QCheckBox::indicator {
    width: 18px;
    height: 18px;
    border: 1px solid #c9d5d9;
    border-radius: 6px;
    background: #ffffff;
}
QCheckBox::indicator:checked {
    background: #0b899c;
    border-color: #0b899c;
}
QScrollArea {
    border: none;
    background: transparent;
}
QWidget#todoListViewport, QWidget#todoListContent,
QWidget#eventListViewport, QWidget#eventListContent {
    background: transparent;
}
"""

DARK_OVERRIDES = """
QDialog {
    background: #1b2227;
}
QWidget#root {
    background: #151a1e;
    border-color: #2a343a;
}
QFrame#topbar {
    background: #1b2227;
    border-bottom-color: #2a343a;
    border-top-left-radius: 27px;
    border-top-right-radius: 27px;
}
QFrame#card, QFrame#surface {
    background: #1e262b;
    border-color: #303b42;
}
QFrame#surface {
    background: #222c32;
}
QFrame#todoTask {
    background: #222b30;
    border-color: #303b42;
}
QLabel {
    color: #e1e9ed;
}
QLabel#assistantTitle {
    color: #e1e9ed;
}
QLabel#brand, QLabel#pageTitle, QLabel#metric {
    color: #edf4f6;
}
QLabel#subtle, QLabel#hint, QLabel#pageSubtitle {
    color: #adbbc2;
}
QLabel#dateBadge {
    color: #bdcbd1;
    background: #222b30;
    border-color: #344148;
}
QLabel#accent {
    color: #69c9ef;
}
QPushButton {
    background: #273238;
    color: #c8d6dc;
}
QPushButton:hover {
    background: #31434b;
    color: #8bdcff;
}
QPushButton:pressed {
    background: #3a515a;
}
QPushButton:focus {
    border-color: #75d2f5;
}
QPushButton:disabled {
    background: #252d32;
    color: #738087;
}
QPushButton#primary, QPushButton#primary:hover {
    background: #48c5ee;
    color: #082832;
}
QPushButton#primary:disabled {
    background: #46616b;
    color: #b8cbd2;
}
QPushButton#nav {
    background: transparent;
    color: #9eacb3;
}
QPushButton#nav:checked {
    background: #173746;
    color: #75d2f5;
}
QPushButton#todoFilter {
    background: transparent;
    color: #9eacb3;
}
QPushButton#todoFilter:checked {
    background: #173746;
    color: #75d2f5;
}
QPushButton#saveConversation:checked {
    background: #173746;
    color: #75d2f5;
}
QLineEdit, QDateTimeEdit, QDateEdit, QSpinBox, QComboBox, QPlainTextEdit {
    background: #171e22;
    color: #e1e9ed;
    border-color: #344148;
}
QLineEdit:focus, QDateTimeEdit:focus, QDateEdit:focus, QSpinBox:focus,
QComboBox:focus, QPlainTextEdit:focus {
    background: #1b2429;
    border-color: #48a9cb;
}
QFrame#monthStat {
    background: #222b30;
    border-color: #344148;
}
QLabel#monthMetric {
    color: #75d2f5;
}
QFrame#scheduleEventCard {
    background: #222c32;
    border-color: #344148;
    border-left-color: #48c5ee;
}
QLabel#scheduleEventTitle {
    color: #e1e9ed;
}
QLabel#eventDetails {
    color: #adbbc2;
}
QCalendarWidget#scheduleCalendar QTableView {
    background: #1b2429;
    alternate-background-color: #202a30;
    color: #e1e9ed;
    selection-background-color: #173746;
    selection-color: #75d2f5;
}
QCalendarWidget#scheduleCalendar QTableView::item:selected {
    background: #173746;
    color: #75d2f5;
}
QCalendarWidget#scheduleCalendar QTableView:disabled {
    color: #71828a;
}
QCalendarWidget#scheduleCalendar QHeaderView::section {
    color: #9eacb3;
}
QProgressBar {
    background: #344148;
}
QProgressBar::chunk {
    background: #35c796;
}
QScrollArea#chatHistory {
    background: #171e22;
    border-color: #303b42;
    color: #e1e9ed;
}
QListWidget#conversationList {
    color: #e1e9ed;
}
QListWidget#conversationList::item:selected {
    background: #173746;
    color: #75d2f5;
}
QWidget#chatHistoryViewport, QWidget#chatHistoryContent {
    background: transparent;
}
QLabel#chatAssistantName {
    color: #75d2f5;
}
QLabel[chatRole="user"], QLabel[chatRole="assistant"] {
    color: #e1e9ed;
}
QLabel[chatRole="user"] {
    background: #173746;
}
QLabel[chatRole="assistant"] {
    background: #222c32;
    border-color: #344148;
}
QScrollArea#markdownBubbleScroll {
    background: #222c32;
    border-color: #344148;
}
QLabel[chatRole="assistant"][insideScroll="true"] {
    background: transparent;
}
QCheckBox {
    color: #e1e9ed;
}
QCheckBox[done="true"] {
    color: #a7b6bd;
}
QCheckBox::indicator {
    background: #1b2429;
    border-color: #52616a;
    border-radius: 6px;
}
"""
