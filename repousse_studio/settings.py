"""Small per-user settings, stored as JSON next to the library."""
from __future__ import annotations

import json
import os
from pathlib import Path

DEFAULTS = {
    "theme": "light",        # light | dark | system
    "api_key": "",           # Claude API key for AI pattern ideas
    "ai_model": "claude-sonnet-5-5",
}
THEMES = ("light", "dark", "system")


class Settings:
    def __init__(self, data_dir: str | os.PathLike):
        self.path = Path(data_dir) / "settings.json"
        self._data = dict(DEFAULTS)
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                self._data.update({k: v for k, v in loaded.items() if k in DEFAULTS})
        except (OSError, ValueError):
            pass
        if self._data["theme"] not in THEMES:
            self._data["theme"] = "light"

    def get(self, key: str):
        return self._data[key]

    def set(self, key: str, value) -> None:
        if key not in DEFAULTS:
            raise KeyError(key)
        if key == "theme" and value not in THEMES:
            raise ValueError(f"Theme must be one of {THEMES}")
        self._data[key] = value
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._data, indent=2), encoding="utf-8")

    @property
    def api_key(self) -> str:
        """Saved key, or the ANTHROPIC_API_KEY environment variable."""
        return (self._data.get("api_key") or os.environ.get("ANTHROPIC_API_KEY", "")).strip()
