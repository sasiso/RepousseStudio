"""Pattern suggestions and bench layout for a given wire.

The wire runs left-to-right. A motif is a short repeating unit such as
A-B (Alternate). Letters are filled with stamps that fit across the wire.
"""
from __future__ import annotations

import itertools
import random
from dataclasses import dataclass, field
from typing import Callable

from .geometry import min_offset
from .models import PatternItem, Stamp

# Each motif: list of (letter, extra rotation). Flip = same stamp turned 180°.
MOTIFS: dict[str, list[tuple[str, int]]] = {
    "Single": [("A", 0)],
    "Alternate": [("A", 0), ("B", 0)],
    "Triple": [("A", 0), ("B", 0), ("C", 0)],
    "Double-Single": [("A", 0), ("A", 0), ("B", 0)],
    "Mirror": [("A", 0), ("B", 0), ("C", 0), ("B", 0)],
    "Flip": [("A", 0), ("A", 180)],
}

DEFAULT_MIN_FILL = 0.5


@dataclass(frozen=True)
class Candidate:
    stamp: Stamp
    rotation: int  # 0 or 90 — the orientation that fits across the wire
    fill: float  # across / wire width (0..1]


@dataclass
class Suggestion:
    motif: str
    sequence: list[tuple[Stamp, int]]  # one repeat unit: (stamp, rotation)
    score: float
    name: str = ""  # e.g. a name the AI gave the idea
    note: str = ""

    @property
    def items(self) -> list[PatternItem]:
        return [PatternItem(s.id, r) for s, r in self.sequence]

    @property
    def serials(self) -> list[str]:
        return [s.serial for s, _ in self.sequence]

    @property
    def title(self) -> str:
        if self.name:
            return f"{self.motif}: {self.name}"
        unique: list[str] = []
        for s in self.serials:
            if s not in unique:
                unique.append(s)
        return f"{self.motif}: " + " + ".join(unique)


@dataclass
class SuggestionResult:
    suggestions: list[Suggestion] = field(default_factory=list)
    message: str = ""
    candidates: list[Candidate] = field(default_factory=list)


def fitting_candidates(
    stamps: list[Stamp], wire_width_mm: float, min_fill: float = DEFAULT_MIN_FILL
) -> list[Candidate]:
    """Best orientation per stamp that fits across the wire and fills enough of it."""
    out: list[Candidate] = []
    for s in stamps:
        if s.in_trash:
            continue
        best: Candidate | None = None
        for rot in (0, 90):
            across = s.across(rot)
            if across <= wire_width_mm + 1e-9:
                fill = across / wire_width_mm
                if fill + 1e-9 >= min_fill and (best is None or fill > best.fill):
                    best = Candidate(s, rot, round(fill, 4))
        if best:
            out.append(best)
    out.sort(key=lambda c: (-c.fill, c.stamp.serial))
    return out


def _assignments(motif: str, pool: list[Candidate]) -> list[dict[str, Candidate]]:
    """Letter -> candidate maps, one per visually different repeating pattern."""
    if motif in ("Single", "Flip"):
        return [{"A": c} for c in pool]
    if motif == "Alternate":  # A-B repeated looks the same as B-A
        return [{"A": a, "B": b} for a, b in itertools.combinations(pool, 2)]
    if motif == "Double-Single":  # A-A-B differs from B-B-A
        return [{"A": a, "B": b} for a, b in itertools.permutations(pool, 2)]
    if motif == "Triple":  # cyclic shifts are equal; A-B-C and A-C-B differ
        out = []
        for a, b, c in itertools.combinations(pool, 3):
            out.append({"A": a, "B": b, "C": c})
            out.append({"A": a, "B": c, "C": b})
        return out
    if motif == "Mirror":  # A-B-C-B: B in the middle, ends A/C unordered
        out = []
        for b in pool:
            others = [c for c in pool if c is not b]
            for a, c in itertools.combinations(others, 2):
                out.append({"A": a, "B": b, "C": c})
        return out
    raise KeyError(motif)


def _score(cands: list[Candidate]) -> float:
    fills = [c.fill for c in cands]
    alongs = [c.stamp.along(c.rotation) for c in cands]
    spread = (max(alongs) - min(alongs)) / max(alongs) if len(alongs) > 1 else 0.0
    return round(sum(fills) / len(fills) - 0.3 * spread, 4)


def suggest_patterns(
    stamps: list[Stamp],
    wire_width_mm: float,
    min_fill: float = DEFAULT_MIN_FILL,
    max_results: int = 24,
    seed: int = 0,
    pool_size: int = 8,
) -> SuggestionResult:
    if wire_width_mm <= 0:
        return SuggestionResult(message="Enter a wire width above 0 mm")
    cands = fitting_candidates(stamps, wire_width_mm, min_fill)
    if not cands:
        return SuggestionResult(
            message=(
                f"No stamps are {wire_width_mm:.1f} mm or narrower and fill at least "
                f"{min_fill:.0%} of the wire. Try a wider wire or lower the fill."
            )
        )
    pool = cands[:pool_size]
    rng = random.Random(seed)
    per_motif: dict[str, list[Suggestion]] = {}
    for motif, spec in MOTIFS.items():
        options: list[Suggestion] = []
        for mapping in _assignments(motif, pool):
            seq = [(mapping[l].stamp, (mapping[l].rotation + extra) % 360) for l, extra in spec]
            options.append(Suggestion(motif, seq, _score(list(mapping.values()))))
        rng.shuffle(options)
        options.sort(key=lambda o: -o.score)  # stable: ties keep the seeded order
        per_motif[motif] = options

    # Round-robin across motifs so every type shows up near the top.
    results: list[Suggestion] = []
    seen: set[tuple] = set()
    while len(results) < max_results and any(per_motif.values()):
        for motif in MOTIFS:
            bucket = per_motif[motif]
            while bucket:
                s = bucket.pop(0)
                key = (s.motif, tuple((st.id, r) for st, r in s.sequence))
                if key not in seen:
                    seen.add(key)
                    results.append(s)
                    break
            if len(results) >= max_results:
                break
    return SuggestionResult(suggestions=results, candidates=cands)


# ------------------------------------------------------------------ layout
@dataclass(frozen=True)
class Placement:
    step: int
    stamp: Stamp
    rotation: int
    start_mm: float
    end_mm: float

    @property
    def centre_mm(self) -> float:
        return round((self.start_mm + self.end_mm) / 2, 2)


@dataclass
class Layout:
    wire_width_mm: float
    wire_length_mm: float
    spacing_mm: float
    placements: list[Placement]

    @property
    def strike_count(self) -> int:
        return len(self.placements)

    fit: str = "box"

    @property
    def used_length_mm(self) -> float:
        return max((p.end_mm for p in self.placements), default=0.0)

    def steps(self) -> list[str]:
        return [
            f"{p.step:>3}. {p.stamp.serial}  rotate {p.rotation:>3}°  from {p.start_mm:.1f} to {p.end_mm:.1f} mm"
            for p in self.placements
        ]


FITS = ("outline", "box")


def build_layout(
    sequence: list[tuple[Stamp, int]],
    wire_length_mm: float,
    spacing_mm: float = 0.5,
    wire_width_mm: float = 0.0,
    max_strikes: int = 2000,
    silhouette_of: Callable | None = None,
) -> Layout:
    """Repeat the motif from 0 mm until the next strike would pass the wire end.

    Box fit (default): each strike starts `spacing_mm` after the previous box ends.
    Outline fit (pass `silhouette_of(stamp, rotation)`): each strike moves as close
    as its real outline allows, keeping `spacing_mm` between outlines — so shapes
    such as triangles can nest.
    """
    if not sequence:
        raise ValueError("Sequence is empty")
    if wire_length_mm <= 0:
        raise ValueError("Wire length must be above 0 mm")
    if spacing_mm < 0:
        raise ValueError("Spacing cannot be negative")
    placements: list[Placement] = []
    sils: list = []
    pos = 0.0
    i = 0
    while len(placements) < max_strikes:
        stamp, rot = sequence[i % len(sequence)]
        length = stamp.along(rot)
        if silhouette_of is not None:
            sil = silhouette_of(stamp, rot)
            if placements:
                prev = placements[-1].start_mm
                pos = prev  # never step backwards
                for p, ps in list(zip(placements, sils))[-4:]:
                    pos = max(pos, p.start_mm + min_offset(ps, sil, spacing_mm))
                # Never closer than the previous strike's start + a sliver,
                # so strikes stay in order along the wire.
                pos = max(pos, prev + 0.05)
        end = pos + length
        if end > wire_length_mm + 1e-9:
            break
        placements.append(Placement(len(placements) + 1, stamp, rot, round(pos, 2), round(end, 2)))
        if silhouette_of is not None:
            sils.append(sil)
        else:
            pos = end + spacing_mm
        i += 1
    return Layout(wire_width_mm, wire_length_mm, spacing_mm, placements,
                  fit="outline" if silhouette_of is not None else "box")
