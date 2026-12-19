"""Cut the stamp face out of a photo and guess its shape.

Works best with the stamp face on a plain, contrasting background
(e.g. steel on black card or white paper). No OpenCV needed.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps
from scipy import ndimage

from .models import Shape

WORK_PX = 600  # analysis size; the cut-out itself is made at full resolution


class Outline(str, Enum):
    AUTO = "auto"      # follow the real edge of the stamp face
    ROUND = "round"    # ellipse fitted to the face
    RECT = "rect"      # rectangle fitted to the face
    NONE = "none"      # keep the whole photo, no cut-out

    @property
    def label(self) -> str:
        return {
            "auto": "Auto cut-out (follow edge)",
            "round": "Round / oval outline",
            "rect": "Rectangle outline",
            "none": "Keep whole photo",
        }[self.value]


@dataclass
class Cutout:
    image: Image.Image        # RGBA, cropped to the face, transparent outside
    found: bool               # False when no clear object was found
    shape: Shape              # suggested shape
    aspect: float             # width / height of the face
    fill: float               # face area / bounding-box area
    message: str = ""


def _otsu(values: np.ndarray) -> float:
    hist, edges = np.histogram(values, bins=256)
    hist = hist.astype(float)
    total = hist.sum()
    if total == 0:
        return 0.0
    centres = (edges[:-1] + edges[1:]) / 2
    w0 = np.cumsum(hist)
    w1 = total - w0
    m0 = np.cumsum(hist * centres) / np.maximum(w0, 1e-9)
    mt = (hist * centres).sum()
    m1 = (mt - np.cumsum(hist * centres)) / np.maximum(w1, 1e-9)
    between = w0 * w1 * (m0 - m1) ** 2
    return float(centres[int(np.argmax(between))])


def find_mask(img: Image.Image, sensitivity: float = 0.5) -> np.ndarray | None:
    """Boolean mask of the stamp face, or None if nothing clear stands out.
    sensitivity 0..1: higher keeps more (fainter edges)."""
    rgb = np.asarray(img.convert("RGB"), dtype=np.float32)
    h, w, _ = rgb.shape
    b = max(2, int(min(h, w) * 0.04))
    border = np.concatenate([
        rgb[:b].reshape(-1, 3), rgb[-b:].reshape(-1, 3),
        rgb[:, :b].reshape(-1, 3), rgb[:, -b:].reshape(-1, 3),
    ])
    bg = np.median(border, axis=0)
    dist = np.linalg.norm(rgb - bg, axis=2)
    if dist.max() < 12:  # flat picture: nothing to cut out
        return None
    thr = _otsu(dist) * (1.5 - float(np.clip(sensitivity, 0, 1)))
    mask = dist > thr
    mask = ndimage.binary_opening(mask, iterations=2)
    mask = ndimage.binary_closing(mask, iterations=3)
    labels, n = ndimage.label(mask)
    if n == 0:
        return None
    sizes = ndimage.sum(mask, labels, range(1, n + 1))
    biggest = int(np.argmax(sizes)) + 1
    mask = ndimage.binary_fill_holes(labels == biggest)
    if mask.sum() < 0.01 * h * w:
        return None
    return mask


def suggest_shape(mask: np.ndarray) -> tuple[Shape, float, float]:
    """(shape, aspect w/h, fill) from a cropped face mask."""
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return Shape.OTHER, 1.0, 0.0
    h = ys.max() - ys.min() + 1
    w = xs.max() - xs.min() + 1
    crop = mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    fill = float(crop.sum()) / (w * h)
    aspect = float(w / h)
    squareish = 0.85 <= aspect <= 1.18
    if fill >= 0.9:
        return (Shape.SQUARE if squareish else Shape.OTHER), aspect, fill
    if 0.72 <= fill < 0.9:
        return (Shape.ROUND if squareish else Shape.OVAL), aspect, fill
    if 0.4 <= fill < 0.72:
        rows = crop.sum(axis=1)
        cols = crop.sum(axis=0)
        p_row = np.argmax(rows) / max(1, len(rows) - 1)
        p_col = np.argmax(cols) / max(1, len(cols) - 1)
        mid = lambda p: 0.3 <= p <= 0.7  # noqa: E731
        if mid(p_row) and mid(p_col):
            return Shape.DIAMOND, aspect, fill
        return Shape.TRIANGLE, aspect, fill
    return Shape.OTHER, aspect, fill


def cut_out(path: str | Path, outline: Outline | str = Outline.AUTO,
            sensitivity: float = 0.5) -> Cutout:
    outline = Outline(outline)
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGBA")
    if outline == Outline.NONE:
        return Cutout(im, True, Shape.OTHER, im.width / im.height, 1.0, "Whole photo kept")

    small = im.copy()
    small.thumbnail((WORK_PX, WORK_PX))
    mask = find_mask(small, sensitivity)
    if mask is None:
        return Cutout(im, False, Shape.OTHER, im.width / im.height, 1.0,
                      "Could not find the stamp edge — try a plain dark or white background, "
                      "or pick a Round / Rectangle outline.")
    ys, xs = np.nonzero(mask)
    sx, sy = im.width / small.width, im.height / small.height
    x0, x1 = int(xs.min() * sx), int((xs.max() + 1) * sx)
    y0, y1 = int(ys.min() * sy), int((ys.max() + 1) * sy)
    face = im.crop((x0, y0, x1, y1))
    shape, aspect, fill = suggest_shape(mask)

    if outline == Outline.AUTO:
        m = Image.fromarray((mask[ys.min():ys.max() + 1, xs.min():xs.max() + 1] * 255).astype(np.uint8))
        m = m.resize(face.size, Image.LANCZOS).filter(ImageFilter.GaussianBlur(1))
    else:
        m = Image.new("L", face.size, 0)
        d = ImageDraw.Draw(m)
        if outline == Outline.ROUND:
            d.ellipse([0, 0, face.width - 1, face.height - 1], fill=255)
            shape = Shape.ROUND if 0.85 <= aspect <= 1.18 else Shape.OVAL
        else:
            d.rectangle([0, 0, face.width - 1, face.height - 1], fill=255)
            shape = Shape.SQUARE if 0.85 <= aspect <= 1.18 else Shape.OTHER
    face.putalpha(m)
    return Cutout(face, True, shape, aspect, fill)


def checkerboard(size: tuple[int, int], cell: int = 10) -> Image.Image:
    """Background that shows transparency in previews."""
    w, h = size
    img = Image.new("RGB", (w, h), (235, 235, 235))
    d = ImageDraw.Draw(img)
    for y in range(0, h, cell):
        for x in range((y // cell) % 2 * cell, w, cell * 2):
            d.rectangle([x, y, x + cell - 1, y + cell - 1], fill=(205, 205, 205))
    return img


def preview_on_checker(face: Image.Image, max_px: int = 250) -> Image.Image:
    f = face.copy()
    f.thumbnail((max_px, max_px))
    bg = checkerboard(f.size).convert("RGBA")
    bg.alpha_composite(f)
    return bg
