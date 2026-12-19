"""Stamps tab: big-thumbnail grid, instant search, drag photos in to add."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..library import Library
from ..models import Shape, Stamp
from .common import mark_primary, stamp_pixmap
from .stamp_dialog import StampDialog, image_paths_from_mime


class StampsPage(QWidget):
    stampTrashed = Signal(int, str)  # id, serial
    libraryChanged = Signal()
    demoRequested = Signal()
    trashRequested = Signal()

    def __init__(self, library: Library, parent=None):
        super().__init__(parent)
        self.library = library
        self.setAcceptDrops(True)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search serial, name or tag…   (Ctrl+F)")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.refresh)
        self.search.returnPressed.connect(self._open_exact_match)
        self.shape = QComboBox()
        self.shape.addItem("All shapes", None)
        for s in Shape:
            self.shape.addItem(s.label, s)
        self.shape.currentIndexChanged.connect(self.refresh)
        self.max_size = QDoubleSpinBox()
        self.max_size.setRange(0, 50)
        self.max_size.setDecimals(1)
        self.max_size.setSpecialValueText("Any size")
        self.max_size.setPrefix("≤ ")
        self.max_size.setSuffix(" mm")
        self.max_size.valueChanged.connect(self.refresh)
        self.sort = QComboBox()
        for label, key in (("Sort: serial", "serial"), ("Sort: size", "size"),
                           ("Sort: newest", "newest"), ("Sort: name", "name")):
            self.sort.addItem(label, key)
        self.sort.currentIndexChanged.connect(self.refresh)
        self.trash_btn = QPushButton("Trash")
        self.trash_btn.clicked.connect(self.trashRequested.emit)
        self.add_btn = QPushButton("+  Add stamp")
        mark_primary(self.add_btn)
        self.add_btn.clicked.connect(lambda: self.open_add_dialog())

        bar = QHBoxLayout()
        bar.addWidget(self.search, 3)
        bar.addWidget(self.shape)
        bar.addWidget(self.max_size)
        bar.addWidget(self.sort)
        bar.addWidget(self.trash_btn)
        bar.addWidget(self.add_btn)

        self.grid = QListWidget()
        self.grid.setViewMode(QListWidget.IconMode)
        self.grid.setIconSize(QSize(130, 130))
        self.grid.setGridSize(QSize(170, 205))
        self.grid.setResizeMode(QListWidget.Adjust)
        self.grid.setMovement(QListWidget.Static)
        self.grid.setWordWrap(True)
        self.grid.setUniformItemSizes(True)
        self.grid.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.grid.itemDoubleClicked.connect(lambda it: self.open_edit_dialog(it.data(Qt.UserRole)))
        self.grid.setContextMenuPolicy(Qt.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self._context_menu)

        # Shown when the library is empty.
        self.empty = QWidget()
        el = QVBoxLayout(self.empty)
        msg = QLabel("<h2>No stamps yet</h2>Add your first stamp, drop face photos anywhere "
                     "on this page, or load the demo set to try things out.")
        msg.setAlignment(Qt.AlignCenter)
        msg.setWordWrap(True)
        self.empty_add = QPushButton("+  Add first stamp")
        mark_primary(self.empty_add)
        self.empty_add.clicked.connect(lambda: self.open_add_dialog())
        self.demo_btn = QPushButton("Load demo stamps")
        self.demo_btn.clicked.connect(self.demoRequested.emit)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.empty_add)
        row.addWidget(self.demo_btn)
        row.addStretch(1)
        el.addStretch(1)
        el.addWidget(msg)
        el.addLayout(row)
        el.addStretch(2)

        self.no_match = QLabel("No stamps match. Clear the search or filters.")
        self.no_match.setAlignment(Qt.AlignCenter)
        self.no_match.setProperty("role", "hint")
        self.count = QLabel()
        self.count.setProperty("role", "hint")

        root = QVBoxLayout(self)
        root.addLayout(bar)
        root.addWidget(self.grid, 1)
        root.addWidget(self.empty, 1)
        root.addWidget(self.no_match)
        root.addWidget(self.count)
        self.refresh()

    # ------------------------------------------------------------ data
    def visible_stamps(self) -> list[Stamp]:
        max_size = self.max_size.value() or None
        stamps = self.library.list_stamps(self.search.text(), self.shape.currentData(), max_size)
        key = self.sort.currentData()
        if key == "serial":
            stamps.sort(key=lambda s: s.serial)
        elif key == "size":
            stamps.sort(key=lambda s: (s.size_mm, s.serial))
        elif key == "newest":
            stamps.sort(key=lambda s: -s.id)
        elif key == "name":
            stamps.sort(key=lambda s: (s.display_name.lower(), s.serial))
        return stamps

    def refresh(self, *_):
        stamps = self.visible_stamps()
        self.grid.clear()
        for s in stamps:
            text = f"{s.serial}\n{s.width_mm:g} x {s.height_mm:g} mm"
            if s.name:
                text += f"\n{s.name}"
            item = QListWidgetItem(QIcon(stamp_pixmap(self.library, s, 130)), text)
            item.setData(Qt.UserRole, s.id)
            item.setToolTip(f"{s.serial} · {s.shape.label} · {', '.join(s.tags)}")
            self.grid.addItem(item)
        total = self.library.count_stamps()
        self.empty.setVisible(total == 0)
        self.grid.setVisible(total > 0)
        self.no_match.setVisible(total > 0 and not stamps)
        n_trash = len(self.library.list_stamps(trash=True))
        self.trash_btn.setText(f"Trash ({n_trash})" if n_trash else "Trash")
        filtered = len(stamps) != total
        self.count.setText(
            f"Showing {len(stamps)} of {total} stamps" if filtered else f"{total} stamps"
        )

    def selected_ids(self) -> list[int]:
        return [it.data(Qt.UserRole) for it in self.grid.selectedItems()]

    def select_stamp(self, stamp_id: int):
        for i in range(self.grid.count()):
            it = self.grid.item(i)
            if it.data(Qt.UserRole) == stamp_id:
                self.grid.setCurrentItem(it)
                self.grid.scrollToItem(it)
                return

    # ------------------------------------------------------------ actions
    def _exec(self, dialog: QDialog) -> int:
        """Separate so tests can drive dialogs without a blocking event loop."""
        return dialog.exec()

    def open_add_dialog(self, photo: str | None = None) -> StampDialog:
        dlg = StampDialog(self.library, photo=photo, parent=self)
        dlg.stampSaved.connect(lambda s: (self.refresh(), self.select_stamp(s.id), self.libraryChanged.emit()))
        self._exec(dlg)
        return dlg

    def open_edit_dialog(self, stamp_id: int) -> StampDialog | None:
        stamp = self.library.get_stamp(stamp_id)
        if not stamp:
            return None
        dlg = StampDialog(self.library, stamp=stamp, parent=self)
        dlg.stampSaved.connect(lambda s: (self.refresh(), self.select_stamp(s.id), self.libraryChanged.emit()))
        self._exec(dlg)
        return dlg

    def delete_selected(self) -> list[int]:
        ids = self.selected_ids()
        for sid in ids:
            s = self.library.get_stamp(sid)
            self.library.trash_stamp(sid)
            self.stampTrashed.emit(sid, s.serial if s else "")
        if ids:
            self.refresh()
            self.libraryChanged.emit()
        return ids

    def _open_exact_match(self):
        s = self.library.find_by_serial(self.search.text())
        if s and not s.in_trash:
            self.open_edit_dialog(s.id)

    def _context_menu(self, pos):
        item = self.grid.itemAt(pos)
        if not item:
            return
        menu = QMenu(self)
        menu.addAction("Edit…", lambda: self.open_edit_dialog(item.data(Qt.UserRole)))
        menu.addAction("Move to Trash", self.delete_selected)
        menu.exec(self.grid.mapToGlobal(pos))

    # Drop photos anywhere on the page to add them one after another.
    def dragEnterEvent(self, e):
        if image_paths_from_mime(e.mimeData()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = image_paths_from_mime(e.mimeData())
        e.acceptProposedAction()
        for p in paths:
            dlg = self.open_add_dialog(photo=p)
            if not dlg.saved:  # user closed without saving → stop the batch
                break
