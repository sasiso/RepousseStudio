"""Tests for v0.2: themes, cut-out, shape suggestion, mirror, outline spacing, AI."""
import json
import sqlite3
import urllib.error

import numpy as np
import pytest
from PIL import Image, ImageDraw

from repousse_studio import ai
from repousse_studio.demo import load_demo_stamps
from repousse_studio.generator import build_layout, suggest_patterns
from repousse_studio.geometry import box_silhouette, min_offset, silhouette_from_image
from repousse_studio.image_tools import Outline, cut_out, suggest_shape
from repousse_studio.library import Library
from repousse_studio.models import PatternItem, Shape
from repousse_studio.render import make_layout, render_preview
from repousse_studio.settings import Settings

req = pytest.mark.req


def make_photo(path, kind="triangle", bg=(20, 20, 22), fg=(150, 145, 135), size=(600, 480)):
    im = Image.new("RGB", size, bg)
    d = ImageDraw.Draw(im)
    w, h = size
    if kind == "triangle":
        d.polygon([(w / 2, 100), (w / 2 + 150, 380), (w / 2 - 150, 380)], fill=fg)
    elif kind == "round":
        d.ellipse([200, 140, 400, 340], fill=fg)
    elif kind == "rect":
        d.rectangle([150, 180, 450, 300], fill=fg)
    elif kind == "diamond":
        d.polygon([(300, 90), (420, 240), (300, 390), (180, 240)], fill=fg)
    elif kind == "ring":  # round with a hole: the hole must be filled
        d.ellipse([200, 140, 400, 340], fill=fg)
        d.ellipse([280, 220, 320, 260], fill=bg)
    im.save(path)
    return path


# ---------------------------------------------------------------- REQ-032 theme
@req("REQ-032")
def test_theme_palettes_explicit(qapp):
    from PySide6.QtGui import QPalette
    from repousse_studio.ui.theme import apply_theme, palette, resolve, stylesheet
    light, dark = palette("light"), palette("dark")
    assert light.color(QPalette.Window).lightness() > 200
    assert dark.color(QPalette.Window).lightness() < 60
    assert dark.color(QPalette.Text).lightness() > 200
    assert resolve("system") in ("light", "dark")
    assert resolve("nonsense") == "light"
    assert "#ececec" in stylesheet("dark")
    assert apply_theme(qapp, "dark") == "dark"
    assert qapp.palette().color(QPalette.Window).lightness() < 60
    apply_theme(qapp, "light")


@req("REQ-032")
def test_theme_menu_persists(qtbot, lib):
    from repousse_studio.ui.main_window import MainWindow
    w = MainWindow(lib)
    qtbot.addWidget(w)
    w.theme_actions["dark"].trigger()
    assert Settings(lib.data_dir).get("theme") == "dark"
    assert w.theme_actions["dark"].isChecked()
    w.set_theme("light")
    assert Settings(lib.data_dir).get("theme") == "light"


@req("REQ-032")
def test_hint_has_single_ampersand(qtbot, lib):
    from repousse_studio.ui.stamp_dialog import StampDialog
    dlg = StampDialog(lib)
    qtbot.addWidget(dlg)
    assert "Save & Next" in dlg.serial_hint.text() and "&&" not in dlg.serial_hint.text()


# ---------------------------------------------------------------- REQ-033 cut-out
@req("REQ-033")
@pytest.mark.parametrize("bg,fg", [((20, 20, 22), (150, 145, 135)), ((240, 238, 232), (90, 85, 80))])
def test_cutout_dark_and_light_backgrounds(tmp_path, bg, fg):
    p = make_photo(tmp_path / "t.png", "round", bg, fg)
    c = cut_out(p)
    assert c.found
    assert abs(c.image.width - 200) <= 6 and abs(c.image.height - 200) <= 6
    a = np.asarray(c.image.getchannel("A"))
    assert a[2, 2] < 50                       # corner outside the circle: transparent
    assert a[a.shape[0] // 2, a.shape[1] // 2] > 200  # centre: solid


@req("REQ-033")
def test_cutout_fills_holes(tmp_path):
    c = cut_out(make_photo(tmp_path / "r.png", "ring"))
    a = np.asarray(c.image.getchannel("A"))
    assert a[a.shape[0] // 2, a.shape[1] // 2] > 200


@req("REQ-033")
def test_cutout_round_rect_none_options(tmp_path):
    p = make_photo(tmp_path / "t.png", "triangle")
    rect = cut_out(p, Outline.RECT)
    assert np.asarray(rect.image.getchannel("A")).min() > 200   # fully solid box
    rnd = cut_out(p, Outline.ROUND)
    assert np.asarray(rnd.image.getchannel("A"))[1, 1] < 50
    whole = cut_out(p, Outline.NONE)
    assert whole.image.size == (600, 480)


@req("REQ-033")
def test_cutout_sensitivity_changes_result(tmp_path):
    im = Image.new("RGB", (400, 400), (20, 20, 20))
    d = ImageDraw.Draw(im)
    d.ellipse([100, 100, 300, 300], fill=(160, 160, 160))
    d.ellipse([60, 60, 340, 340], outline=(70, 70, 70), width=12)  # faint outer rim
    p = tmp_path / "rim.png"
    im.save(p)
    low = cut_out(p, sensitivity=0.0).image.size
    high = cut_out(p, sensitivity=1.0).image.size
    assert high[0] >= low[0]


@req("REQ-033")
def test_cutout_flat_photo_not_found(tmp_path):
    p = tmp_path / "flat.png"
    Image.new("RGB", (300, 300), (128, 128, 128)).save(p)
    c = cut_out(p)
    assert not c.found and "background" in c.message


@req("REQ-033")
def test_library_keeps_original_and_recut(lib, tmp_path):
    p = make_photo(tmp_path / "t.png", "triangle")
    c = cut_out(p)
    s = lib.add_stamp(p, Shape.TRIANGLE, 4, 4, face=c.image)
    assert lib.image_file(s).suffix == ".png"
    assert lib.original_file(s).read_bytes() == p.read_bytes()
    with Image.open(lib.image_file(s)) as im:
        assert im.mode == "RGBA"
    old = (lib.image_file(s), lib.original_file(s))
    recut = cut_out(lib.original_file(s), Outline.ROUND).image
    s2 = lib.update_stamp(s.id, face=recut)          # re-cut from the kept original
    assert lib.original_file(s2).read_bytes() == p.read_bytes()
    assert not old[0].exists()
    lib.purge_stamp(s2.id)
    assert not lib.original_file(s2).exists()


@req("REQ-033")
def test_dialog_cuts_out_and_saves_face(qtbot, lib, tmp_path):
    from repousse_studio.ui.stamp_dialog import StampDialog
    p = make_photo(tmp_path / "t.png", "triangle")
    dlg = StampDialog(lib)
    qtbot.addWidget(dlg)
    dlg.set_photo(str(p))
    assert dlg.cutout is not None and dlg.cutout.found
    assert "triangle" in dlg.cut_info.text().lower()
    dlg.outline.setCurrentIndex(dlg.outline.findData(Outline.NONE))
    assert dlg._face_to_save() is None
    assert not dlg.sensitivity.isEnabled()
    dlg.outline.setCurrentIndex(dlg.outline.findData(Outline.AUTO))
    dlg.save_and_close()
    s = lib.list_stamps()[0]
    assert s.original_path and lib.original_file(s).is_file()


@req("REQ-033")
def test_dialog_no_edge_message(qtbot, lib, tmp_path):
    from repousse_studio.ui.stamp_dialog import StampDialog
    p = tmp_path / "flat.png"
    Image.new("RGB", (300, 300), (128, 128, 128)).save(p)
    dlg = StampDialog(lib)
    qtbot.addWidget(dlg)
    dlg.set_photo(str(p))
    assert "background" in dlg.cut_info.text()
    assert dlg._face_to_save() is None and dlg.save_btn.isEnabled()


@req("REQ-033")
def test_edit_dialog_recut(qtbot, lib, tmp_path):
    from repousse_studio.ui.stamp_dialog import StampDialog
    p = make_photo(tmp_path / "t.png", "triangle")
    s = lib.add_stamp(p, Shape.TRIANGLE, 4, 4, face=cut_out(p).image)
    dlg = StampDialog(lib, stamp=s)
    qtbot.addWidget(dlg)
    dlg.outline.setCurrentIndex(dlg.outline.findData(Outline.RECT))
    assert dlg.recut
    dlg.save_and_close()
    got = lib.get_stamp(s.id)
    with Image.open(lib.image_file(got)) as im:
        assert np.asarray(im.getchannel("A")).min() > 200
    assert got.serial == s.serial


# ---------------------------------------------------------------- REQ-034 shape
@req("REQ-034")
@pytest.mark.parametrize("kind,shape", [("triangle", Shape.TRIANGLE), ("round", Shape.ROUND),
                                        ("diamond", Shape.DIAMOND), ("rect", Shape.OTHER)])
def test_shape_suggested(tmp_path, kind, shape):
    c = cut_out(make_photo(tmp_path / f"{kind}.png", kind))
    assert c.shape == shape


@req("REQ-034")
def test_suggest_shape_square_and_oval():
    sq = np.ones((50, 50), bool)
    assert suggest_shape(sq)[0] == Shape.SQUARE
    yy, xx = np.mgrid[0:60, 0:100]
    oval = ((xx - 50) / 50) ** 2 + ((yy - 30) / 30) ** 2 <= 1
    shape, aspect, _ = suggest_shape(oval)
    assert shape == Shape.OVAL and aspect > 1.5
    assert suggest_shape(np.zeros((5, 5), bool))[0] == Shape.OTHER


@req("REQ-034")
def test_dialog_suggests_shape_and_height_until_user_sets(qtbot, lib, tmp_path):
    from repousse_studio.ui.stamp_dialog import StampDialog
    dlg = StampDialog(lib)
    qtbot.addWidget(dlg)
    dlg.width.setValue(6.0)
    dlg.set_photo(str(make_photo(tmp_path / "r.png", "rect")))   # 300x120 → aspect 2.5
    assert dlg.shape.currentData() == Shape.OTHER
    assert not dlg.same.isChecked() and abs(dlg.height.value() - 2.4) < 0.15
    dlg._shape_touched = True
    dlg.shape.setCurrentIndex(dlg.shape.findData(Shape.SQUARE))
    dlg.set_photo(str(make_photo(tmp_path / "t.png", "triangle")))
    assert dlg.shape.currentData() == Shape.SQUARE  # user's choice kept


# ---------------------------------------------------------------- REQ-035 mirror
@req("REQ-035")
def test_mirror_flag_saved_and_used(lib, tmp_path):
    p = tmp_path / "half.png"
    im = Image.new("RGBA", (100, 50), (0, 0, 0, 0))
    ImageDraw.Draw(im).rectangle([0, 0, 49, 49], fill=(200, 200, 200, 255))  # solid left half
    im.save(p)
    s = lib.add_stamp(p, Shape.OTHER, 4, 2, mirror=False)
    sil = lib.silhouettes(s, 0)
    assert np.nanmax(sil.right) <= 2.05          # solid part on the left
    s = lib.update_stamp(s.id, mirror=True)
    assert s.mirror and lib.get_stamp(s.id).mirror
    sil_m = lib.silhouettes(s, 0)
    assert np.nanmin(sil_m.left) >= 1.95         # flipped: solid part on the right
    img = render_preview(lib, [(s, 0)], 2, repeats=1, px_per_mm=20)
    assert img.width > 0


# ---------------------------------------------------------------- REQ-036 outline spacing
@req("REQ-036")
def test_triangles_nest_with_outline_fit(demo_lib):
    t = demo_lib.find_by_serial("T40-008")
    box = make_layout(demo_lib, [(t, 0), (t, 180)], 60, 0.3, 4.0, "box")
    out = make_layout(demo_lib, [(t, 0), (t, 180)], 60, 0.3, 4.0, "outline")
    assert out.fit == "outline" and box.fit == "box"
    assert out.strike_count > box.strike_count * 1.5
    starts = [p.start_mm for p in out.placements]
    assert starts == sorted(starts)              # stays in order
    assert all(p.end_mm <= 60 for p in out.placements)


@req("REQ-036")
def test_outline_gap_respected_and_no_overlap(demo_lib):
    t = demo_lib.find_by_serial("T40-008")
    gap = 0.4
    lay = make_layout(demo_lib, [(t, 0), (t, 180)], 40, gap, 4.0, "outline")
    sils = [demo_lib.silhouettes(p.stamp, p.rotation) for p in lay.placements]
    for i in range(1, len(lay.placements)):
        a, b = lay.placements[i - 1], lay.placements[i]
        need = min_offset(sils[i - 1], sils[i], gap)
        assert b.start_mm - a.start_mm >= need - 0.02


@req("REQ-036")
def test_boxes_same_with_either_fit(lib):
    sq = box_silhouette(5, 5)
    seq_s = lib  # noqa: F841
    from repousse_studio.models import Stamp
    s = Stamp(1, "S50-001", Shape.SQUARE, 5, 5, "x", "x")
    a = build_layout([(s, 0)], 30, 1, 5)
    b = build_layout([(s, 0)], 30, 1, 5, silhouette_of=lambda st, r: sq)
    assert [p.start_mm for p in a.placements] == [p.start_mm for p in b.placements]


@req("REQ-036")
def test_silhouette_from_image_and_min_offset():
    im = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
    ImageDraw.Draw(im).polygon([(50, 0), (99, 99), (0, 99)], fill=(1, 1, 1, 255))
    up = silhouette_from_image(im, 4, 4)
    down = silhouette_from_image(im.rotate(180), 4, 4)
    assert min_offset(up, down, 0) < 2.5          # nests
    assert min_offset(up, up, 0) > 3.5            # same way up: about a full width
    assert min_offset(box_silhouette(2, 1), box_silhouette(2, 1), 0.5) == pytest.approx(2.5)


@req("REQ-036")
def test_pattern_remembers_fit(demo_lib):
    st = demo_lib.list_stamps()[0]
    p = demo_lib.save_pattern("Box", 5, 0.5, [PatternItem(st.id)], fit="box")
    q = demo_lib.save_pattern("Out", 5, 0.5, [PatternItem(st.id)])
    assert demo_lib.get_pattern(p.id).fit == "box" and demo_lib.get_pattern(q.id).fit == "outline"
    from repousse_studio.library import ValidationError
    with pytest.raises(ValidationError):
        demo_lib.save_pattern("Bad", 5, 0.5, [PatternItem(st.id)], fit="weird")


@req("REQ-036")
def test_studio_fit_switch(qtbot, demo_lib):
    from repousse_studio.ui.studio_page import StudioPage
    page = StudioPage(demo_lib)
    qtbot.addWidget(page)
    page.wire_width.setValue(4.0)
    page.generate()
    flip = next(i for i, s in enumerate(page.suggestions)
                if s.motif == "Flip" and s.sequence[0][0].shape == Shape.TRIANGLE)
    page.list.setCurrentRow(flip)
    n_out = page.layout_.strike_count
    page.fit.setCurrentIndex(page.fit.findData("box"))
    assert page.layout_.strike_count < n_out
    p = page.save_current("x")
    assert p.fit == "box"


# ---------------------------------------------------------------- REQ-037 AI
def fake_reply(patterns):
    return {"content": [{"type": "text", "text": "Here you go:\n" + json.dumps({"patterns": patterns})}]}


@req("REQ-037")
def test_ai_request_contents(demo_lib):
    body = ai.build_request(demo_lib, demo_lib.list_stamps(), 4.0, "floral", 5, "m")
    text = body["messages"][0]["content"][-1]["text"]
    assert body["model"] == "m" and "floral" in text and "4 mm" in text
    assert "T40-008" in text and "R60-003" not in text   # 6 mm stamp does not fit 4 mm wire
    assert body["messages"][0]["content"][0]["type"] == "image"


@req("REQ-037")
def test_ai_valid_ideas_kept_invalid_dropped(demo_lib):
    calls = []

    def transport(url, headers, body, timeout):
        calls.append((url, headers))
        return fake_reply([
            {"name": "Nest", "why": "triangles nest", "sequence": [
                {"serial": "T40-008", "rotation": 0}, {"serial": "t40-008", "rotation": 180}]},
            {"name": "Too wide", "sequence": [{"serial": "R60-003", "rotation": 0}]},
            {"name": "Ghost", "sequence": [{"serial": "Z99-999", "rotation": 0}]},
            {"name": "Bad rot", "sequence": [{"serial": "T40-008", "rotation": 45}]},
            {"name": "Empty", "sequence": []},
        ])

    r = ai.ask_for_patterns(demo_lib, 4.0, "", "key", "m", transport=transport)
    assert [s.name for s in r.suggestions] == ["Nest"]
    assert r.suggestions[0].note == "triangles nest" and r.suggestions[0].motif == "AI"
    assert len(r.rejected) == 4 and "4 skipped" in r.message
    assert calls[0][1]["x-api-key"] == "key"


@req("REQ-037")
def test_ai_errors_are_plain(demo_lib):
    assert "API key" in ai.ask_for_patterns(demo_lib, 4, "", "", "m").message
    assert "No stamps fit" in ai.ask_for_patterns(demo_lib, 0.5, "", "k", "m").message

    def unreadable(*a):
        return {"content": [{"type": "text", "text": "sorry"}]}
    assert "could not be read" in ai.ask_for_patterns(demo_lib, 4, "", "k", "m", transport=unreadable).message

    def offline(*a):
        raise urllib.error.URLError("no network")
    assert "internet" in ai.ask_for_patterns(demo_lib, 4, "", "k", "m", transport=offline).message

    def denied(*a):
        raise urllib.error.HTTPError("u", 401, "no", {}, None)
    assert "Check the API key" in ai.ask_for_patterns(demo_lib, 4, "", "k", "m", transport=denied).message


@req("REQ-037")
def test_studio_ai_flow(qtbot, demo_lib, monkeypatch):
    from repousse_studio.ui.studio_page import StudioPage
    page = StudioPage(demo_lib)
    qtbot.addWidget(page)
    page.wire_width.setValue(4.0)
    page.generate()
    n = len(page.suggestions)
    page.ai_clicked()                       # no key yet
    assert "API key" in page.message.text()
    page.settings.set("api_key", "k")
    page.ai_sync = True
    page.ai_transport = lambda *a: fake_reply(
        [{"name": "Zig", "why": "w", "sequence": [{"serial": "T40-008", "rotation": 0},
                                                  {"serial": "T40-008", "rotation": 180}]}])
    monkeypatch.setattr(page, "_ask_ai_brief", lambda: ("zigzag", True))
    page.ai_clicked()
    assert page.suggestions[0].name == "Zig" and len(page.suggestions) == n + 1
    assert page.title.text() == "AI: Zig"
    assert "Idea: w" in page.steps.toPlainText()
    assert page.ai_btn.isEnabled()


@req("REQ-037")
def test_studio_ai_runs_in_background(qtbot, demo_lib):
    from repousse_studio.ui.studio_page import StudioPage
    page = StudioPage(demo_lib)
    qtbot.addWidget(page)
    page.settings.set("api_key", "k")
    page.wire_width.setValue(4.0)
    page.ai_transport = lambda *a: fake_reply(
        [{"name": "Bg", "sequence": [{"serial": "T40-008", "rotation": 0}]}])
    page.ask_ai("")
    assert not page.ai_btn.isEnabled()      # busy while the worker runs
    qtbot.waitUntil(lambda: page.ai_btn.isEnabled(), timeout=5000)
    assert any(s.name == "Bg" for s in page.suggestions)


# ---------------------------------------------------------------- REQ-038 settings & upgrade
@req("REQ-038")
def test_settings_persist_and_env(tmp_path, monkeypatch):
    s = Settings(tmp_path)
    assert s.get("theme") == "light"
    s.set("theme", "dark")
    s.set("api_key", " abc ")
    assert Settings(tmp_path).get("theme") == "dark"
    assert Settings(tmp_path).api_key == "abc"
    with pytest.raises(ValueError):
        s.set("theme", "pink")
    with pytest.raises(KeyError):
        s.set("nope", 1)
    s.set("api_key", "")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "envkey")
    assert Settings(tmp_path).api_key == "envkey"
    (tmp_path / "settings.json").write_text("{broken")
    assert Settings(tmp_path).get("theme") == "light"


@req("REQ-038")
def test_settings_dialog_saves(qtbot, lib):
    from repousse_studio.ui.settings_dialog import SettingsDialog
    st = Settings(lib.data_dir)
    dlg = SettingsDialog(st)
    qtbot.addWidget(dlg)
    dlg.theme.setCurrentIndex(dlg.theme.findData("system"))
    dlg.api_key.setText("  key1 ")
    dlg.model.setText("")
    dlg.save()
    st2 = Settings(lib.data_dir)
    assert (st2.get("theme"), st2.get("api_key"), st2.get("ai_model")) == ("system", "key1", "claude-sonnet-5-5")


@req("REQ-038")
def test_old_v1_library_upgraded(tmp_path, photo):
    d = tmp_path / "old"
    d.mkdir()
    con = sqlite3.connect(d / "library.sqlite3")
    con.executescript("""
    CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    INSERT INTO meta VALUES('schema_version','1'),('serial_seq','1');
    CREATE TABLE stamps (id INTEGER PRIMARY KEY AUTOINCREMENT, serial TEXT NOT NULL UNIQUE,
      shape TEXT NOT NULL, width_mm REAL NOT NULL, height_mm REAL NOT NULL, image_path TEXT NOT NULL,
      thumb_path TEXT NOT NULL, name TEXT NOT NULL DEFAULT '', tags TEXT NOT NULL DEFAULT '[]',
      notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, deleted_at TEXT);
    INSERT INTO stamps(serial,shape,width_mm,height_mm,image_path,thumb_path,created_at)
      VALUES('R50-001','round',5,5,'a.png','a.png','now');
    CREATE TABLE patterns (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
      wire_width_mm REAL NOT NULL, wire_length_mm REAL NOT NULL DEFAULT 180, spacing_mm REAL NOT NULL,
      motif TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
    INSERT INTO patterns(name,wire_width_mm,spacing_mm,created_at) VALUES('P',5,0.5,'now');
    """)
    con.commit()
    con.close()
    lib = Library(d)
    try:
        assert lib.schema_version() == 2
        s = lib.find_by_serial("R50-001")
        assert s.mirror is False and s.original_path == ""
        assert lib.list_patterns()[0].fit == "box"      # old patterns keep box spacing
        assert lib.add_stamp(photo, Shape.ROUND, 5, 5).serial == "R50-002"
    finally:
        lib.close()


@req("REQ-029")
def test_late_timer_after_library_closed_is_harmless(qtbot, tmp_path):
    from repousse_studio.ui.studio_page import StudioPage
    lib = Library(tmp_path / "x")
    page = StudioPage(lib)
    qtbot.addWidget(page)
    page.wire_width.setValue(3.0)   # starts the regenerate timer
    lib.close()
    assert not lib.is_open
    page.generate()                 # what the timer would do: must not raise
    page.select(0)
