"""Start the desktop app."""
from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from .library import Library
from .settings import Settings
from .ui.theme import apply_theme
from .ui.main_window import MainWindow


def main(argv: list[str] | None = None) -> int:
    app = QApplication.instance() or QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("RepousseStudio")
    library = Library()
    settings = Settings(library.data_dir)
    apply_theme(app, settings.get("theme"))
    win = MainWindow(library, settings)
    win.show()
    code = app.exec()
    library.close()
    return code
