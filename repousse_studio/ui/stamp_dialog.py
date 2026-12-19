"""Add / edit a stamp. Built for cataloguing hundreds of stamps quickly:
drop a photo, check the size, press Save & Next, engrave the big serial.

The photo is cut out automatically (background removed) and the shape is
suggested from the outline; both can be overridden.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image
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
    QSlider,
    QVBoxLayout,
)

from ..image_tools import Cutout, Outline, cut_out, preview_on_checker
from ..library import Library, ValidationError, validate_image
from ..models import MAX_SIZE_MM, MIN_SIZE_MM, Shape, Stamp
from .common import mark_primary, pil_to_pixmap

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
    """Shows the face (cut-out on a checkerboard); accepts a dropped image."""

    photoDropped = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(260, 260)
        self.setProperty("role", "drop")
        self.clear_photo()

    def clear_photo(self):
        self.setPixmap(QPixmap())
        self.setText("Drop the stamp face photo here\n\nor click Browse")

    def show_pixmap(self, pm: QPixmap):
        if pm.isNull():
            self.clear_photo()
            return
        self.setPixmap(pm.scaled(250, 250, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def show_photo(self, path: str):
        self.show_pixmap(QPixmap(path))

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
        self.photo_path: str | None = None   # new photo chosen in this dialog
        self.cutout: Cutout | None = None
        self.recut = False                   # cut-out settings changed for an existing stamp
        self._shape_touched = bool(stamp)
        self._size_touched = bool(stamp)
        self.saved: list[Stamp] = []
        self.setWindowTitle("Edit stamp" if stamp else "Add stamp")
        self.setMinimumWidth(760)

        # ---- left: photo + cut-out controls
        self.photo = PhotoDrop()
        self.photo.photoDropped.connect(self.set_photo)
        self.browse_btn = QPushButton("Browse…")
        self.browse_btn.clicked.connect(self._browse)
        self.outline = QComboBox()
        for o in Outline:
            self.outline.addItem(o.label, o)
        self.outline.setToolTip("How to separate the stamp face from the background")
        self.sensitivity = QSlider(Qt.Horizontal)
        self.sensitivity.setRange(0, 100)
        self.sensitivity.setValue(50)
        self.sensitivity.setToolTip("Higher keeps more of faint edges")
        self.sens_label = QLabel("Edge sensitivity")
        self.sens_label.setProperty("role", "hint")
        self.mirror = QCheckBox("Photo shows the steel face\n(flip to show the mark it leaves)")
        self.mirror.setToolTip("Untick if you photographed a test strike (the mark) instead of the tool")
        self.cut_info = QLabel()
        self.cut_info.setProperty("role", "hint")
        self.cut_info.setWordWrap(True)
        left = QVBoxLayout()
        left.addWidget(self.photo)
        left.addWidget(self.browse_btn)
        left.addWidget(self.outline)
        left.addWidget(self.sens_label)
        left.addWidget(self.sensitivity)
        left.addWidget(self.mirror)
        left.addWidget(self.cut_info)

        # ---- right: details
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
        self.save_btn.clicked.connect(self.save_and_close)
        self.next_btn = QPushButton("Save && Next  (Ctrl+Enter)")  # && shows one & on a button
        self.next_btn.setToolTip("Save this stamp and start the next one (keeps shape, size and tags)")
        self.next_btn.clicked.connect(self.save_and_next)
        if stamp:
            mark_primary(self.save_btn)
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

        # ---- signals
        for w in (self.width, self.height):
            w.valueChanged.connect(self.refresh)
        self.width.valueChanged.connect(self._sync_height)
        self.same.toggled.connect(self._sync_height)
        self.shape.currentIndexChanged.connect(self.refresh)
        self.shape.activated.connect(lambda *_: setattr(self, "_shape_touched", True))
        self.width.editingFinished.connect(lambda: setattr(self, "_size_touched", True))
        self.height.editingFinished.connect(lambda: setattr(self, "_size_touched", True))
        self.outline.currentIndexChanged.connect(self._cut_settings_changed)
        self.sensitivity.sliderReleased.connect(self._cut_settings_changed)
        self.sensitivity.valueChanged.connect(
            lambda *_: None if self.sensitivity.isSliderDown() else self._cut_settings_changed())
        self.mirror.toggled.connect(self.refresh)

        if stamp:
            self.shape.setCurrentIndex(self.shape.findData(stamp.shape))
            self.same.setChecked(stamp.width_mm == stamp.height_mm)
            self.width.setValue(stamp.width_mm)
            self.height.setValue(stamp.height_mm)
            self.name.setText(stamp.name)
            self.tags.setText(", ".join(stamp.tags))
            self.notes.setPlainText(stamp.notes)
            self.mirror.setChecked(stamp.mirror)
            try:
                with Image.open(library.image_file(stamp)) as im:
                    self.photo.show_pixmap(pil_to_pixmap(preview_on_checker(im.convert("RGBA"))))
            except OSError:
                self.photo.clear_photo()
        else:
            self.width.setValue(5.0)
        if photo:
            self.set_photo(photo)
        self._sync_height()
        self._update_cut_controls()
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

    def _source_photo(self) -> str | None:
        if self.photo_path:
            return self.photo_path
        if self.stamp:
            return str(self.library.original_file(self.stamp))
        return None

    def _update_cut_controls(self):
        auto = self.outline.currentData() == Outline.AUTO
        self.sensitivity.setEnabled(auto)
        self.sens_label.setEnabled(auto)

    def _cut_settings_changed(self, *_):
        self._update_cut_controls()
        if self.stamp and not self.photo_path:
            self.recut = True
        self.run_cutout()

    def run_cutout(self):
        """Cut the face out of the current photo and show it."""
        src = self._source_photo()
        if not src:
            return
        try:
            self.cutout = cut_out(src, self.outline.currentData(), self.sensitivity.value() / 100)
        except OSError as e:
            self.cutout = None
            self.error.setText(f"Could not read the photo: {e}")
            return
        c = self.cutout
        self.photo.show_pixmap(pil_to_pixmap(preview_on_checker(c.image)))
        if not c.found:
            self.cut_info.setText(c.message)
        elif self.outline.currentData() == Outline.NONE:
            self.cut_info.setText("Whole photo kept (no cut-out).")
        else:
            self.cut_info.setText(f"Looks {c.shape.label.lower()}. Width:height {c.aspect:.2f}.")
            self._apply_suggestions(c)
        self.refresh()

    def _apply_suggestions(self, c: Cutout):
        """Fill in shape and height from the outline unless the user set them."""
        if not self._shape_touched:
            self.shape.setCurrentIndex(self.shape.findData(c.shape))
        if not self._size_touched and c.aspect > 0:
            square = bool(0.9 <= c.aspect <= 1.1)
            self.same.setChecked(square)
            if not square:
                self.height.setValue(round(self.width.value() / c.aspect, 1))

    def set_photo(self, path: str):
        try:
            validate_image(path)
        except ValidationError as e:
            self.photo_path = None
            self.cutout = None
            self.photo.clear_photo()
            self.error.setText(str(e))
            self.refresh(keep_error=True)
            return
        self.photo_path = path
        self.error.clear()
        self.run_cutout()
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
            self.serial_hint.setText(done + "Drop a photo, check the size, then Save & Next.")
        ok = self.is_valid()
        self.save_btn.setEnabled(ok)
        self.next_btn.setEnabled(ok)
        if not keep_error:
            self.error.setText("" if ok else "Add the stamp face photo to save.")

    def _face_to_save(self):
        """The cut-out to store, or None to store the photo as it is."""
        if self.cutout is None or not self.cutout.found:
            return None
        if self.outline.currentData() == Outline.NONE:
            return None
        return self.cutout.image

    # ------------------------------------------------------------ saving
    def _save(self) -> Stamp | None:
        try:
            if self.stamp:
                face = self._face_to_save() if (self.photo_path or self.recut) else None
                s = self.library.update_stamp(
                    self.stamp.id, shape=self.shape.currentData(), width_mm=self.width.value(),
                    height_mm=self.height.value(), name=self.name.text(), tags=self.tags.text(),
                    notes=self.notes.toPlainText(), photo=self.photo_path, face=face,
                    mirror=self.mirror.isChecked(),
                )
            else:
                s = self.library.add_stamp(
                    self.photo_path, self.shape.currentData(), self.width.value(),
                    self.height.value(), name=self.name.text(), tags=self.tags.text(),
                    notes=self.notes.toPlainText(), face=self._face_to_save(),
                    mirror=self.mirror.isChecked(),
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
            self.cutout = None
            self._shape_touched = False
            self._size_touched = False
            self.photo.clear_photo()
            self.cut_info.clear()
            self.name.clear()
            self.notes.clear()
            self.refresh()
            self.width.setFocus()
            self.width.selectAll()
