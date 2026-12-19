"""Serial numbers that are laser-engraved on the stamp shank.

Format: <ShapeCode><Size>-<Seq>   e.g. R50-001
  ShapeCode  R round, S square, T triangle, O oval, D diamond, X other
  Size       largest face dimension in tenths of a mm, at least 2 digits
  Seq        global running number, at least 3 digits, never reused
"""
from __future__ import annotations

import re

from .models import SHAPE_CODES, Shape

SERIAL_RE = re.compile(r"^([RSTODX])(\d{2,3})-(\d{3,})$")


def format_serial(shape: Shape, width_mm: float, height_mm: float, seq: int) -> str:
    if seq < 1:
        raise ValueError("Sequence number must be 1 or more")
    size_tenths = int(round(max(width_mm, height_mm) * 10))
    return f"{SHAPE_CODES[Shape(shape)]}{size_tenths:02d}-{seq:03d}"


def normalise(text: str) -> str:
    """What a person types at the bench -> canonical serial text."""
    return re.sub(r"\s+", "", text or "").upper()


def is_valid(serial: str) -> bool:
    return bool(SERIAL_RE.match(normalise(serial)))


def parse(serial: str) -> tuple[str, int, int]:
    """Returns (shape_code, size_tenths, seq)."""
    m = SERIAL_RE.match(normalise(serial))
    if not m:
        raise ValueError(f"Not a valid serial: {serial!r}")
    return m.group(1), int(m.group(2)), int(m.group(3))
