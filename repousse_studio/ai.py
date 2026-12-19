"""AI pattern ideas from the user's own stamps, via the Claude API.

The model only proposes; every idea is checked here (known serial, allowed
rotation, fits the wire) before it is shown. Uses the standard library for
HTTP, so there is no extra dependency.
"""
from __future__ import annotations

import base64
import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Callable

from PIL import Image, ImageDraw

from .generator import Suggestion, fitting_candidates
from .library import Library
from .models import ROTATIONS, Stamp
from .render import font

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"
MAX_STAMPS = 40
MAX_SEQUENCE = 8

Transport = Callable[[str, dict, bytes, float], dict]


@dataclass
class AIResult:
    suggestions: list[Suggestion] = field(default_factory=list)
    message: str = ""
    rejected: list[str] = field(default_factory=list)


def contact_sheet(library: Library, stamps: list[Stamp], cell: int = 120, cols: int = 8) -> bytes:
    """One PNG with every stamp face and its serial, so the model can see them."""
    rows = max(1, -(-len(stamps) // cols))
    sheet = Image.new("RGB", (cols * cell, rows * (cell + 22)), (255, 255, 255))
    d = ImageDraw.Draw(sheet)
    f = font(14)
    for i, s in enumerate(stamps):
        r, c = divmod(i, cols)
        x, y = c * cell, r * (cell + 22)
        try:
            with Image.open(library.thumb_file(s)) as im:
                face = im.convert("RGBA")
            face.thumbnail((cell - 12, cell - 12))
            sheet.paste(face, (x + (cell - face.width) // 2, y + 4), face)
        except OSError:
            pass
        d.text((x + cell / 2, y + cell + 2), s.serial, fill=(0, 0, 0), font=f, anchor="mt")
    from io import BytesIO
    buf = BytesIO()
    sheet.save(buf, "PNG")
    return buf.getvalue()


def build_request(library: Library, stamps: list[Stamp], wire_width_mm: float, brief: str,
                  count: int, model: str, with_images: bool = True) -> dict:
    cands = fitting_candidates(stamps, wire_width_mm, min_fill=0.3)[:MAX_STAMPS]
    rows = [
        {
            "serial": c.stamp.serial,
            "name": c.stamp.name,
            "shape": c.stamp.shape.value,
            "width_mm": c.stamp.width_mm,
            "height_mm": c.stamp.height_mm,
            "tags": c.stamp.tags,
            "fits_wire_at_rotations": [r for r in ROTATIONS if c.stamp.across(r) <= wire_width_mm + 1e-9],
        }
        for c in cands
    ]
    instructions = (
        "You design repoussé / chasing stamp patterns for gold wire in a jewellery workshop.\n"
        f"Wire width: {wire_width_mm:g} mm. The wire runs left to right; each pattern is a short "
        "repeat unit of stamp strikes that is repeated along the wire.\n"
        f"Client brief: {brief.strip() or 'none — make a varied set of attractive ideas'}\n\n"
        "Use ONLY these stamps (serial = id engraved on the tool). A stamp may only be used at a "
        "rotation listed for it, otherwise it does not fit across the wire:\n"
        f"{json.dumps(rows, indent=1)}\n\n"
        f"Return {count} different pattern ideas as JSON only, no other text:\n"
        '{"patterns": [{"name": "short name", "why": "one short sentence", '
        '"sequence": [{"serial": "R50-001", "rotation": 0}]}]}\n'
        f"Each sequence has 1 to {MAX_SEQUENCE} strikes. Rotation is clockwise degrees: "
        "0, 90, 180 or 270. Favour balanced rhythm, symmetry and contrast of shapes."
    )
    content: list[dict] = []
    if with_images and cands:
        png = contact_sheet(library, [c.stamp for c in cands])
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                     "data": base64.b64encode(png).decode()}})
    content.append({"type": "text", "text": instructions})
    return {"model": model, "max_tokens": 4000, "messages": [{"role": "user", "content": content}]}


def _extract_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON in the reply")
    return json.loads(m.group(0))


def parse_reply(reply: dict, stamps: list[Stamp], wire_width_mm: float) -> AIResult:
    text = "".join(b.get("text", "") for b in reply.get("content", []) if b.get("type") == "text")
    try:
        data = _extract_json(text)
    except ValueError as e:
        return AIResult(message=f"The AI reply could not be read ({e}). Try again.")
    by_serial = {s.serial: s for s in stamps if not s.in_trash}
    out, rejected = [], []
    for i, p in enumerate(data.get("patterns", []) or []):
        name = str(p.get("name") or f"Idea {i + 1}")[:60]
        seq_in = p.get("sequence") or []
        problem = ""
        seq: list[tuple[Stamp, int]] = []
        if not (1 <= len(seq_in) <= MAX_SEQUENCE):
            problem = "wrong length"
        for item in seq_in:
            if problem:
                break
            serial = str(item.get("serial", "")).strip().upper()
            try:
                rot = int(item.get("rotation", 0)) % 360
            except (TypeError, ValueError):
                rot = -1
            st = by_serial.get(serial)
            if st is None:
                problem = f"unknown stamp {serial}"
            elif rot not in ROTATIONS:
                problem = f"bad rotation {item.get('rotation')}"
            elif st.across(rot) > wire_width_mm + 1e-9:
                problem = f"{serial} does not fit {wire_width_mm:g} mm at {rot}°"
            else:
                seq.append((st, rot))
        if problem:
            rejected.append(f"{name}: {problem}")
            continue
        out.append(Suggestion("AI", seq, score=1.0, name=name, note=str(p.get("why", ""))[:200]))
    msg = f"{len(out)} AI ideas."
    if rejected:
        msg += f" {len(rejected)} skipped (did not fit the rules)."
    return AIResult(out, msg, rejected)


def http_transport(url: str, headers: dict, body: bytes, timeout: float) -> dict:
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


@dataclass
class PreparedRequest:
    """Everything needed to call the API, gathered on the UI thread (DB access),
    so only the network call runs in the background."""
    body: bytes = b""
    stamps: list[Stamp] = field(default_factory=list)
    wire_width_mm: float = 0.0
    message: str = ""  # set when there is nothing to send


def prepare(library: Library, wire_width_mm: float, brief: str, api_key: str, model: str,
            count: int = 8) -> PreparedRequest:
    if not api_key:
        return PreparedRequest(message="Add your Claude API key in File → Settings to use AI ideas.")
    stamps = library.list_stamps()
    if not fitting_candidates(stamps, wire_width_mm, min_fill=0.3):
        return PreparedRequest(message=f"No stamps fit {wire_width_mm:g} mm wire.")
    body = json.dumps(build_request(library, stamps, wire_width_mm, brief, count, model)).encode()
    return PreparedRequest(body, stamps, wire_width_mm)


def send(prep: PreparedRequest, api_key: str, transport: Transport | None = None,
         timeout: float = 120) -> AIResult:
    """Network call + validation. Touches no database (safe in a worker thread)."""
    if prep.message:
        return AIResult(message=prep.message)
    headers = {"x-api-key": api_key, "anthropic-version": API_VERSION,
               "content-type": "application/json"}
    try:
        reply = (transport or http_transport)(API_URL, headers, prep.body, timeout)
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = json.loads(e.read().decode()).get("error", {}).get("message", "")
        except Exception:
            pass
        hint = " Check the API key in Settings." if e.code in (401, 403) else ""
        return AIResult(message=f"AI request failed ({e.code}). {detail}{hint}".strip())
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        return AIResult(message=f"Could not reach the AI service: {e}. Check the internet connection.")
    return parse_reply(reply, prep.stamps, prep.wire_width_mm)


def ask_for_patterns(library: Library, wire_width_mm: float, brief: str, api_key: str,
                     model: str, count: int = 8, transport: Transport | None = None,
                     timeout: float = 120) -> AIResult:
    """prepare + send in one go (same thread)."""
    prep = prepare(library, wire_width_mm, brief, api_key, model, count)
    return send(prep, api_key, transport, timeout)
