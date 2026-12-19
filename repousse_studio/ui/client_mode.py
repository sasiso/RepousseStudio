"""Client mode: a clean full-screen showcase. No edit controls."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from ..library import Library
from ..render import render_preview
from .common import pattern_sequence, pil_to_pixmap


class ClientModeWindow(QWidget):
    closed = Signal()

    def __init__(self, library: Library, parent=None):
        super().__init__(parent, Qt.Window)
        self.library = library
        self.setWindowTitle("RepousseStudio — Client view")
        self.setStyleSheet("background: #111; color: #f3e6c4;")
        self.slides: list[tuple[str, str, QPixmap]] = []
        self.index = 0

        self.title = QLabel()
        self.title.setAlignment(Qt.AlignCenter)
        self.title.setStyleSheet("font-size: 30pt; font-weight: 600;")
        self.subtitle = QLabel()
        self.subtitle.setAlignment(Qt.AlignCenter)
        self.subtitle.setStyleSheet("font-size: 14pt; color: #b9ab8a;")
        self.image = QLabel()
        self.image.setAlignment(Qt.AlignCenter)
        self.counter = QLabel()
        self.counter.setAlignment(Qt.AlignCenter)
        self.counter.setStyleSheet("font-size: 12pt; color: #8a8170;")
        hint = QLabel("←  →  browse      Esc  exit")
        hint.setAlignment(Qt.AlignCenter)
        hint.setStyleSheet("font-size: 11pt; color: #9a8f78;")

        root = QVBoxLayout(self)
        root.setContentsMargins(40, 40, 40, 30)
        root.addWidget(self.title)
        root.addWidget(self.subtitle)
        root.addWidget(self.image, 1)
        root.addWidget(self.counter)
        root.addWidget(hint)
        self.load()

    def load(self):
        """Patterns first; if there are none, show the stamp faces."""
        self.slides = []
        for p in self.library.list_patterns():
            if p.needs_attention:  # can't be made right now: don't show it to clients
                continue
            seq = pattern_sequence(self.library, p)
            if not seq:
                continue
            img = render_preview(self.library, seq, p.wire_width_mm, p.spacing_mm,
                                 repeats=4, px_per_mm=max(20, 220 / p.wire_width_mm),
                                 background=None)
            self.slides.append((p.name, f"on {p.wire_width_mm:g} mm wire", pil_to_pixmap(img)))
        if not self.slides:
            for s in self.library.list_stamps():
                pm = QPixmap(str(self.library.image_file(s)))
                self.slides.append((s.display_name, f"{s.width_mm:g} mm pattern stamp", pm))
        self.index = 0
        self.show_slide()

    def show_slide(self):
        if not self.slides:
            self.title.setText("Designs coming soon")
            self.subtitle.setText("")
            self.image.clear()
            self.counter.clear()
            return
        name, sub, pm = self.slides[self.index]
        self.title.setText(name)
        self.subtitle.setText(sub)
        avail_w = max(300, self.width() - 100)
        avail_h = max(200, self.height() - 260)
        if not pm.isNull():
            self.image.setPixmap(pm.scaled(avail_w, avail_h, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self.counter.setText(f"{self.index + 1} / {len(self.slides)}")

    def next(self):
        if self.slides:
            self.index = (self.index + 1) % len(self.slides)
            self.show_slide()

    def prev(self):
        if self.slides:
            self.index = (self.index - 1) % len(self.slides)
            self.show_slide()

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key_Right, Qt.Key_Down, Qt.Key_Space, Qt.Key_PageDown):
            self.next()
        elif k in (Qt.Key_Left, Qt.Key_Up, Qt.Key_PageUp):
            self.prev()
        elif k in (Qt.Key_Escape, Qt.Key_F11):
            self.close()
        else:
            super().keyPressEvent(e)

    def mousePressEvent(self, e):
        # Tap right half → next, left half → previous (touch screens).
        if e.position().x() > self.width() / 2:
            self.next()
        else:
            self.prev()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.show_slide()

    def closeEvent(self, e):
        self.closed.emit()
        super().closeEvent(e)
