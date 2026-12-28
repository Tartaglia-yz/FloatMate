from PySide6.QtWidgets import QLabel, QPushButton, QFrame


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
