"""Light and dark themes. Both set an explicit palette, so the app looks the
same whatever Windows' own light/dark setting is."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

ACCENT = "#b8862b"

COLOURS = {
    "light": dict(window="#f4f2ee", base="#ffffff", alt="#f7f4ee", text="#1f1f1f",
                  button="#faf7f0", button_hover="#f1e7d0", border="#c9c2b4",
                  disabled="#a8a8a8", disabled_bg="#f2f2f2", hint="#6f6f6f",
                  serial="#3a3a3a", error="#b00020", drop_bg="#fffdf7", drop_border="#c9b88f",
                  highlight="#2f7bd6", primary_disabled="#d9c9a6"),
    "dark": dict(window="#1e1e1e", base="#262626", alt="#2c2c2c", text="#ececec",
                 button="#333333", button_hover="#3d3a33", border="#555048",
                 disabled="#7a7a7a", disabled_bg="#2a2a2a", hint="#a5a5a5",
                 serial="#f0e2bd", error="#ff6b7d", drop_bg="#242424", drop_border="#7a6a45",
                 highlight="#3a78c2", primary_disabled="#6b5a35"),
}


def resolve(name: str) -> str:
    """'system' → 'light' or 'dark' from the OS setting."""
    if name != "system":
        return name if name in COLOURS else "light"
    try:
        scheme = QGuiApplication.styleHints().colorScheme()
        return "dark" if scheme == Qt.ColorScheme.Dark else "light"
    except Exception:  # pragma: no cover - very old Qt
        return "light"


def stylesheet(name: str) -> str:
    c = COLOURS[resolve(name)]
    return f"""
QWidget {{ font-size: 11pt; }}
QPushButton {{ padding: 7px 16px; border-radius: 6px; border: 1px solid {c['border']};
              background: {c['button']}; color: {c['text']}; }}
QPushButton:hover {{ background: {c['button_hover']}; }}
QPushButton:disabled {{ color: {c['disabled']}; background: {c['disabled_bg']}; }}
QPushButton[primary="true"] {{ background: {ACCENT}; color: white; border: 1px solid #94691c;
                              font-weight: 600; }}
QPushButton[primary="true"]:hover {{ background: #a57620; }}
QPushButton[primary="true"]:disabled {{ background: {c['primary_disabled']}; color: #eeeeee; }}
QLineEdit, QComboBox {{ padding: 4px; min-height: 22px; }}
QDoubleSpinBox, QSpinBox {{ min-height: 26px; }}
QTabBar::tab {{ padding: 10px 22px; font-size: 12pt; }}
QTabBar::tab:selected {{ color: {ACCENT}; font-weight: 600; }}
QLabel[role="serial"] {{ font-size: 20pt; font-weight: 700; color: {c['serial']}; }}
QLabel[role="error"] {{ color: {c['error']}; }}
QLabel[role="hint"] {{ color: {c['hint']}; }}
QLabel[role="drop"] {{ border: 2px dashed {c['drop_border']}; border-radius: 10px;
                       background: {c['drop_bg']}; color: {c['hint']}; }}
"""


def palette(name: str) -> QPalette:
    c = COLOURS[resolve(name)]
    p = QPalette()
    for role, key in (
        (QPalette.Window, "window"), (QPalette.Base, "base"), (QPalette.AlternateBase, "alt"),
        (QPalette.Button, "button"), (QPalette.ToolTipBase, "base"),
    ):
        p.setColor(role, QColor(c[key]))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText, QPalette.ToolTipText):
        p.setColor(role, QColor(c["text"]))
    p.setColor(QPalette.PlaceholderText, QColor(c["hint"]))
    p.setColor(QPalette.Highlight, QColor(c["highlight"]))
    p.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    p.setColor(QPalette.BrightText, QColor(c["error"]))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, role, QColor(c["disabled"]))
    return p


def apply_theme(app: QApplication, name: str) -> str:
    """Apply a theme ('light', 'dark' or 'system'). Returns the theme used."""
    used = resolve(name)
    app.setStyle("Fusion")
    app.setPalette(palette(used))
    app.setStyleSheet(stylesheet(used))
    return used
