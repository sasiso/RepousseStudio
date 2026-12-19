"""Plain data classes shared by the core and the UI (no Qt here)."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Shape(str, Enum):
    ROUND = "round"
    SQUARE = "square"
    TRIANGLE = "triangle"
    OVAL = "oval"
    DIAMOND = "diamond"
    OTHER = "other"

    @property
    def code(self) -> str:
        return SHAPE_CODES[self]

    @property
    def label(self) -> str:
        return self.value.capitalize()


SHAPE_CODES = {
    Shape.ROUND: "R",
    Shape.SQUARE: "S",
    Shape.TRIANGLE: "T",
    Shape.OVAL: "O",
    Shape.DIAMOND: "D",
    Shape.OTHER: "X",
}

MIN_SIZE_MM = 0.5
MAX_SIZE_MM = 50.0
ROTATIONS = (0, 90, 180, 270)


@dataclass
class Stamp:
    id: int
    serial: str
    shape: Shape
    width_mm: float
    height_mm: float
    image_path: str  # relative to the library's images folder
    thumb_path: str  # relative to the library's thumbs folder
    name: str = ""
    tags: list[str] = field(default_factory=list)
    notes: str = ""
    created_at: str = ""
    deleted_at: str | None = None
    mirror: bool = False  # photo shows the steel face: flip it to show the mark it leaves
    original_path: str = ""  # untouched photo (relative to images folder), if a cut-out was made

    @property
    def size_mm(self) -> float:
        return max(self.width_mm, self.height_mm)

    @property
    def in_trash(self) -> bool:
        return self.deleted_at is not None

    def across(self, rotation: int) -> float:
        """Face size across the wire. The wire runs left-to-right; at 0°
        the photo is used as-is, so the photo's height lies across the wire."""
        return self.height_mm if rotation % 180 == 0 else self.width_mm

    def along(self, rotation: int) -> float:
        """Face size along the wire."""
        return self.width_mm if rotation % 180 == 0 else self.height_mm

    @property
    def display_name(self) -> str:
        return self.name or self.serial


@dataclass(frozen=True)
class PatternItem:
    stamp_id: int
    rotation: int = 0


@dataclass
class Pattern:
    id: int
    name: str
    wire_width_mm: float
    spacing_mm: float
    items: list[PatternItem]
    motif: str = ""
    notes: str = ""
    created_at: str = ""
    wire_length_mm: float = 180.0
    fit: str = "outline"
    needs_attention: bool = False
