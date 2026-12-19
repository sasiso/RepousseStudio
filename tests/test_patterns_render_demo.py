import pytest
from PIL import Image

from repousse_studio.demo import DEMO_STAMPS, load_demo_stamps
from repousse_studio.generator import build_layout, suggest_patterns
from repousse_studio.library import ValidationError
from repousse_studio.models import PatternItem, Shape
from repousse_studio.render import (
    export_reference_sheet,
    render_preview,
    render_reference_sheet,
    wrap_rows,
)

req = pytest.mark.req


@req("REQ-012")
def test_demo_stamps_loaded(lib):
    added = load_demo_stamps(lib)
    assert len(added) == len(DEMO_STAMPS) == 12
    assert lib.count_stamps() == 12
    assert {s.shape for s in added} == set(Shape)
    for s in added:
        assert lib.image_file(s).is_file() and lib.thumb_file(s).is_file()
        assert "demo" in s.tags


@req("REQ-012")
def test_demo_faces_match_aspect(lib):
    for s in load_demo_stamps(lib):
        with Image.open(lib.image_file(s)) as im:
            assert abs(im.width / im.height - s.width_mm / s.height_mm) < 0.05


@req("REQ-018")
def test_save_list_rename_delete(demo_lib):
    s = suggest_patterns(demo_lib.list_stamps(), 5.0).suggestions[1]
    p = demo_lib.save_pattern("Bangle A", 5.0, 0.5, s.items, motif=s.motif, wire_length_mm=60)
    got = demo_lib.get_pattern(p.id)
    assert got.name == "Bangle A" and got.items == s.items
    assert (got.wire_width_mm, got.wire_length_mm, got.spacing_mm, got.motif) == (5, 60, 0.5, s.motif)
    assert [x.id for x in demo_lib.list_patterns()] == [p.id]
    assert demo_lib.rename_pattern(p.id, "Bangle B").name == "Bangle B"
    demo_lib.delete_pattern(p.id)
    assert demo_lib.list_patterns() == []


@req("REQ-018")
def test_save_pattern_validation(demo_lib):
    st = demo_lib.list_stamps()[0]
    with pytest.raises(ValidationError, match="name"):
        demo_lib.save_pattern("  ", 5, 0.5, [PatternItem(st.id)])
    with pytest.raises(ValidationError, match="at least one"):
        demo_lib.save_pattern("x", 5, 0.5, [])
    with pytest.raises(ValidationError, match="does not exist"):
        demo_lib.save_pattern("x", 5, 0.5, [PatternItem(9999)])
    with pytest.raises(ValidationError, match="Rotation"):
        demo_lib.save_pattern("x", 5, 0.5, [PatternItem(st.id, 45)])
    with pytest.raises(ValidationError, match="Spacing"):
        demo_lib.save_pattern("x", 5, -1, [PatternItem(st.id)])
    with pytest.raises(ValidationError, match="length"):
        demo_lib.save_pattern("x", 5, 0, [PatternItem(st.id)], wire_length_mm=0)
    p = demo_lib.save_pattern("x", 5, 0, [PatternItem(st.id)])
    with pytest.raises(ValidationError):
        demo_lib.rename_pattern(p.id, "")


@req("REQ-019")
def test_pattern_flagged_when_stamp_trashed_or_purged(demo_lib):
    a, b = demo_lib.list_stamps()[:2]
    p = demo_lib.save_pattern("P", 5, 0.5, [PatternItem(a.id), PatternItem(b.id)])
    assert not demo_lib.get_pattern(p.id).needs_attention
    demo_lib.trash_stamp(a.id)
    assert demo_lib.get_pattern(p.id).needs_attention
    demo_lib.restore_stamp(a.id)
    assert not demo_lib.get_pattern(p.id).needs_attention
    demo_lib.purge_stamp(b.id)
    assert demo_lib.get_pattern(p.id).needs_attention
    assert demo_lib.pattern_stamps(demo_lib.get_pattern(p.id))[1][0] is None


@req("REQ-020")
@pytest.mark.parametrize("ext", [".png", ".pdf"])
def test_export_reference_sheet(demo_lib, tmp_path, ext):
    s = suggest_patterns(demo_lib.list_stamps(), 5.0).suggestions[2]
    lay = build_layout(s.sequence, 120, 0.5, 5.0)
    out = export_reference_sheet(demo_lib, tmp_path / f"sheet{ext}", "My pattern", lay, s.motif)
    assert out.is_file() and out.stat().st_size > 1000
    if ext == ".pdf":
        assert out.read_bytes()[:4] == b"%PDF"


@req("REQ-020")
def test_sheet_grows_with_steps_and_rejects_bad_ext(demo_lib, tmp_path):
    s = suggest_patterns(demo_lib.list_stamps(), 5.0).suggestions[0]
    short = render_reference_sheet(demo_lib, "t", build_layout(s.sequence, 20, 0.5, 5.0))
    long = render_reference_sheet(demo_lib, "t", build_layout(s.sequence, 600, 0.5, 5.0))
    assert long.height > short.height
    with pytest.raises(ValueError):
        export_reference_sheet(demo_lib, tmp_path / "x.jpg", "t", build_layout(s.sequence, 20, 0.5, 5.0))


@req("REQ-020")
def test_preview_and_wrap(demo_lib):
    s = suggest_patterns(demo_lib.list_stamps(), 5.0).suggestions[0]
    img = render_preview(demo_lib, s.sequence, 5.0, repeats=3, px_per_mm=40)
    assert img.width > img.height
    clear = render_preview(demo_lib, s.sequence, 5.0, background=None)
    assert clear.mode == "RGBA" and clear.getpixel((0, 0))[3] == 0
    wrapped = wrap_rows(img, img.width // 2 + 1)
    assert wrapped.width <= img.width // 2 + 1 and wrapped.height > img.height


@req("REQ-030")
def test_rows_never_split_a_stamp(demo_lib):
    from repousse_studio.render import split_layout
    s = suggest_patterns(demo_lib.list_stamps(), 5.0).suggestions[1]
    lay = build_layout(s.sequence, 180, 0.5, 5.0)
    rows = split_layout(lay, 40)
    assert sum(len(r.placements) for r in rows) == lay.strike_count
    steps = [p.step for r in rows for p in r.placements]
    assert steps == list(range(1, lay.strike_count + 1))
    for r in rows:
        assert r.placements[0].start_mm == 0
        assert r.placements[-1].end_mm <= 40


@req("REQ-030")
def test_pdf_is_paginated_a4(demo_lib, tmp_path):
    from repousse_studio.render import A4_RATIO, paginate, render_reference_sheet
    s = suggest_patterns(demo_lib.list_stamps(), 5.0).suggestions[0]
    lay = build_layout(s.sequence, 900, 0.5, 5.0)
    sheet = render_reference_sheet(demo_lib, "Long", lay)
    pages = paginate(sheet)
    assert len(pages) >= 2
    for p in pages:
        assert abs(p.height / p.width - A4_RATIO) < 0.01
    out = export_reference_sheet(demo_lib, tmp_path / "long.pdf", "Long", lay)
    assert out.read_bytes().count(b"/Type /Page\n") + out.read_bytes().count(b"/Type /Page ") >= 1
