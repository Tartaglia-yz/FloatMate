from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QResizeEvent, QValidator
from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton, QFrame, QSizePolicy, QWidget


class CharacterLimitValidator(QValidator):
    def __init__(self, limit: int, parent: QWidget) -> None:
        super().__init__(parent)
        self.limit = limit

    def validate(self, text: str, position: int) -> tuple[QValidator.State, str, int]:
        state = (
            QValidator.State.Acceptable
            if len(text) <= self.limit
            else QValidator.State.Invalid
        )
        return state, text, position


def configure_character_limit(field: QLineEdit, limit: int, initial_limit: int | None = None) -> None:
    initial_limit = max(limit, initial_limit or limit)
    # Qt counts UTF-16 code units; the validator counts Python Unicode characters.
    field.setMaxLength(initial_limit * 2)
    validator = CharacterLimitValidator(initial_limit, field)
    field.setValidator(validator)
    if initial_limit > limit:
        def enforce_limit(text: str) -> None:
            if len(text) <= limit:
                validator.limit = limit
                field.textChanged.disconnect(enforce_limit)

        field.textChanged.connect(enforce_limit)


class ElidedLabel(QLabel):
    def __init__(self, text: str, name: str | None = None) -> None:
        super().__init__()
        self._full_text = ""
        if name:
            self.setObjectName(name)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def setText(self, text: str) -> None:
        self._full_text = text
        self.setToolTip(text)
        self.setAccessibleName(text)
        self._update_elided_text()

    def _update_elided_text(self) -> None:
        single_line = " ".join(self._full_text.splitlines())
        text = self.fontMetrics().elidedText(
            single_line, Qt.TextElideMode.ElideRight, max(0, self.contentsRect().width())
        )
        super().setText(text)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._update_elided_text()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._update_elided_text()


def make_card() -> QFrame:
    card = QFrame()
    card.setObjectName("card")
    return card


def make_label(text: str, name: str | None = None) -> QLabel:
    label = QLabel(text)
    if name:
        label.setObjectName(name)
    return label


def make_button(text: str, primary: bool = False) -> QPushButton:
    button = QPushButton(text)
    if primary:
        button.setObjectName("primary")
    return button
