"""Saved Patterns tab."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..library import Library, ValidationError
from ..generator import Layout
from ..models import Pattern
from ..render import export_reference_sheet, render_strip, render_wrapped
from .common import confirm, pattern_layout, pil_to_pixmap


class PatternsPage(QWidget):
    showClientMode = Signal()

    def __init__(self, library: Library, parent=None):
        super().__init__(parent)
        self.library = library
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.timeout.connect(lambda: self.select(self.list.currentRow()))
        self.patterns: list[Pattern] = []

        self.list = QListWidget()
        self.list.setIconSize(QSize(260, 40))
        self.list.setSpacing(4)
        self.list.currentRowChanged.connect(self.select)
        self.empty = QLabel("No saved patterns yet.\nMake one in Pattern Studio.")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setProperty("role", "hint")

        self.rename_btn = QPushButton("Rename…")
        self.rename_btn.clicked.connect(self.rename_clicked)
        self.delete_btn = QPushButton("Delete")
        self.delete_btn.clicked.connect(self.delete_clicked)
        self.export_btn = QPushButton("Export sheet…")
        self.export_btn.clicked.connect(self.export_clicked)
        self.client_btn = QPushButton("Show to client (F11)")
        self.client_btn.clicked.connect(self.showClientMode.emit)
        bar = QHBoxLayout()
        for b in (self.rename_btn, self.delete_btn, self.export_btn):
            bar.addWidget(b)
        bar.addStretch(1)
        bar.addWidget(self.client_btn)

        self.info = QLabel()
        self.info.setWordWrap(True)
        self.preview = QLabel()
        scroll = self.scroll = QScrollArea()
        scroll.setWidget(self.preview)
        scroll.setWidgetResizable(True)
        scroll.setMinimumHeight(150)
        self.steps = QPlainTextEdit()
        self.steps.setReadOnly(True)

        right = QVBoxLayout()
        right.addWidget(self.info)
        right.addWidget(scroll, 2)
        right.addWidget(self.steps, 3)
        body = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(self.list)
        left.addWidget(self.empty)
        body.addLayout(left, 2)
        body.addLayout(right, 3)
        root = QVBoxLayout(self)
        root.addLayout(bar)
        root.addLayout(body)
        self.refresh()

    def refresh(self):
        keep = self.current_id()
        self.patterns = self.library.list_patterns()
        self.list.blockSignals(True)
        self.list.clear()
        for p in self.patterns:
            text = f"{p.name}\n{p.wire_width_mm:g} mm wire · {p.motif}"
            if p.needs_attention:
                text = "⚠ " + text + "\nUses a stamp in the Trash"
            lay = pattern_layout(self.library, p)
            icon = QIcon()
            if lay and lay.placements:
                short = Layout(lay.wire_width_mm, 0, lay.spacing_mm, lay.placements[:9])
                short.wire_length_mm = short.used_length_mm
                icon = QIcon(pil_to_pixmap(render_strip(self.library, short, 6, numbers=False)))
            item = QListWidgetItem(icon, text)
            item.setData(Qt.UserRole, p.id)
            self.list.addItem(item)
        self.list.blockSignals(False)
        has = bool(self.patterns)
        self.empty.setVisible(not has)
        self.list.setVisible(has)
        row = next((i for i, p in enumerate(self.patterns) if p.id == keep), 0 if has else -1)
        self.list.setCurrentRow(row)
        self.select(row)

    def current_id(self) -> int | None:
        it = self.list.currentItem() if hasattr(self, "list") else None
        return it.data(Qt.UserRole) if it else None

    def current(self) -> Pattern | None:
        row = self.list.currentRow()
        return self.patterns[row] if 0 <= row < len(self.patterns) else None

    def select(self, row: int):
        if not self.library.is_open:
            return
        p = self.patterns[row] if 0 <= row < len(self.patterns) else None
        for b in (self.rename_btn, self.delete_btn, self.export_btn):
            b.setEnabled(p is not None)
        if not p:
            self.info.clear()
            self.preview.clear()
            self.steps.clear()
            return
        lay = pattern_layout(self.library, p)
        warn = ""
        if p.needs_attention:
            bad = [st.serial if st else "a deleted stamp" for st, _ in self.library.pattern_stamps(p)
                   if st is None or st.in_trash]
            warn = (f"<br><b style='color:#b00020'>⚠ Uses {', '.join(dict.fromkeys(bad))} "
                    f"(in the Trash or deleted) — restore it or remake this pattern.</b>")
        self.info.setText(
            f"<b>{p.name}</b> — {p.wire_width_mm:g} x {p.wire_length_mm:g} mm wire, "
            f"gap {p.spacing_mm:g} mm, {lay.strike_count if lay else 0} strikes{warn}"
        )
        if lay:
            ppm = max(6.0, min(24.0, 60 / p.wire_width_mm))
            img = render_wrapped(self.library, lay, ppm, self.scroll.viewport().width() - 30)
            self.preview.setPixmap(pil_to_pixmap(img))
            self.steps.setPlainText("\n".join(lay.steps()))

    # ------------------------------------------------------------ actions
    def _ask_text(self, title, label, default):
        return QInputDialog.getText(self, title, label, text=default)

    def _confirm(self, title, text) -> bool:
        return confirm(self, title, text)

    def _ask_save_path(self, default: str) -> str:
        path, _ = QFileDialog.getSaveFileName(self, "Export reference sheet", default,
                                              "PNG image (*.png);;PDF (*.pdf)")
        return path

    def _warn(self, title, text):
        QMessageBox.warning(self, title, text)

    def rename_clicked(self):
        p = self.current()
        if not p:
            return
        name, ok = self._ask_text("Rename pattern", "New name:", p.name)
        if ok:
            try:
                self.library.rename_pattern(p.id, name)
            except ValidationError as e:
                self._warn("Rename pattern", str(e))
                return
            self.refresh()

    def delete_clicked(self):
        p = self.current()
        if p and self._confirm("Delete pattern", f"Delete pattern “{p.name}”?\nStamps are not affected."):
            self.library.delete_pattern(p.id)
            self.refresh()

    def export_clicked(self):
        p = self.current()
        if not p:
            return
        lay = pattern_layout(self.library, p)
        path = self._ask_save_path(f"{p.name}.png")
        if path and lay:
            export_reference_sheet(self.library, path, p.name, lay, p.motif)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._resize_timer.start(150)  # re-wrap the preview to the new width
