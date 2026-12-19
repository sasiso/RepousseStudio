"""Settings: theme and the Claude API key for AI pattern ideas."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
)

from ..settings import Settings

THEME_LABELS = {"light": "Light", "dark": "Dark", "system": "Follow Windows"}


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("Settings")
        self.setMinimumWidth(520)
        self.theme = QComboBox()
        for key, label in THEME_LABELS.items():
            self.theme.addItem(label, key)
        self.theme.setCurrentIndex(self.theme.findData(settings.get("theme")))
        self.api_key = QLineEdit(settings.get("api_key"))
        self.api_key.setEchoMode(QLineEdit.Password)
        self.api_key.setPlaceholderText("sk-ant-…  (or set ANTHROPIC_API_KEY)")
        self.show_key = QCheckBox("Show key")
        self.show_key.toggled.connect(
            lambda on: self.api_key.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password))
        self.model = QLineEdit(settings.get("ai_model"))
        note = QLabel("The key is saved on this computer only, in the library folder. "
                      "Get one at console.anthropic.com. AI ideas send your stamp list and "
                      "thumbnails to Claude.")
        note.setWordWrap(True)
        note.setProperty("role", "hint")
        form = QFormLayout()
        form.addRow("Theme", self.theme)
        form.addRow("Claude API key", self.api_key)
        form.addRow("", self.show_key)
        form.addRow("AI model", self.model)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        root = QVBoxLayout(self)
        root.addLayout(form)
        root.addWidget(note)
        root.addWidget(buttons)

    def save(self):
        self.settings.set("theme", self.theme.currentData())
        self.settings.set("api_key", self.api_key.text().strip())
        self.settings.set("ai_model", self.model.text().strip() or "claude-sonnet-5-5")
        self.accept()
