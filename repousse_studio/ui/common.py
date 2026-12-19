"""Small Qt helpers and the app style."""
from __future__ import annotations

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QMessageBox, QWidget

from ..generator import Layout, build_layout
from ..library import Library
from ..models import Pattern, Stamp
from ..render import make_layout, to_png_bytes

from .theme import ACCENT, stylesheet  # noqa: E402,F401

STYLE = stylesheet("light")


def pil_to_pixmap(img: Image.Image) -> QPixmap:
    pm = QPixmap()
    pm.loadFromData(to_png_bytes(img), "PNG")
    return pm


def stamp_pixmap(library: Library, stamp: Stamp, size: int = 140) -> QPixmap:
    pm = QPixmap(str(library.thumb_file(stamp)))
    if pm.isNull():
        return QPixmap()
    return pm.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)


def mark_primary(button) -> None:
    button.setProperty("primary", True)
    button.style().unpolish(button)
    button.style().polish(button)


def pattern_sequence(library: Library, pattern: Pattern) -> list[tuple[Stamp, int]]:
    """Stamps of a saved pattern that still exist (trashed ones are kept so the
    picture still shows; purged ones are skipped)."""
    return [(s, r) for s, r in library.pattern_stamps(pattern) if s is not None]


def pattern_layout(library: Library, pattern: Pattern) -> Layout | None:
    seq = pattern_sequence(library, pattern)
    if not seq:
        return None
    return make_layout(library, seq, pattern.wire_length_mm, pattern.spacing_mm,
                       pattern.wire_width_mm, pattern.fit)


def confirm(parent: QWidget, title: str, text: str) -> bool:
    return QMessageBox.question(parent, title, text) == QMessageBox.Yes
