"""Pattern Studio: wire width in → suggestions → preview + bench steps → save."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ..generator import Suggestion, build_layout, suggest_patterns
from ..library import Library, ValidationError
from ..render import export_reference_sheet, render_preview, render_strip, wrap_rows
from .common import mark_primary, pil_to_pixmap


class StudioPage(QWidget):
    patternSaved = Signal(object)

    def __init__(self, library: Library, parent=None):
        super().__init__(parent)
        self.library = library
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.timeout.connect(lambda: self.select(self.list.currentRow()))
        self.seed = 0
        self.suggestions: list[Suggestion] = []
        self.current: Suggestion | None = None
        self.layout_ = None

        self.wire_width = self._spin(0.5, 50, 5.0, " mm")
        self.wire_width.setToolTip("Width of the gold wire or strip the stamps go across")
        self.wire_length = self._spin(5, 1000, 180, " mm")
        self.wire_length.setToolTip("Length to fill, e.g. 180 mm for a bangle-size piece")
        self.spacing = self._spin(0, 20, 0.5, " mm")
        self.min_fill = QSpinBox()
        self.min_fill.setRange(10, 100)
        self.min_fill.setValue(50)
        self.min_fill.setSuffix(" %")
        self.min_fill.setToolTip("How much of the wire width a stamp must cover")

        self.generate_btn = QPushButton("Generate patterns")
        mark_primary(self.generate_btn)
        self.generate_btn.clicked.connect(self.generate)
        self.shuffle_btn = QPushButton("Shuffle")
        self.shuffle_btn.setToolTip("Show a different mix of suggestions")
        self.shuffle_btn.clicked.connect(self.shuffle)
        for sp in (self.wire_width, self.min_fill):
            sp.lineEdit().returnPressed.connect(self.generate)

        form = QFormLayout()
        form.addRow("Wire width", self.wire_width)
        form.addRow("Wire length", self.wire_length)
        form.addRow("Gap between strikes", self.spacing)
        form.addRow("Min. fill of width", self.min_fill)
        buttons = QHBoxLayout()
        buttons.addWidget(self.generate_btn, 2)
        buttons.addWidget(self.shuffle_btn, 1)

        self.message = QLabel("Enter your wire width and press Generate.")
        self.message.setWordWrap(True)
        self.message.setProperty("role", "hint")
        self.list = QListWidget()
        self.list.setIconSize(QSize(300, 44))
        self.list.setSpacing(4)
        self.list.currentRowChanged.connect(self.select)

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.addLayout(form)
        ll.addLayout(buttons)
        ll.addWidget(self.message)
        ll.addWidget(self.list, 1)

        self.title = QLabel("")
        f = QFont()
        f.setPointSize(15)
        f.setBold(True)
        self.title.setFont(f)
        self.summary = QLabel("")
        self.summary.setProperty("role", "hint")
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        scroll = self.scroll = QScrollArea()
        scroll.setWidget(self.preview)
        scroll.setWidgetResizable(True)
        scroll.setMinimumHeight(170)
        self.steps = QPlainTextEdit()
        self.steps.setReadOnly(True)
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)
        self.steps.setFont(mono)
        self.save_btn = QPushButton("Save pattern…")
        mark_primary(self.save_btn)
        self.save_btn.clicked.connect(self.save_clicked)
        self.export_btn = QPushButton("Export sheet…")
        self.export_btn.clicked.connect(self.export_clicked)
        act = QHBoxLayout()
        act.addStretch(1)
        act.addWidget(self.export_btn)
        act.addWidget(self.save_btn)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.addWidget(self.title)
        rl.addWidget(self.summary)
        rl.addWidget(scroll, 2)
        rl.addWidget(QLabel("Bench steps (left to right)"))
        rl.addWidget(self.steps, 3)
        rl.addLayout(act)

        split = QSplitter()
        split.addWidget(left)
        split.addWidget(right)
        split.setStretchFactor(1, 2)
        split.setSizes([380, 800])
        root = QVBoxLayout(self)
        root.addWidget(split)
        for sp in (self.wire_length, self.spacing):
            sp.valueChanged.connect(lambda *_: self.select(self.list.currentRow()))
        self._set_actions_enabled(False)

    def _spin(self, lo, hi, val, suffix) -> QDoubleSpinBox:
        sp = QDoubleSpinBox()
        sp.setRange(lo, hi)
        sp.setDecimals(1)
        sp.setSingleStep(0.5)
        sp.setValue(val)
        sp.setSuffix(suffix)
        return sp

    def _set_actions_enabled(self, on: bool):
        self.save_btn.setEnabled(on)
        self.export_btn.setEnabled(on)

    # ------------------------------------------------------------ generate
    def generate(self):
        result = suggest_patterns(
            self.library.list_stamps(), self.wire_width.value(),
            min_fill=self.min_fill.value() / 100, seed=self.seed,
        )
        self.suggestions = result.suggestions
        self.list.clear()
        for s in self.suggestions:
            img = render_preview(self.library, s.sequence, self.wire_width.value(),
                                 self.spacing.value(), repeats=3, px_per_mm=8)
            item = QListWidgetItem(QIcon(pil_to_pixmap(img)), s.title)
            self.list.addItem(item)
        if result.suggestions:
            self.message.setText(
                f"{len(result.suggestions)} ideas from {len(result.candidates)} stamps that fit "
                f"{self.wire_width.value():g} mm. Click one to see it."
            )
            self.list.setCurrentRow(0)
        else:
            self.message.setText(result.message)
            self.clear_preview()

    def shuffle(self):
        self.seed += 1
        self.generate()

    def clear_preview(self):
        self.current = None
        self.layout_ = None
        self.title.clear()
        self.summary.clear()
        self.preview.clear()
        self.steps.clear()
        self._set_actions_enabled(False)

    def select(self, row: int):
        if row < 0 or row >= len(self.suggestions):
            self.clear_preview()
            return
        s = self.suggestions[row]
        self.current = s
        self.layout_ = build_layout(s.sequence, self.wire_length.value(), self.spacing.value(),
                                   self.wire_width.value())
        self.title.setText(s.title)
        self.summary.setText(
            f"{self.layout_.strike_count} strikes · uses {self.layout_.used_length_mm:.1f} of "
            f"{self.wire_length.value():g} mm · repeat: "
            + " → ".join(f"{st.serial}" + (f" ({r}°)" if r else "") for st, r in s.sequence)
        )
        ppm = max(6.0, min(24.0, 60 / self.wire_width.value()))
        strip = render_strip(self.library, self.layout_, ppm)
        self.preview.setPixmap(pil_to_pixmap(wrap_rows(strip, self.scroll.viewport().width() - 30)))
        self.steps.setPlainText("\n".join(self.layout_.steps()))
        self._set_actions_enabled(True)

    # ------------------------------------------------------------ save/export
    def _ask_text(self, title: str, label: str, default: str) -> tuple[str, bool]:
        return QInputDialog.getText(self, title, label, text=default)

    def _ask_save_path(self, default: str) -> str:
        path, _ = QFileDialog.getSaveFileName(self, "Export reference sheet", default,
                                              "PNG image (*.png);;PDF (*.pdf)")
        return path

    def save_current(self, name: str):
        s = self.current
        if not s:
            raise ValidationError("Pick a suggestion first")
        p = self.library.save_pattern(
            name, self.wire_width.value(), self.spacing.value(), s.items, motif=s.motif,
            wire_length_mm=self.wire_length.value(),
        )
        self.patternSaved.emit(p)
        return p

    def save_clicked(self):
        if not self.current:
            return
        default = f"{self.current.motif} {self.wire_width.value():g}mm"
        name, ok = self._ask_text("Save pattern", "Pattern name:", default)
        if ok:
            try:
                p = self.save_current(name)
                self.message.setText(f"Saved “{p.name}”. Find it in Saved Patterns.")
            except ValidationError as e:
                self.message.setText(str(e))

    def export_clicked(self):
        if not self.layout_:
            return
        path = self._ask_save_path(f"{self.current.motif}-{self.wire_width.value():g}mm.png")
        if path:
            export_reference_sheet(self.library, path, self.current.title, self.layout_,
                                   self.current.motif)
            self.message.setText(f"Exported {path}")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._resize_timer.start(150)  # re-wrap the preview to the new width
