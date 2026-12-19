"""The stamp library: SQLite database + photo folders.

Everything the app stores goes through `Library`. No Qt here, so the same
core can later sit behind a web front end.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from PIL import Image, UnidentifiedImageError

from . import serials
from .geometry import SilhouetteCache
from .models import (
    MAX_SIZE_MM,
    MIN_SIZE_MM,
    ROTATIONS,
    Pattern,
    PatternItem,
    Shape,
    Stamp,
)

SCHEMA_VERSION = 2
THUMB_PX = 256
DB_NAME = "library.sqlite3"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS stamps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    serial TEXT NOT NULL UNIQUE,
    shape TEXT NOT NULL,
    width_mm REAL NOT NULL,
    height_mm REAL NOT NULL,
    image_path TEXT NOT NULL,
    thumb_path TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '[]',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE TABLE IF NOT EXISTS used_serials (serial TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS patterns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    wire_width_mm REAL NOT NULL,
    wire_length_mm REAL NOT NULL DEFAULT 180,
    spacing_mm REAL NOT NULL,
    motif TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pattern_items (
    pattern_id INTEGER NOT NULL REFERENCES patterns(id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    stamp_id INTEGER NOT NULL,
    rotation INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (pattern_id, position)
);
"""


class ValidationError(ValueError):
    """Bad user input. The message is shown to the user as-is."""


def default_data_dir() -> Path:
    override = os.environ.get("REPOUSSE_DATA_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "RepousseStudio"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean_tags(tags: Iterable[str] | str | None) -> list[str]:
    if tags is None:
        return []
    if isinstance(tags, str):
        tags = tags.split(",")
    out: list[str] = []
    for t in tags:
        t = t.strip().lower()
        if t and t not in out:
            out.append(t)
    return out


def validate_size(label: str, value: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{label} must be a number in mm") from None
    if not (MIN_SIZE_MM <= v <= MAX_SIZE_MM):
        raise ValidationError(
            f"{label} must be between {MIN_SIZE_MM:g} and {MAX_SIZE_MM:g} mm (got {v:g})"
        )
    return round(v, 2)


def validate_image(path: str | os.PathLike) -> Path:
    p = Path(path)
    if not p.is_file():
        raise ValidationError(f"Photo not found: {p}")
    try:
        with Image.open(p) as im:
            im.verify()
    except (UnidentifiedImageError, OSError, SyntaxError):
        raise ValidationError(f"Not a readable image: {p.name}") from None
    return p


class Library:
    def __init__(self, data_dir: str | os.PathLike | None = None):
        self.data_dir = Path(data_dir) if data_dir else default_data_dir()
        self._open()

    # ------------------------------------------------------------ storage
    def _open(self) -> None:
        self._closed = False
        self.images_dir.mkdir(parents=True, exist_ok=True)
        self.thumbs_dir.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.db_path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(_SCHEMA)
        self.db.execute(
            "INSERT OR IGNORE INTO meta(key, value) VALUES('schema_version', ?)",
            (str(SCHEMA_VERSION),),
        )
        self.db.execute("INSERT OR IGNORE INTO meta(key, value) VALUES('serial_seq', '0')")
        self._migrate()
        self.db.commit()
        self.silhouettes = SilhouetteCache(self.image_file)

    def _migrate(self) -> None:
        """Bring older databases up to SCHEMA_VERSION. Safe to run every start."""
        def cols(table):
            return {r["name"] for r in self.db.execute(f"PRAGMA table_info({table})")}
        s = cols("stamps")
        if "mirror" not in s:
            self.db.execute("ALTER TABLE stamps ADD COLUMN mirror INTEGER NOT NULL DEFAULT 0")
        if "original_path" not in s:
            self.db.execute("ALTER TABLE stamps ADD COLUMN original_path TEXT NOT NULL DEFAULT ''")
        if "fit" not in cols("patterns"):
            self.db.execute("ALTER TABLE patterns ADD COLUMN fit TEXT NOT NULL DEFAULT 'box'")
        self.db.execute("UPDATE meta SET value=? WHERE key='schema_version'", (str(SCHEMA_VERSION),))

    @property
    def db_path(self) -> Path:
        return self.data_dir / DB_NAME

    @property
    def images_dir(self) -> Path:
        return self.data_dir / "images"

    @property
    def thumbs_dir(self) -> Path:
        return self.data_dir / "thumbs"

    @property
    def is_open(self) -> bool:
        return not getattr(self, "_closed", False)

    def close(self) -> None:
        self._closed = True
        try:
            self.db.close()
        except Exception:  # pragma: no cover - already closed
            pass

    def schema_version(self) -> int:
        row = self.db.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        return int(row["value"])

    def image_file(self, stamp: Stamp) -> Path:
        return self.images_dir / stamp.image_path

    def thumb_file(self, stamp: Stamp) -> Path:
        return self.thumbs_dir / stamp.thumb_path

    # ------------------------------------------------------------ serials
    def _last_seq(self) -> int:
        row = self.db.execute("SELECT value FROM meta WHERE key='serial_seq'").fetchone()
        return int(row["value"])

    def preview_serial(self, shape: Shape, width_mm: float, height_mm: float) -> str:
        """The serial the next new stamp would get (nothing is reserved)."""
        return serials.format_serial(shape, width_mm, height_mm, self._last_seq() + 1)

    def _issue_serial(self, shape: Shape, width_mm: float, height_mm: float) -> str:
        seq = self._last_seq()
        while True:
            seq += 1
            serial = serials.format_serial(shape, width_mm, height_mm, seq)
            taken = self.db.execute(
                "SELECT 1 FROM used_serials WHERE serial=?", (serial,)
            ).fetchone()
            if not taken:
                break
        self.db.execute("UPDATE meta SET value=? WHERE key='serial_seq'", (str(seq),))
        self.db.execute("INSERT INTO used_serials(serial) VALUES(?)", (serial,))
        return serial

    # ------------------------------------------------------------ photos
    def _store_photo(self, src: Path, face: Image.Image | None = None) -> tuple[str, str, str]:
        """Returns (image, thumb, original). With a cut-out `face`, the face PNG is
        the stamp image and the untouched photo is kept as the original."""
        key = uuid.uuid4().hex[:12]
        ext = src.suffix.lower() or ".png"
        original_name = ""
        if face is not None:
            original_name = f"{key}_orig{ext}"
            shutil.copy2(src, self.images_dir / original_name)
            image_name = f"{key}.png"
            face.convert("RGBA").save(self.images_dir / image_name)
        else:
            image_name = f"{key}{ext}"
            shutil.copy2(src, self.images_dir / image_name)
        thumb_name = f"{key}.png"
        with Image.open(self.images_dir / image_name) as im:
            im = im.convert("RGBA")
            im.thumbnail((THUMB_PX, THUMB_PX))
            im.save(self.thumbs_dir / thumb_name)
        return image_name, thumb_name, original_name

    def original_file(self, stamp: Stamp) -> Path:
        """The untouched photo (falls back to the stamp image)."""
        return self.images_dir / (stamp.original_path or stamp.image_path)

    def _remove_photo(self, image_path: str, thumb_path: str, original_path: str = "") -> None:
        paths = [self.images_dir / image_path, self.thumbs_dir / thumb_path]
        if original_path:
            paths.append(self.images_dir / original_path)
        for p in paths:
            try:
                p.unlink()
            except FileNotFoundError:
                pass

    # ------------------------------------------------------------ stamps
    @staticmethod
    def _row_to_stamp(row: sqlite3.Row) -> Stamp:
        return Stamp(
            id=row["id"],
            serial=row["serial"],
            shape=Shape(row["shape"]),
            width_mm=row["width_mm"],
            height_mm=row["height_mm"],
            image_path=row["image_path"],
            thumb_path=row["thumb_path"],
            name=row["name"],
            tags=json.loads(row["tags"]),
            notes=row["notes"],
            created_at=row["created_at"],
            deleted_at=row["deleted_at"],
            mirror=bool(row["mirror"]),
            original_path=row["original_path"],
        )

    def add_stamp(
        self,
        photo: str | os.PathLike,
        shape: Shape | str,
        width_mm: float,
        height_mm: float,
        name: str = "",
        tags: Iterable[str] | str | None = None,
        notes: str = "",
        face: Image.Image | None = None,
        mirror: bool = False,
    ) -> Stamp:
        """`face`: optional cut-out of the photo (RGBA) to use as the stamp image."""
        try:
            shape = Shape(shape)
        except ValueError:
            raise ValidationError(f"Unknown shape: {shape}") from None
        w = validate_size("Width", width_mm)
        h = validate_size("Height", height_mm)
        src = validate_image(photo)
        image_name, thumb_name, original_name = self._store_photo(src, face)
        try:
            serial = self._issue_serial(shape, w, h)
            cur = self.db.execute(
                "INSERT INTO stamps(serial, shape, width_mm, height_mm, image_path, thumb_path,"
                " name, tags, notes, created_at, mirror, original_path)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (serial, shape.value, w, h, image_name, thumb_name, name.strip(),
                 json.dumps(_clean_tags(tags)), notes.strip(), _now(), int(bool(mirror)),
                 original_name),
            )
            self.db.commit()
        except Exception:
            self.db.rollback()
            self._remove_photo(image_name, thumb_name, original_name)
            raise
        return self.get_stamp(cur.lastrowid)

    def get_stamp(self, stamp_id: int) -> Stamp | None:
        row = self.db.execute("SELECT * FROM stamps WHERE id=?", (stamp_id,)).fetchone()
        return self._row_to_stamp(row) if row else None

    def find_by_serial(self, text: str) -> Stamp | None:
        row = self.db.execute(
            "SELECT * FROM stamps WHERE serial=?", (serials.normalise(text),)
        ).fetchone()
        return self._row_to_stamp(row) if row else None

    def update_stamp(
        self,
        stamp_id: int,
        *,
        shape: Shape | str | None = None,
        width_mm: float | None = None,
        height_mm: float | None = None,
        name: str | None = None,
        tags: Iterable[str] | str | None = None,
        notes: str | None = None,
        photo: str | os.PathLike | None = None,
        face: Image.Image | None = None,
        mirror: bool | None = None,
    ) -> Stamp:
        """Edits details. The serial is never changed (it is engraved).
        `photo` replaces the picture; `face` is an optional cut-out of it.
        `face` alone re-cuts the stamp from its kept original photo."""
        stamp = self.get_stamp(stamp_id)
        if stamp is None:
            raise ValidationError("Stamp not found")
        if shape is not None:
            try:
                stamp.shape = Shape(shape)
            except ValueError:
                raise ValidationError(f"Unknown shape: {shape}") from None
        if width_mm is not None:
            stamp.width_mm = validate_size("Width", width_mm)
        if height_mm is not None:
            stamp.height_mm = validate_size("Height", height_mm)
        if name is not None:
            stamp.name = name.strip()
        if tags is not None:
            stamp.tags = _clean_tags(tags)
        if notes is not None:
            stamp.notes = notes.strip()
        if mirror is not None:
            stamp.mirror = bool(mirror)
        old_photo = None
        if photo is not None or face is not None:
            src = validate_image(photo) if photo is not None else self.original_file(stamp)
            old_photo = (stamp.image_path, stamp.thumb_path, stamp.original_path)
            stamp.image_path, stamp.thumb_path, stamp.original_path = self._store_photo(src, face)
        self.db.execute(
            "UPDATE stamps SET shape=?, width_mm=?, height_mm=?, name=?, tags=?, notes=?,"
            " image_path=?, thumb_path=?, mirror=?, original_path=? WHERE id=?",
            (stamp.shape.value, stamp.width_mm, stamp.height_mm, stamp.name,
             json.dumps(stamp.tags), stamp.notes, stamp.image_path, stamp.thumb_path,
             int(stamp.mirror), stamp.original_path, stamp_id),
        )
        self.db.commit()
        if old_photo:
            self._remove_photo(*old_photo)
        return self.get_stamp(stamp_id)

    def trash_stamp(self, stamp_id: int) -> None:
        self.db.execute(
            "UPDATE stamps SET deleted_at=? WHERE id=? AND deleted_at IS NULL", (_now(), stamp_id)
        )
        self.db.commit()

    def restore_stamp(self, stamp_id: int) -> None:
        self.db.execute("UPDATE stamps SET deleted_at=NULL WHERE id=?", (stamp_id,))
        self.db.commit()

    def purge_stamp(self, stamp_id: int) -> None:
        """Delete forever. The serial stays in `used_serials` so it is never reused."""
        stamp = self.get_stamp(stamp_id)
        if stamp is None:
            return
        self.db.execute("DELETE FROM stamps WHERE id=?", (stamp_id,))
        self.db.commit()
        self._remove_photo(stamp.image_path, stamp.thumb_path, stamp.original_path)

    def list_stamps(
        self,
        text: str = "",
        shape: Shape | str | None = None,
        max_size_mm: float | None = None,
        trash: bool = False,
    ) -> list[Stamp]:
        sql = "SELECT * FROM stamps WHERE deleted_at IS " + ("NOT NULL" if trash else "NULL")
        args: list = []
        if shape:
            sql += " AND shape=?"
            args.append(Shape(shape).value)
        if max_size_mm is not None:
            sql += " AND MAX(width_mm, height_mm) <= ?"
            args.append(float(max_size_mm))
        sql += " ORDER BY id"
        stamps = [self._row_to_stamp(r) for r in self.db.execute(sql, args)]
        needle = (text or "").strip().lower()
        if needle:
            compact = serials.normalise(needle).lower()
            stamps = [
                s for s in stamps
                if compact in s.serial.lower()
                or needle in s.name.lower()
                or any(needle in t for t in s.tags)
            ]
        return stamps

    def count_stamps(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM stamps WHERE deleted_at IS NULL").fetchone()[0]

    # ------------------------------------------------------------ patterns
    def save_pattern(
        self,
        name: str,
        wire_width_mm: float,
        spacing_mm: float,
        items: Iterable[PatternItem],
        motif: str = "",
        notes: str = "",
        wire_length_mm: float = 180.0,
        fit: str = "outline",
    ) -> Pattern:
        name = (name or "").strip()
        if not name:
            raise ValidationError("Give the pattern a name")
        items = list(items)
        if not items:
            raise ValidationError("A pattern needs at least one stamp")
        for it in items:
            if it.rotation not in ROTATIONS:
                raise ValidationError(f"Rotation must be one of {ROTATIONS}")
            if self.get_stamp(it.stamp_id) is None:
                raise ValidationError("Pattern uses a stamp that does not exist")
        w = validate_size("Wire width", wire_width_mm)
        if spacing_mm < 0:
            raise ValidationError("Spacing cannot be negative")
        if wire_length_mm <= 0:
            raise ValidationError("Wire length must be above 0 mm")
        if fit not in ("outline", "box"):
            raise ValidationError("Spacing must be 'outline' or 'box'")
        cur = self.db.execute(
            "INSERT INTO patterns(name, wire_width_mm, wire_length_mm, spacing_mm, motif, notes,"
            " created_at, fit) VALUES(?,?,?,?,?,?,?,?)",
            (name, w, float(wire_length_mm), float(spacing_mm), motif, notes.strip(), _now(), fit),
        )
        pid = cur.lastrowid
        self.db.executemany(
            "INSERT INTO pattern_items(pattern_id, position, stamp_id, rotation) VALUES(?,?,?,?)",
            [(pid, i, it.stamp_id, it.rotation) for i, it in enumerate(items)],
        )
        self.db.commit()
        return self.get_pattern(pid)

    def get_pattern(self, pattern_id: int) -> Pattern | None:
        row = self.db.execute("SELECT * FROM patterns WHERE id=?", (pattern_id,)).fetchone()
        if not row:
            return None
        items = [
            PatternItem(r["stamp_id"], r["rotation"])
            for r in self.db.execute(
                "SELECT * FROM pattern_items WHERE pattern_id=? ORDER BY position", (pattern_id,)
            )
        ]
        attention = False
        for it in items:
            s = self.get_stamp(it.stamp_id)
            if s is None or s.in_trash:
                attention = True
                break
        return Pattern(
            id=row["id"], name=row["name"], wire_width_mm=row["wire_width_mm"],
            spacing_mm=row["spacing_mm"], wire_length_mm=row["wire_length_mm"], fit=row["fit"],
            items=items, motif=row["motif"],
            notes=row["notes"], created_at=row["created_at"], needs_attention=attention,
        )

    def list_patterns(self) -> list[Pattern]:
        ids = [r["id"] for r in self.db.execute("SELECT id FROM patterns ORDER BY id DESC")]
        return [self.get_pattern(i) for i in ids]

    def rename_pattern(self, pattern_id: int, name: str) -> Pattern:
        name = (name or "").strip()
        if not name:
            raise ValidationError("Give the pattern a name")
        self.db.execute("UPDATE patterns SET name=? WHERE id=?", (name, pattern_id))
        self.db.commit()
        return self.get_pattern(pattern_id)

    def delete_pattern(self, pattern_id: int) -> None:
        self.db.execute("DELETE FROM patterns WHERE id=?", (pattern_id,))
        self.db.commit()

    def patterns_using(self, stamp_id: int) -> list[Pattern]:
        ids = [r[0] for r in self.db.execute(
            "SELECT DISTINCT pattern_id FROM pattern_items WHERE stamp_id=? ORDER BY pattern_id",
            (stamp_id,))]
        return [self.get_pattern(i) for i in ids]

    def pattern_stamps(self, pattern: Pattern) -> list[tuple[Stamp | None, int]]:
        return [(self.get_stamp(it.stamp_id), it.rotation) for it in pattern.items]

    # ------------------------------------------------------------ backup
    def backup(self, zip_path: str | os.PathLike) -> Path:
        zip_path = Path(zip_path)
        zip_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:
            snap = Path(tmp) / DB_NAME
            dest = sqlite3.connect(snap)
            with dest:
                self.db.backup(dest)
            dest.close()
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.write(snap, DB_NAME)
                for folder in (self.images_dir, self.thumbs_dir):
                    for f in sorted(folder.iterdir()):
                        if f.is_file():
                            zf.write(f, f"{folder.name}/{f.name}")
        return zip_path

    def restore(self, zip_path: str | os.PathLike) -> None:
        """Replace this library with the contents of a backup zip."""
        zip_path = Path(zip_path)
        with zipfile.ZipFile(zip_path) as zf:
            names = zf.namelist()
            if DB_NAME not in names:
                raise ValidationError("This file is not a RepousseStudio backup")
            for n in names:
                if n.startswith("/") or ".." in Path(n).parts:
                    raise ValidationError("Backup contains unsafe paths")
            self.close()
            for folder in (self.images_dir, self.thumbs_dir):
                shutil.rmtree(folder, ignore_errors=True)
            self.db_path.unlink(missing_ok=True)
            zf.extractall(self.data_dir)
        self._open()
