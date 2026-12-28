from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from floatmate.ui import FloatMateWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("FloatMate")
    app.setOrganizationName("FloatMate")
    app.setStyle("Fusion")

    window = FloatMateWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
