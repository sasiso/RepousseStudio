"""Add / edit a stamp. Built for cataloguing hundreds of stamps quickly:
drop a photo, type the size, press Save & Next, engrave the big serial."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from ..library import Library, ValidationError, validate_image
from ..models import MAX_SIZE_MM, MIN_SIZE_MM, Shape, Stamp
from .common import mark_primary

IMAGE_FILTER = "Images (*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff)"
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff"}


def image_paths_from_mime(mime) -> list[str]:
    if not mime.hasUrls():
        return []
    out = []
    for url in mime.urls():
        if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in IMAGE_EXTS:
            out.append(str(Path(url.toLocalFile())))
    return out


class PhotoDrop(QLabel):
    """Shows the face photo; accepts an image dropped from Explorer."""

    photoDropped = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(260, 260)
        self.setStyleSheet("border: 2px dashed #c9b88f; border-radius: 10px; background: #fffdf7;")
        self.clear_photo()

    def clear_photo(self):
        self.setPixmap(QPixmap())
        self.setText("Drop the stamp face photo here\n\nor click Browse")

    def show_photo(self, path: str):
        pm = QPixmap(path)
        if pm.isNull():
            self.clear_photo()
            return
        self.setPixmap(pm.scaled(250, 250, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def dragEnterEvent(self, e):
        if image_paths_from_mime(e.mimeData()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = image_paths_from_mime(e.mimeData())
        if paths:
            self.photoDropped.emit(paths[0])
            e.acceptProposedAction()


class StampDialog(QDialog):
    stampSaved = Signal(object)  # Stamp

    def __init__(self, library: Library, stamp: Stamp | None = None,
                 photo: str | None = None, parent=None):
        super().__init__(parent)
        self.library = library
        self.stamp = stamp
        self.photo_path: str | None = None
        self.saved: list[Stamp] = []
        self.setWindowTitle("Edit stamp" if stamp else "Add stamp")
        self.setMinimumWidth(720)

        self.photo = PhotoDrop()
        self.photo.photoDropped.connect(self.set_photo)
        self.browse_btn = QPushButton("Browse…")
        self.browse_btn.clicked.connect(self._browse)
        left = QVBoxLayout()
        left.addWidget(self.photo)
        left.addWidget(self.browse_btn)

        self.shape = QComboBox()
        for s in Shape:
            self.shape.addItem(s.label, s)
        self.width = self._size_spin()
        self.height = self._size_spin()
        self.same = QCheckBox("Height same as width")
        self.same.setChecked(True)
        self.name = QLineEdit()
        self.name.setPlaceholderText("optional, e.g. Flower")
        self.tags = QLineEdit()
        self.tags.setPlaceholderText("optional, comma separated: floral, dots")
        self.notes = QPlainTextEdit()
        self.notes.setFixedHeight(60)

        form = QFormLayout()
        form.addRow("Shape", self.shape)
        form.addRow("Face width", self.width)
        form.addRow("", self.same)
        form.addRow("Face height", self.height)
        form.addRow("Name", self.name)
        form.addRow("Tags", self.tags)
        form.addRow("Notes", self.notes)

        self.serial_label = QLabel()
        self.serial_label.setProperty("role", "serial")
        self.serial_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.serial_hint = QLabel()
        self.serial_hint.setProperty("role", "hint")
        self.serial_hint.setWordWrap(True)
        self.engrave = QLabel()
        self.engrave.setStyleSheet(
            "background:#2f6b2f; color:white; font-size:18pt; font-weight:700;"
            " padding:8px 12px; border-radius:6px;")
        self.engrave.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.engrave.hide()
        self.error = QLabel()
        self.error.setProperty("role", "error")
        self.error.setWordWrap(True)

        right = QVBoxLayout()
        right.addLayout(form)
        right.addSpacing(8)
        right.addWidget(self.serial_label)
        right.addWidget(self.serial_hint)
        right.addWidget(self.engrave)
        right.addWidget(self.error)
        right.addStretch(1)

        body = QHBoxLayout()
        body.addLayout(left)
        body.addLayout(right, 1)

        self.save_btn = QPushButton("Save")
        mark_primary(self.save_btn)
        self.save_btn.clicked.connect(self.save_and_close)
        self.next_btn = QPushButton("Save && Next  (Ctrl+Enter)")
        self.next_btn.setToolTip("Save this stamp and start the next one (keeps shape, size and tags)")
        self.next_btn.clicked.connect(self.save_and_next)
        if stamp:
            self.save_btn.setDefault(True)
        else:
            mark_primary(self.next_btn)
            self.next_btn.setDefault(True)  # Enter = Save & Next while cataloguing
            for key in ("Ctrl+Return", "Ctrl+Enter"):
                QShortcut(QKeySequence(key), self, activated=self._next_if_valid)
        self.cancel_btn = QPushButton("Close" if not stamp else "Cancel")
        self.cancel_btn.clicked.connect(self.reject)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_btn)
        if not stamp:
            buttons.addWidget(self.next_btn)
        buttons.addWidget(self.save_btn)

        root = QVBoxLayout(self)
        root.addLayout(body)
        root.addLayout(buttons)

        for w in (self.width, self.height):
            w.valueChanged.connect(self.refresh)
        self.width.valueChanged.connect(self._sync_height)
        self.same.toggled.connect(self._sync_height)
        self.shape.currentIndexChanged.connect(self.refresh)

        if stamp:
            self.shape.setCurrentIndex(self.shape.findData(stamp.shape))
            self.same.setChecked(stamp.width_mm == stamp.height_mm)
            self.width.setValue(stamp.width_mm)
            self.height.setValue(stamp.height_mm)
            self.name.setText(stamp.name)
            self.tags.setText(", ".join(stamp.tags))
            self.notes.setPlainText(stamp.notes)
            self.photo.show_photo(str(library.image_file(stamp)))
        else:
            self.width.setValue(5.0)
        if photo:
            self.set_photo(photo)
        self._sync_height()
        self.refresh()
        # Keyboard order: photo → shape → sizes → details → buttons.
        self.setTabOrder(self.browse_btn, self.shape)
        self.setTabOrder(self.shape, self.width)
        (self.width if (photo or stamp) else self.browse_btn).setFocus()

    # ------------------------------------------------------------ helpers
    def _size_spin(self) -> QDoubleSpinBox:
        sp = QDoubleSpinBox()
        sp.setRange(MIN_SIZE_MM, MAX_SIZE_MM)
        sp.setDecimals(1)
        sp.setSingleStep(0.1)
        sp.setSuffix(" mm")
        sp.setToolTip(f"{MIN_SIZE_MM:g} to {MAX_SIZE_MM:g} mm")
        return sp

    def _sync_height(self, *_):
        self.height.setEnabled(not self.same.isChecked())
        if self.same.isChecked():
            self.height.setValue(self.width.value())
        self.refresh()

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose stamp face photo", "", IMAGE_FILTER)
        if path:
            self.set_photo(path)

    def set_photo(self, path: str):
        try:
            validate_image(path)
        except ValidationError as e:
            self.photo_path = None
            self.photo.clear_photo()
            self.error.setText(str(e))
            self.refresh(keep_error=True)
            return
        self.photo_path = path
        self.photo.show_photo(path)
        self.error.clear()
        self.refresh()

    def is_valid(self) -> bool:
        has_photo = bool(self.photo_path) or self.stamp is not None
        sizes_ok = all(MIN_SIZE_MM <= w.value() <= MAX_SIZE_MM for w in (self.width, self.height))
        return has_photo and sizes_ok

    def refresh(self, *_, keep_error: bool = False):
        if self.stamp:
            self.serial_label.setText(self.stamp.serial)
            self.serial_hint.setText("Serial is engraved on the stamp and never changes.")
        else:
            shape = self.shape.currentData()
            self.serial_label.setText(
                "Serial will be: " + self.library.preview_serial(shape, self.width.value(), self.height.value())
            )
            done = f"{len(self.saved)} saved this session.  " if self.saved else ""
            self.serial_hint.setText(done + "Drop a photo, check the size, then Save && Next.")
        ok = self.is_valid()
        self.save_btn.setEnabled(ok)
        self.next_btn.setEnabled(ok)
        if not keep_error:
            self.error.setText("" if ok else "Add the stamp face photo to save.")

    # ------------------------------------------------------------ saving
    def _save(self) -> Stamp | None:
        try:
            if self.stamp:
                s = self.library.update_stamp(
                    self.stamp.id, shape=self.shape.currentData(), width_mm=self.width.value(),
                    height_mm=self.height.value(), name=self.name.text(), tags=self.tags.text(),
                    notes=self.notes.toPlainText(), photo=self.photo_path,
                )
            else:
                s = self.library.add_stamp(
                    self.photo_path, self.shape.currentData(), self.width.value(),
                    self.height.value(), name=self.name.text(), tags=self.tags.text(),
                    notes=self.notes.toPlainText(),
                )
        except ValidationError as e:
            self.error.setText(str(e))
            return None
        self.error.clear()
        self.saved.append(s)
        self.stampSaved.emit(s)
        return s

    def save_and_close(self):
        if self._save():
            self.accept()

    def _next_if_valid(self):
        if self.is_valid():
            self.save_and_next()

    def save_and_next(self):
        s = self._save()
        if s:
            self.engrave.setText(f"Saved — engrave:  {s.serial}")
            self.engrave.show()
            self.photo_path = None
            self.photo.clear_photo()
            self.name.clear()
            self.notes.clear()
            self.refresh()
            self.width.setFocus()
            self.width.selectAll()
