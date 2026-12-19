"""Main window: three tabs, menus, shortcuts, Undo for deletes."""
from __future__ import annotations

from datetime import date

from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction, QActionGroup, QKeySequence
from PySide6.QtWidgets import (
    QFileDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QApplication,
    QTabWidget,
)

from .. import __version__
from ..demo import load_demo_stamps
from ..library import Library, ValidationError
from ..settings import Settings
from .settings_dialog import THEME_LABELS, SettingsDialog
from .theme import apply_theme
from .client_mode import ClientModeWindow
from .common import confirm
from .patterns_page import PatternsPage
from .stamps_page import StampsPage
from .studio_page import StudioPage
from .trash_dialog import TrashDialog

UNDO_SECONDS = 15


class MainWindow(QMainWindow):
    def __init__(self, library: Library, settings: Settings | None = None):
        super().__init__()
        self.library = library
        self.settings = settings or Settings(library.data_dir)
        self.client: ClientModeWindow | None = None
        self._undo_ids: list[int] = []
        self.setWindowTitle("RepousseStudio")
        self.resize(1280, 820)

        self.stamps = StampsPage(library)
        self.studio = StudioPage(library, self.settings)
        self.patterns = PatternsPage(library)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.stamps, "Stamps")
        self.tabs.addTab(self.studio, "Pattern Studio")
        self.tabs.addTab(self.patterns, "Saved Patterns")
        self.setCentralWidget(self.tabs)

        self.stamps.stampTrashed.connect(self._on_trashed)
        self.stamps.libraryChanged.connect(self.patterns.refresh)
        self.stamps.demoRequested.connect(self.load_demo)
        self.stamps.trashRequested.connect(self.open_trash)
        self.stamps.libraryChanged.connect(self._library_changed)
        self.studio.patternSaved.connect(lambda _p: self.patterns.refresh())
        self.patterns.showClientMode.connect(self.open_client_mode)
        self.studio.settingsRequested.connect(self.open_settings)
        self.tabs.currentChanged.connect(self._tab_changed)

        # Status bar with Undo.
        self.status_label = QLabel()
        self.undo_btn = QPushButton("Undo")
        self.undo_btn.clicked.connect(self.undo_delete)
        self.undo_btn.hide()
        self.statusBar().addWidget(self.status_label, 1)
        self.statusBar().addPermanentWidget(self.undo_btn)
        self._undo_timer = QTimer(self)
        self._undo_timer.setSingleShot(True)
        self._undo_timer.timeout.connect(self._expire_undo)

        self._build_actions()
        self._build_menus()

    # ------------------------------------------------------------ actions
    def _act(self, text, slot, shortcut=None) -> QAction:
        a = QAction(text, self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        a.triggered.connect(slot)
        self.addAction(a)  # shortcut works on every tab
        return a

    def _build_actions(self):
        self.act_add = self._act("Add stamp…", lambda: self.stamps.open_add_dialog(), "Ctrl+N")
        self.act_find = self._act("Find stamp", self.focus_search, "Ctrl+F")
        self.act_client = self._act("Client mode", self.open_client_mode, "F11")
        self.act_delete = self._act("Move selected stamp to Trash", self.delete_selected, "Delete")
        self.act_undo = self._act("Undo delete", self.undo_delete, "Ctrl+Z")
        self.act_trash = self._act("Trash…", self.open_trash)
        self.act_demo = self._act("Load demo stamps", self.load_demo)
        self.act_backup = self._act("Back up library…", self.backup_clicked)
        self.act_restore = self._act("Restore from backup…", self.restore_clicked)
        self.act_quit = self._act("Quit", self.close, "Ctrl+Q")
        self.act_about = self._act("About", self.about)
        self.act_settings = self._act("Settings…", self.open_settings, "Ctrl+,")
        self.theme_group = QActionGroup(self)
        self.theme_actions = {}
        for key, label in THEME_LABELS.items():
            a = QAction(label, self, checkable=True)
            a.setChecked(self.settings.get("theme") == key)
            a.triggered.connect(lambda _=False, k=key: self.set_theme(k))
            self.theme_group.addAction(a)
            self.theme_actions[key] = a

    def _build_menus(self):
        m = self.menuBar().addMenu("&File")
        m.addAction(self.act_backup)
        m.addAction(self.act_restore)
        m.addSeparator()
        m.addAction(self.act_settings)
        m.addSeparator()
        m.addAction(self.act_quit)
        m = self.menuBar().addMenu("&Stamps")
        m.addAction(self.act_add)
        m.addAction(self.act_find)
        m.addAction(self.act_delete)
        m.addAction(self.act_undo)
        m.addAction(self.act_trash)
        m.addSeparator()
        m.addAction(self.act_demo)
        m = self.menuBar().addMenu("&View")
        m.addAction(self.act_client)
        tm = m.addMenu("Theme")
        for a in self.theme_actions.values():
            tm.addAction(a)
        m = self.menuBar().addMenu("&Help")
        m.addAction(self.act_about)

    def _tab_changed(self, idx):
        w = self.tabs.widget(idx)
        if w is self.patterns:
            self.patterns.refresh()
        if w is self.studio:
            self.studio.ensure_generated()
        # Delete key only means "delete stamp" on the Stamps tab.
        self.act_delete.setEnabled(w is self.stamps)

    def _library_changed(self):
        # Stamps changed: old suggestions may be stale; regenerate when next opened.
        self.studio.suggestions = []
        self.studio.list.clear()

    def show_status(self, text: str):
        self.status_label.setText(text)

    # ------------------------------------------------------------ stamps
    def focus_search(self):
        self.tabs.setCurrentWidget(self.stamps)
        self.stamps.search.setFocus()
        self.stamps.search.selectAll()

    def delete_selected(self):
        if self.tabs.currentWidget() is self.stamps:
            self.stamps.delete_selected()

    def _on_trashed(self, stamp_id: int, serial: str):
        if not self._undo_timer.isActive():
            self._undo_ids = []
        self._undo_ids.append(stamp_id)
        n = len(self._undo_ids)
        self.show_status(f"Moved {serial} to Trash." if n == 1 else f"Moved {n} stamps to Trash.")
        self.undo_btn.show()
        self._undo_timer.start(UNDO_SECONDS * 1000)

    def undo_delete(self):
        if not self._undo_ids:
            return
        for sid in self._undo_ids:
            self.library.restore_stamp(sid)
        n = len(self._undo_ids)
        self._undo_ids = []
        self._expire_undo()
        self.stamps.refresh()
        self.patterns.refresh()
        self.show_status(f"Restored {n} stamp(s).")

    def _expire_undo(self):
        self._undo_timer.stop()
        self.undo_btn.hide()

    def open_trash(self):
        dlg = TrashDialog(self.library, self)
        dlg.exec()
        self.stamps.refresh()
        if dlg.changed:
            self.patterns.refresh()
            self._library_changed()

    def load_demo(self):
        added = load_demo_stamps(self.library)
        self.stamps.refresh()
        self._library_changed()
        self.tabs.setCurrentWidget(self.stamps)
        self.show_status(f"Loaded {len(added)} demo stamps. Try Pattern Studio next.")

    # ------------------------------------------------------------ client mode
    def open_client_mode(self, fullscreen: bool = True):
        self.client = ClientModeWindow(self.library)
        if fullscreen:
            self.client.showFullScreen()
        else:
            self.client.show()
        self.client.activateWindow()
        self.client.setFocus()
        return self.client

    # ------------------------------------------------------------ backup
    def backup_clicked(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Back up library", f"RepousseStudio-backup-{date.today()}.zip", "Backup (*.zip)")
        if path:
            self.library.backup(path)
            self.show_status(f"Backup saved: {path}")

    def restore_clicked(self):
        path, _ = QFileDialog.getOpenFileName(self, "Restore from backup", "", "Backup (*.zip)")
        if not path or not confirm(self, "Restore",
                                   "Replace everything in the library with this backup?"):
            return
        try:
            self.library.restore(path)
        except ValidationError as e:
            QMessageBox.warning(self, "Restore", str(e))
            return
        self.stamps.refresh()
        self.patterns.refresh()
        self.show_status("Library restored.")

    # ------------------------------------------------------------ settings
    def set_theme(self, name: str):
        self.settings.set("theme", name)
        self.theme_actions[name].setChecked(True)
        app = QApplication.instance()
        if app is not None:
            apply_theme(app, name)

    def _exec_dialog(self, dlg) -> int:
        """Separate so tests can drive dialogs without blocking."""
        return dlg.exec()

    def open_settings(self):
        dlg = SettingsDialog(self.settings, self)
        if self._exec_dialog(dlg):
            self.set_theme(self.settings.get("theme"))
            self.show_status("Settings saved.")

    def about(self):
        QMessageBox.about(
            self, "About RepousseStudio",
            f"<b>RepousseStudio {__version__}</b><br>Catalogue pattern stamps, give each a "
            f"serial to engrave, and plan wire patterns.<br><br>Library: {self.library.data_dir}",
        )
