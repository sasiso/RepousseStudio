"""Pictures of patterns: on-screen previews and printable reference sheets."""
from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .generator import Layout, build_layout
from .library import Library
from .models import Stamp

GOLD = (222, 178, 74)
GOLD_EDGE = (160, 120, 40)
INK = (30, 30, 30)
MUTED = (110, 110, 110)
PAPER = (255, 255, 255)


def font(size: int) -> ImageFont.ImageFont:
    return ImageFont.load_default(size=size)


class _FaceCache:
    def __init__(self, library: Library):
        self.library = library
        self._cache: dict[tuple[int, int, int, int], Image.Image] = {}

    def get(self, stamp: Stamp, rotation: int, w_px: int, h_px: int) -> Image.Image:
        key = (stamp.id, rotation, w_px, h_px)
        if key not in self._cache:
            try:
                with Image.open(self.library.image_file(stamp)) as im:
                    face = im.convert("RGBA")
            except OSError:
                face = Image.new("RGBA", (64, 64), (200, 0, 0, 255))
            if rotation:
                face = face.rotate(-rotation, expand=True)  # clockwise
            self._cache[key] = face.resize((max(1, w_px), max(1, h_px)), Image.LANCZOS)
        return self._cache[key]


def render_strip(library: Library, layout: Layout, px_per_mm: float = 20,
                 numbers: bool = True, cache: _FaceCache | None = None,
                 background: tuple | None = PAPER) -> Image.Image:
    """The wire as a gold band with each strike drawn where it lands."""
    cache = cache or _FaceCache(library)
    margin = 12
    band_h = max(8, int(layout.wire_width_mm * px_per_mm))
    label_h = 18 if numbers else 0
    width = int(layout.wire_length_mm * px_per_mm) + 2 * margin
    size = (width, band_h + 2 * margin + label_h)
    img = Image.new("RGBA", size, (0, 0, 0, 0)) if background is None else Image.new("RGB", size, background)
    d = ImageDraw.Draw(img)
    top = margin
    d.rounded_rectangle([margin, top, width - margin, top + band_h], radius=band_h // 4,
                        fill=GOLD, outline=GOLD_EDGE, width=2)
    f = font(13)
    for p in layout.placements:
        along = p.stamp.along(p.rotation) * px_per_mm
        across = p.stamp.across(p.rotation) * px_per_mm
        x0 = margin + p.start_mm * px_per_mm
        y0 = top + (band_h - across) / 2
        face = cache.get(p.stamp, p.rotation, int(along), int(across))
        img.paste(face, (int(x0), int(y0)), face)
        if numbers:
            cx = x0 + along / 2
            d.text((cx, top + band_h + 3), str(p.step), fill=MUTED, font=f, anchor="mt")
    return img


def wrap_rows(strip: Image.Image, max_width: int, gap: int = 8) -> Image.Image:
    """Cut a long strip into rows no wider than max_width, stacked top to bottom."""
    max_width = max(100, int(max_width))
    if strip.width <= max_width:
        return strip
    rows = [strip.crop((x, 0, min(x + max_width, strip.width), strip.height))
            for x in range(0, strip.width, max_width)]
    out = Image.new("RGB", (max_width, len(rows) * (strip.height + gap)), PAPER)
    for i, r in enumerate(rows):
        out.paste(r, (0, i * (strip.height + gap)))
    return out


def render_preview(library: Library, sequence: list[tuple[Stamp, int]], wire_width_mm: float,
                   spacing_mm: float = 0.5, repeats: int = 3, px_per_mm: float = 20,
                   numbers: bool = False, background: tuple | None = PAPER) -> Image.Image:
    """A few repeats of a motif — used for suggestion thumbnails and client mode."""
    unit = sum(s.along(r) for s, r in sequence) + spacing_mm * len(sequence)
    layout = build_layout(sequence, unit * repeats, spacing_mm, wire_width_mm)
    return render_strip(library, layout, px_per_mm, numbers=numbers, background=background)


def to_png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def render_reference_sheet(library: Library, title: str, layout: Layout,
                           motif: str = "", page_width: int = 1600) -> Image.Image:
    """Printable sheet: header, wire layout (wrapped), stamp legend, numbered steps."""
    cache = _FaceCache(library)
    pad = 40
    inner = page_width - 2 * pad
    blocks: list[Image.Image] = []

    head = Image.new("RGB", (page_width, 110), PAPER)
    hd = ImageDraw.Draw(head)
    hd.text((pad, 20), title, fill=INK, font=font(34))
    info = (f"Wire {layout.wire_width_mm:g} mm wide x {layout.wire_length_mm:g} mm long   |   "
            f"spacing {layout.spacing_mm:g} mm   |   {layout.strike_count} strikes"
            + (f"   |   motif: {motif}" if motif else ""))
    hd.text((pad, 68), info, fill=MUTED, font=font(20))
    blocks.append(head)

    # Wire layout, cut into rows that fit the page width.
    ppm = max(6.0, min(30.0, 70 / max(layout.wire_width_mm, 0.1)))
    strip = render_strip(library, layout, ppm, numbers=True, cache=cache)
    for x in range(0, strip.width, inner):
        piece = strip.crop((x, 0, min(x + inner, strip.width), strip.height))
        row = Image.new("RGB", (page_width, piece.height + 10), PAPER)
        row.paste(piece, (pad, 0))
        blocks.append(row)

    # Legend: one row per distinct stamp/rotation.
    seen: list[tuple[Stamp, int]] = []
    for p in layout.placements:
        if not any(s.id == p.stamp.id and r == p.rotation for s, r in seen):
            seen.append((p.stamp, p.rotation))
    leg = Image.new("RGB", (page_width, 60 + 90 * len(seen)), PAPER)
    ld = ImageDraw.Draw(leg)
    ld.text((pad, 15), "Stamps used", fill=INK, font=font(26))
    for i, (s, r) in enumerate(seen):
        y = 60 + i * 90
        sc = 76 / max(s.along(r), s.across(r))
        face = cache.get(s, r, int(s.along(r) * sc), int(s.across(r) * sc))
        leg.paste(face, (pad, y), face)
        ld.text((pad + 100, y + 8), s.serial, fill=INK, font=font(30))
        ld.text((pad + 100, y + 46),
                f"{s.display_name} · {s.width_mm:g} x {s.height_mm:g} mm · rotate {r}°",
                fill=MUTED, font=font(18))
    blocks.append(leg)

    # Steps in columns.
    steps = layout.steps()
    col_w, line_h, cols = 480, 26, 3
    per_col = max(1, -(-len(steps) // cols))
    st = Image.new("RGB", (page_width, 60 + per_col * line_h + 20), PAPER)
    sd = ImageDraw.Draw(st)
    sd.text((pad, 15), "Bench steps (left to right)", fill=INK, font=font(26))
    for i, line in enumerate(steps):
        c, rr = divmod(i, per_col)
        sd.text((pad + c * col_w, 60 + rr * line_h), line, fill=INK, font=font(17))
    blocks.append(st)

    total = sum(b.height for b in blocks) + pad
    sheet = Image.new("RGB", (page_width, total), PAPER)
    y = 0
    for b in blocks:
        sheet.paste(b, (0, y))
        y += b.height
    return sheet


def export_reference_sheet(library: Library, path: str | Path, title: str,
                           layout: Layout, motif: str = "") -> Path:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in (".png", ".pdf"):
        raise ValueError("Export as .png or .pdf")
    sheet = render_reference_sheet(library, title, layout, motif)
    path.parent.mkdir(parents=True, exist_ok=True)
    if suffix == ".pdf":
        sheet.save(path, "PDF", resolution=150)
    else:
        sheet.save(path, "PNG")
    return path
