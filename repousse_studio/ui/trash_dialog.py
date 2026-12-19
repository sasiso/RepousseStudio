"""Trash: restore stamps or delete them forever."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from ..library import Library
from .common import confirm, stamp_pixmap


class TrashDialog(QDialog):
    def __init__(self, library: Library, parent=None):
        super().__init__(parent)
        self.library = library
        self.changed = False
        self.setWindowTitle("Trash")
        self.resize(560, 480)
        self.list = QListWidget()
        self.list.setIconSize(QSize(64, 64))
        self.list.setSelectionMode(QListWidget.ExtendedSelection)
        self.note = QLabel("Serials of stamps deleted forever are never given to another stamp.")
        self.note.setProperty("role", "hint")
        self.note.setWordWrap(True)
        self.restore_btn = QPushButton("Restore")
        self.restore_btn.clicked.connect(self.restore_selected)
        self.purge_btn = QPushButton("Delete forever…")
        self.purge_btn.clicked.connect(self.purge_selected)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        bar = QHBoxLayout()
        bar.addWidget(self.restore_btn)
        bar.addWidget(self.purge_btn)
        bar.addStretch(1)
        bar.addWidget(close)
        root = QVBoxLayout(self)
        root.addWidget(self.list)
        root.addWidget(self.note)
        root.addLayout(bar)
        self.refresh()

    def refresh(self):
        self.list.clear()
        for s in self.library.list_stamps(trash=True):
            it = QListWidgetItem(QIcon(stamp_pixmap(self.library, s, 64)),
                                 f"{s.serial}  {s.name}\n{s.width_mm:g} x {s.height_mm:g} mm")
            it.setData(Qt.UserRole, s.id)
            self.list.addItem(it)
        empty = self.list.count() == 0
        self.restore_btn.setEnabled(not empty)
        self.purge_btn.setEnabled(not empty)

    def _ids(self) -> list[int]:
        return [it.data(Qt.UserRole) for it in self.list.selectedItems()]

    def _confirm(self, title, text) -> bool:
        return confirm(self, title, text)

    def restore_selected(self):
        for sid in self._ids():
            self.library.restore_stamp(sid)
            self.changed = True
        self.refresh()

    def purge_selected(self):
        ids = self._ids()
        affected = sorted({p.name for sid in ids for p in self.library.patterns_using(sid)})
        text = f"Delete {len(ids)} stamp(s) forever? This cannot be undone."
        if affected:
            text += "\n\nThese saved patterns use them and will need remaking:\n• " + "\n• ".join(affected)
        if ids and self._confirm("Delete forever", text):
            for sid in ids:
                self.library.purge_stamp(sid)
            self.changed = True
            self.refresh()
