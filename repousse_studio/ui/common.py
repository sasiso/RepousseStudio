"""Small Qt helpers and the app style."""
from __future__ import annotations

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QMessageBox, QWidget

from ..generator import Layout, build_layout
from ..library import Library
from ..models import Pattern, Stamp
from ..render import to_png_bytes

ACCENT = "#b8862b"

STYLE = f"""
QWidget {{ font-size: 11pt; }}
QPushButton {{ padding: 7px 16px; border-radius: 6px; border: 1px solid #c9c2b4;
              background: #faf7f0; }}
QPushButton:hover {{ background: #f1e7d0; }}
QPushButton:disabled {{ color: #a8a8a8; background: #f2f2f2; }}
QPushButton[primary="true"] {{ background: {ACCENT}; color: white; border: 1px solid #94691c;
                              font-weight: 600; }}
QPushButton[primary="true"]:hover {{ background: #a57620; }}
QPushButton[primary="true"]:disabled {{ background: #d9c9a6; color: #f6f6f6; }}
QLineEdit, QComboBox {{ padding: 4px; min-height: 22px; }}
QDoubleSpinBox, QSpinBox {{ min-height: 26px; }}
QTabBar::tab {{ padding: 10px 22px; font-size: 12pt; }}
QTabBar::tab:selected {{ color: {ACCENT}; font-weight: 600; }}
QLabel[role="serial"] {{ font-size: 20pt; font-weight: 700; color: #3a3a3a; }}
QLabel[role="error"] {{ color: #b00020; }}
QLabel[role="hint"] {{ color: #777; }}
"""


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
    return build_layout(seq, pattern.wire_length_mm, pattern.spacing_mm, pattern.wire_width_mm)


def confirm(parent: QWidget, title: str, text: str) -> bool:
    return QMessageBox.question(parent, title, text) == QMessageBox.Yes
