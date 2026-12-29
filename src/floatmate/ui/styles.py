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
QLineEdit, QDateTimeEdit, QSpinBox {
    background: #f8fafb;
    color: #20313a;
    border: 1px solid #e2eaed;
    border-radius: 12px;
    padding: 10px 13px;
    selection-background-color: #0b899c;
}
QLineEdit:focus, QDateTimeEdit:focus, QSpinBox:focus {
    background: #ffffff;
    border: 1px solid #71b8c2;
    border-radius: 12px;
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
QWidget#chatNavigation, QScrollArea#chatNavScroll,
QWidget#chatNavViewport, QWidget#chatNavContent {
    background: transparent;
    border: none;
}
QPushButton#chatNavMarker, QPushButton#chatNavArrow {
    background: transparent;
    color: #607981;
    border: none;
    padding: 0;
}
QPushButton#chatNavMarker:hover, QPushButton#chatNavArrow:hover {
    background: transparent;
    color: #087d91;
}
QPushButton#chatNavMarker:checked {
    background: transparent;
    color: #087d91;
}
QPushButton#chatNavMarker:pressed, QPushButton#chatNavArrow:pressed {
    background: transparent;
}
QPushButton#chatNavMarker:focus, QPushButton#chatNavArrow:focus {
    border: 1px solid #087d91;
}
QPushButton#chatNavArrow:disabled {
    color: #bdcbd0;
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
QWidget#root {
    background: #151a1e;
    border-color: #2a343a;
    border-radius: 28px;
}
QWidget#root[collapsed="true"] {
    border-radius: 28px;
}
QFrame#topbar {
    background: #1b2227;
    border-bottom-color: #2a343a;
    border-top-left-radius: 27px;
    border-top-right-radius: 27px;
}
QFrame#topbar[collapsed="true"] {
    border: none;
    border-radius: 27px;
}
QFrame#card, QFrame#surface {
    background: #1e262b;
    border-color: #303b42;
    border-radius: 22px;
}
QFrame#surface {
    background: #222c32;
    border-radius: 17px;
}
QFrame#todoTask {
    background: #222b30;
    border-color: #303b42;
    border-radius: 16px;
}
QLabel {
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
    border-radius: 14px;
}
QLabel#accent {
    color: #69c9ef;
}
QLabel#assistantTitle {
    color: #e1e9ed;
    font-size: 16px;
    font-weight: 700;
}
QPushButton {
    background: #273238;
    color: #c8d6dc;
    border-radius: 12px;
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
QPushButton#primary {
    border-radius: 12px;
}
QPushButton#nav {
    border-radius: 14px;
}
QLineEdit, QDateTimeEdit, QSpinBox {
    border-radius: 12px;
}
QLineEdit, QDateTimeEdit, QSpinBox {
    background: #171e22;
    color: #e1e9ed;
    border-color: #344148;
}
QLineEdit:focus, QDateTimeEdit:focus, QSpinBox:focus {
    background: #1b2429;
    border-color: #48a9cb;
}
QProgressBar {
    background: #344148;
}
QScrollArea#chatHistory {
    background: #171e22;
    border-color: #303b42;
    color: #e1e9ed;
    border-radius: 20px;
}
QListWidget#conversationList {
    color: #e1e9ed;
}
QListWidget#conversationList::item:selected {
    background: #173746;
    color: #75d2f5;
}
QPushButton#chatNavMarker, QPushButton#chatNavArrow {
    background: transparent;
    color: #adbbc2;
}
QPushButton#chatNavMarker:hover, QPushButton#chatNavArrow:hover {
    background: transparent;
    color: #75d2f5;
}
QPushButton#chatNavMarker:checked {
    background: transparent;
    color: #75d2f5;
}
QPushButton#chatNavMarker:pressed, QPushButton#chatNavArrow:pressed {
    background: transparent;
}
QPushButton#chatNavMarker:focus, QPushButton#chatNavArrow:focus {
    border-color: #75d2f5;
}
QPushButton#chatNavArrow:disabled {
    background: transparent;
    color: #52616a;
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
