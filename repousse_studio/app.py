"""Start the desktop app."""
from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from .library import Library
from .ui.common import STYLE
from .ui.main_window import MainWindow


def main(argv: list[str] | None = None) -> int:
    app = QApplication.instance() or QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("RepousseStudio")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    library = Library()
    win = MainWindow(library)
    win.show()
    code = app.exec()
    library.close()
    return code
