"""Stamp silhouettes, so strikes can be spaced by their real outline
instead of their bounding box (e.g. triangles nest point-up / point-down)."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
from PIL import Image

from .models import Stamp

PX_PER_MM = 20  # silhouette resolution


@dataclass(frozen=True)
class Silhouette:
    """Left/right edge of the face per row across the wire.
    Row i covers across-position y_i = (i + 0.5)/PX_PER_MM - across_mm/2 (centred)."""
    along_mm: float
    across_mm: float
    left: np.ndarray   # mm from the face's left box edge, nan = empty row
    right: np.ndarray

    def edges_at(self, ys: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        idx = np.floor((ys + self.across_mm / 2) * PX_PER_MM).astype(int)
        ok = (idx >= 0) & (idx < len(self.left))
        l = np.full(ys.shape, np.nan)
        r = np.full(ys.shape, np.nan)
        l[ok] = self.left[idx[ok]]
        r[ok] = self.right[idx[ok]]
        return l, r


def box_silhouette(along_mm: float, across_mm: float) -> Silhouette:
    n = max(1, int(round(across_mm * PX_PER_MM)))
    return Silhouette(along_mm, across_mm, np.zeros(n), np.full(n, along_mm))


def face_image(path: Path, rotation: int, mirror: bool) -> Image.Image:
    """The stamp's mark as seen on the metal, turned `rotation` degrees clockwise."""
    with Image.open(path) as im:
        face = im.convert("RGBA")
    if mirror:
        face = face.transpose(Image.FLIP_LEFT_RIGHT)
    if rotation:
        face = face.rotate(-rotation, expand=True)
    return face


def silhouette_from_image(face: Image.Image, along_mm: float, across_mm: float) -> Silhouette:
    w = max(1, int(round(along_mm * PX_PER_MM)))
    h = max(1, int(round(across_mm * PX_PER_MM)))
    alpha = np.asarray(face.getchannel("A").resize((w, h), Image.BILINEAR)) > 100
    left = np.full(h, np.nan)
    right = np.full(h, np.nan)
    for i in range(h):
        cols = np.flatnonzero(alpha[i])
        if cols.size:
            left[i] = cols[0] / PX_PER_MM
            right[i] = (cols[-1] + 1) / PX_PER_MM
    if np.all(np.isnan(left)):  # fully transparent: treat as box
        return box_silhouette(along_mm, across_mm)
    return Silhouette(along_mm, across_mm, left, right)


def min_offset(a: Silhouette, b: Silhouette, gap: float) -> float:
    """Smallest distance between A's and B's left box edges so that B (to the
    right of A) is at least `gap` away from A on every shared row."""
    across = max(a.across_mm, b.across_mm)
    ys = (np.arange(int(np.ceil(across * PX_PER_MM))) + 0.5) / PX_PER_MM - across / 2
    _, ar = a.edges_at(ys)
    bl, _ = b.edges_at(ys)
    d = ar - bl
    if np.all(np.isnan(d)):
        return 0.0  # no shared rows: may sit side by side across the wire
    return float(np.nanmax(d)) + gap


class SilhouetteCache:
    """Per-library cache. Returns a callable (stamp, rotation) -> Silhouette."""

    def __init__(self, image_path_of: Callable[[Stamp], Path]):
        self.image_path_of = image_path_of
        self._cache: dict[tuple, Silhouette] = {}

    def __call__(self, stamp: Stamp, rotation: int) -> Silhouette:
        path = self.image_path_of(stamp)
        try:
            mtime = path.stat().st_mtime
        except OSError:
            return box_silhouette(stamp.along(rotation), stamp.across(rotation))
        key = (str(path), mtime, rotation, stamp.mirror, stamp.width_mm, stamp.height_mm)
        if key not in self._cache:
            try:
                face = face_image(path, rotation, stamp.mirror)
                sil = silhouette_from_image(face, stamp.along(rotation), stamp.across(rotation))
            except OSError:
                sil = box_silhouette(stamp.along(rotation), stamp.across(rotation))
            self._cache[key] = sil
        return self._cache[key]
