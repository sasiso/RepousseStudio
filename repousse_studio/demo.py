"""Demo stamps with generated face images, so the app can be tried at once."""
from __future__ import annotations

import math
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from .library import Library
from .models import Shape, Stamp

STEEL = (70, 66, 60, 255)
RIDGE = (196, 188, 172, 255)
PX_PER_MM = 96  # drawn at this size, then scaled down 2x for smooth edges

# (name, shape, width_mm, height_mm, design, tags)
DEMO_STAMPS = [
    ("Ring & dot", Shape.ROUND, 5.0, 5.0, "rings", "classic,circle"),
    ("Flower", Shape.ROUND, 4.0, 4.0, "flower", "floral"),
    ("Sunburst", Shape.ROUND, 6.0, 6.0, "sun", "radial"),
    ("Cross-hatch", Shape.SQUARE, 4.0, 4.0, "hatch", "texture"),
    ("Ridges", Shape.SQUARE, 3.0, 3.0, "ridges", "lines,texture"),
    ("Star", Shape.ROUND, 3.5, 3.5, "star", "star"),
    ("Dot rows", Shape.OTHER, 5.0, 3.0, "dots", "dots,texture"),
    ("Triangle eye", Shape.TRIANGLE, 4.0, 4.0, "tri", "triangle"),
    ("Leaf", Shape.OVAL, 6.0, 4.0, "leaf", "floral,leaf"),
    ("Diamond", Shape.DIAMOND, 4.0, 4.0, "diamond", "geometric"),
    ("Plain dome", Shape.ROUND, 2.5, 2.5, "dome", "dome,simple"),
    ("Chevron", Shape.SQUARE, 2.5, 2.5, "chevron", "lines,geometric"),
]


def _outline(shape: Shape, w: int, h: int) -> list[tuple[float, float]] | None:
    if shape == Shape.TRIANGLE:
        return [(w / 2, 0), (w, h), (0, h)]
    if shape == Shape.DIAMOND:
        return [(w / 2, 0), (w, h / 2), (w / 2, h), (0, h / 2)]
    return None


def draw_face(shape: Shape, width_mm: float, height_mm: float, design: str) -> Image.Image:
    w, h = int(width_mm * PX_PER_MM), int(height_mm * PX_PER_MM)
    big = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    mask = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(mask)
    poly = _outline(shape, w, h)
    if poly:
        md.polygon(poly, fill=255)
    elif shape in (Shape.ROUND, Shape.OVAL):
        md.ellipse([0, 0, w - 1, h - 1], fill=255)
    else:
        md.rounded_rectangle([0, 0, w - 1, h - 1], radius=min(w, h) // 10, fill=255)

    face = Image.new("RGBA", (w, h), STEEL)
    d = ImageDraw.Draw(face)
    cx, cy, r = w / 2, h / 2, min(w, h) / 2
    lw = max(4, int(min(w, h) / 28))
    if design == "rings":
        for k in (0.85, 0.6, 0.35):
            d.ellipse([cx - r * k, cy - r * k, cx + r * k, cy + r * k], outline=RIDGE, width=lw)
        d.ellipse([cx - r * 0.12, cy - r * 0.12, cx + r * 0.12, cy + r * 0.12], fill=RIDGE)
    elif design == "flower":
        for i in range(6):
            a = i * math.pi / 3
            px, py = cx + math.cos(a) * r * 0.45, cy + math.sin(a) * r * 0.45
            d.ellipse([px - r * 0.33, py - r * 0.33, px + r * 0.33, py + r * 0.33], outline=RIDGE, width=lw)
        d.ellipse([cx - r * 0.15, cy - r * 0.15, cx + r * 0.15, cy + r * 0.15], fill=RIDGE)
    elif design == "sun":
        for i in range(16):
            a = i * math.pi / 8
            d.line([cx + math.cos(a) * r * 0.3, cy + math.sin(a) * r * 0.3,
                    cx + math.cos(a) * r * 0.92, cy + math.sin(a) * r * 0.92], fill=RIDGE, width=lw)
        d.ellipse([cx - r * 0.2, cy - r * 0.2, cx + r * 0.2, cy + r * 0.2], fill=RIDGE)
    elif design == "hatch":
        step = max(w, h) / 9
        for i in range(-10, 20):
            o = i * step
            d.line([o, 0, o + h, h], fill=RIDGE, width=lw)
            d.line([o + h, 0, o, h], fill=RIDGE, width=lw)
    elif design == "ridges":
        step = w / 7
        for i in range(1, 7):
            d.line([i * step, 0, i * step, h], fill=RIDGE, width=lw * 2)
    elif design == "star":
        pts = []
        for i in range(10):
            a = -math.pi / 2 + i * math.pi / 5
            rr = r * (0.85 if i % 2 == 0 else 0.38)
            pts.append((cx + math.cos(a) * rr, cy + math.sin(a) * rr))
        d.polygon(pts, outline=RIDGE, width=lw)
    elif design == "dots":
        rows, cols = 3, 5
        for i in range(rows):
            for j in range(cols):
                x, y = (j + 0.5) * w / cols, (i + 0.5) * h / rows
                rad = min(w / cols, h / rows) * 0.25
                d.ellipse([x - rad, y - rad, x + rad, y + rad], fill=RIDGE)
    elif design == "tri":
        d.ellipse([cx - r * 0.35, h * 0.55 - r * 0.2, cx + r * 0.35, h * 0.55 + r * 0.2], outline=RIDGE, width=lw)
        d.ellipse([cx - r * 0.1, h * 0.55 - r * 0.1, cx + r * 0.1, h * 0.55 + r * 0.1], fill=RIDGE)
    elif design == "leaf":
        d.line([w * 0.08, cy, w * 0.92, cy], fill=RIDGE, width=lw)
        for i in range(1, 6):
            x = w * (0.1 + i * 0.14)
            d.line([x, cy, x + w * 0.1, cy - h * 0.3], fill=RIDGE, width=lw)
            d.line([x, cy, x + w * 0.1, cy + h * 0.3], fill=RIDGE, width=lw)
    elif design == "diamond":
        for k in (0.75, 0.45):
            d.polygon([(cx, cy - r * k), (cx + r * k, cy), (cx, cy + r * k), (cx - r * k, cy)], outline=RIDGE, width=lw)
        d.ellipse([cx - r * 0.1, cy - r * 0.1, cx + r * 0.1, cy + r * 0.1], fill=RIDGE)
    elif design == "dome":
        for k in range(10, 0, -1):
            shade = 80 + k * 0 + (10 - k) * 13
            d.ellipse([cx - r * 0.08 * k, cy - r * 0.08 * k, cx + r * 0.08 * k, cy + r * 0.08 * k],
                      fill=(shade, shade - 4, shade - 10, 255))
    elif design == "chevron":
        step = h / 4
        for i in range(-1, 5):
            y = i * step
            d.line([0, y + step, cx, y, w, y + step], fill=RIDGE, width=lw * 2)
    else:
        raise KeyError(design)

    face = face.filter(ImageFilter.SMOOTH)
    big.paste(face, (0, 0), mask)
    return big.resize((max(1, w // 2), max(1, h // 2)), Image.LANCZOS)


def load_demo_stamps(library: Library) -> list[Stamp]:
    """Adds the demo set. Returns the new stamps."""
    added: list[Stamp] = []
    with tempfile.TemporaryDirectory() as tmp:
        for name, shape, w, h, design, tags in DEMO_STAMPS:
            path = Path(tmp) / f"{design}.png"
            draw_face(shape, w, h, design).save(path)
            added.append(
                library.add_stamp(path, shape, w, h, name=name, tags=tags + ",demo",
                                  notes="Demo stamp — generated image")
            )
    return added
