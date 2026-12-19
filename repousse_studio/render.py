"""Pictures of patterns: on-screen previews and printable reference sheets."""
from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .geometry import face_image
from .generator import Layout, Placement, build_layout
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
        key = (stamp.id, stamp.image_path, stamp.mirror, rotation, w_px, h_px)
        if key not in self._cache:
            try:
                face = face_image(self.library.image_file(stamp), rotation, stamp.mirror)
            except OSError:
                face = Image.new("RGBA", (64, 64), (200, 0, 0, 255))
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


def split_layout(layout: Layout, max_len_mm: float) -> list[Layout]:
    """Cut a layout into rows of whole strikes, each no longer than max_len_mm.
    Each row starts at 0 mm; step numbers are kept."""
    rows: list[Layout] = []
    chunk: list[Placement] = []
    origin = 0.0
    for p in layout.placements:
        if chunk and p.end_mm - origin > max_len_mm:
            rows.append(chunk)
            chunk = []
        if not chunk:
            origin = p.start_mm
        chunk.append(Placement(p.step, p.stamp, p.rotation,
                               round(p.start_mm - origin, 2), round(p.end_mm - origin, 2)))
    if chunk:
        rows.append(chunk)
    return [Layout(layout.wire_width_mm, max(c[-1].end_mm for c in [r]), layout.spacing_mm, r)
            for r in rows]


def render_wrapped(library: Library, layout: Layout, px_per_mm: float, max_width_px: int,
                   numbers: bool = True, gap: int = 6) -> Image.Image:
    """The layout as several gold rows that never cut a stamp in half."""
    cache = _FaceCache(library)
    max_len = max(1.0, (max_width_px - 24) / px_per_mm)
    parts = [render_strip(library, row, px_per_mm, numbers=numbers, cache=cache)
             for row in split_layout(layout, max_len)]
    if not parts:
        return render_strip(library, layout, px_per_mm, numbers=numbers, cache=cache)
    width = max(p.width for p in parts)
    out = Image.new("RGB", (width, sum(p.height + gap for p in parts)), PAPER)
    y = 0
    for p in parts:
        out.paste(p, (0, y))
        y += p.height + gap
    return out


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


def make_layout(library: Library, sequence: list[tuple[Stamp, int]], wire_length_mm: float,
                spacing_mm: float, wire_width_mm: float, fit: str = "outline") -> Layout:
    """Layout with the library's silhouettes when fit == 'outline'."""
    return build_layout(sequence, wire_length_mm, spacing_mm, wire_width_mm,
                        silhouette_of=library.silhouettes if fit == "outline" else None)


def render_preview(library: Library, sequence: list[tuple[Stamp, int]], wire_width_mm: float,
                   spacing_mm: float = 0.5, repeats: int = 3, px_per_mm: float = 20,
                   numbers: bool = False, background: tuple | None = PAPER,
                   fit: str = "outline") -> Image.Image:
    """A few repeats of a motif — used for suggestion thumbnails and client mode."""
    unit = sum(s.along(r) for s, r in sequence) + spacing_mm * len(sequence)
    layout = make_layout(library, sequence * repeats, unit * repeats, spacing_mm,
                         wire_width_mm, fit)
    layout.wire_length_mm = max(layout.used_length_mm, 1.0)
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

    # Wire layout, cut into rows of whole strikes that fit the page width.
    ppm = max(6.0, min(30.0, 70 / max(layout.wire_width_mm, 0.1)))
    max_len = (inner - 24) / ppm
    for part in split_layout(layout, max_len) or [layout]:
        piece = render_strip(library, part, ppm, numbers=True, cache=cache)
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

    return _stack(blocks, page_width, pad)


def _stack(blocks: list[Image.Image], page_width: int, pad: int = 40) -> Image.Image:
    total = sum(b.height for b in blocks) + pad
    sheet = Image.new("RGB", (page_width, total), PAPER)
    y = 0
    for b in blocks:
        sheet.paste(b, (0, y))
        y += b.height
    return sheet


A4_RATIO = 297 / 210


def paginate(sheet: Image.Image, ratio: float = A4_RATIO) -> list[Image.Image]:
    """Cut a tall sheet into A4-proportioned pages, preferring cuts on white rows."""
    page_h = int(sheet.width * ratio)
    pages: list[Image.Image] = []
    top = 0
    gray = sheet.convert("L")
    while top < sheet.height:
        bottom = min(top + page_h, sheet.height)
        if bottom < sheet.height:
            # Move the cut up to the nearest all-white pixel row (max 1/3 page).
            for y in range(bottom, max(top + page_h * 2 // 3, top + 1), -1):
                if gray.crop((0, y - 1, sheet.width, y)).getextrema()[0] >= 250:
                    bottom = y
                    break
        page = Image.new("RGB", (sheet.width, page_h), PAPER)
        page.paste(sheet.crop((0, top, sheet.width, bottom)), (0, 0))
        pages.append(page)
        top = bottom
    return pages


def export_reference_sheet(library: Library, path: str | Path, title: str,
                           layout: Layout, motif: str = "") -> Path:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in (".png", ".pdf"):
        raise ValueError("Export as .png or .pdf")
    sheet = render_reference_sheet(library, title, layout, motif)
    path.parent.mkdir(parents=True, exist_ok=True)
    if suffix == ".pdf":
        pages = paginate(sheet)
        pages[0].save(path, "PDF", resolution=190, save_all=True, append_images=pages[1:])
    else:
        sheet.save(path, "PNG")
    return path
