"""UI tests (pytest-qt, offscreen). Dialogs are driven directly, never exec()'d."""
import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent, QKeySequence
from PySide6.QtWidgets import QTabWidget

from repousse_studio.models import Shape
from repousse_studio.ui.client_mode import ClientModeWindow
from repousse_studio.ui.main_window import MainWindow
from repousse_studio.ui.patterns_page import PatternsPage
from repousse_studio.ui.stamp_dialog import StampDialog
from repousse_studio.ui.trash_dialog import TrashDialog

req = pytest.mark.req


@pytest.fixture
def win(qtbot, lib, monkeypatch):
    w = MainWindow(lib)
    qtbot.addWidget(w)
    # Never block on dialogs in tests.
    monkeypatch.setattr(w.stamps, "_exec", lambda dlg: 0)
    w.show()
    return w


def drop_file(widget, path):
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(path))])
    ev = QDropEvent(QPointF(10, 10), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    widget.dropEvent(ev)


# ---------------------------------------------------------------- REQ-021
@req("REQ-021")
def test_main_window_tabs(win):
    tabs: QTabWidget = win.tabs
    assert [tabs.tabText(i) for i in range(tabs.count())] == ["Stamps", "Pattern Studio", "Saved Patterns"]


@req("REQ-021")
def test_shortcuts(win):
    assert win.act_add.shortcut() == QKeySequence("Ctrl+N")
    assert win.act_find.shortcut() == QKeySequence("Ctrl+F")
    assert win.act_client.shortcut() == QKeySequence("F11")
    assert win.act_delete.shortcut() == QKeySequence("Delete")
    assert win.act_undo.shortcut() == QKeySequence("Ctrl+Z")


@req("REQ-021")
def test_ctrl_f_focuses_search(win, qtbot):
    win.tabs.setCurrentIndex(1)
    win.act_find.trigger()
    assert win.tabs.currentWidget() is win.stamps
    qtbot.waitUntil(lambda: win.stamps.search.hasFocus() or not win.isActiveWindow())


@req("REQ-021")
def test_delete_key_only_on_stamps_tab(win, add):
    s = add()
    win.stamps.refresh()
    win.stamps.select_stamp(s.id)
    win.tabs.setCurrentIndex(1)
    assert not win.act_delete.isEnabled()
    win.delete_selected()
    assert win.library.count_stamps() == 1
    win.tabs.setCurrentIndex(0)
    assert win.act_delete.isEnabled()
    win.act_delete.trigger()
    assert win.library.count_stamps() == 0


@req("REQ-021")
def test_empty_library_shows_welcome_then_grid(win, add):
    assert win.stamps.empty.isVisible() and not win.stamps.grid.isVisible()
    win.stamps.demo_btn.click()
    assert win.library.count_stamps() == 12
    assert win.stamps.grid.isVisible() and not win.stamps.empty.isVisible()
    assert win.stamps.grid.count() == 12
    assert "12 stamps" in win.stamps.count.text()


@req("REQ-021")
def test_stamps_page_search_and_filters(win, add):
    add(Shape.ROUND, 5, name="Flower")
    add(Shape.SQUARE, 3, name="Grid")
    page = win.stamps
    page.refresh()
    page.search.setText("flow")
    assert page.grid.count() == 1 and "Showing 1 of 2" in page.count.text()
    page.search.clear()
    page.shape.setCurrentIndex(page.shape.findData(Shape.SQUARE))
    assert page.grid.count() == 1
    page.shape.setCurrentIndex(0)
    page.max_size.setValue(4)
    assert page.grid.count() == 1


# ---------------------------------------------------------------- REQ-022
@req("REQ-022")
def test_add_dialog_save_disabled_until_photo(qtbot, lib, photo):
    dlg = StampDialog(lib)
    qtbot.addWidget(dlg)
    assert not dlg.save_btn.isEnabled() and not dlg.next_btn.isEnabled()
    dlg.set_photo(str(photo))
    assert dlg.save_btn.isEnabled()


@req("REQ-022")
def test_add_dialog_live_serial_preview(qtbot, lib):
    dlg = StampDialog(lib)
    qtbot.addWidget(dlg)
    assert dlg.serial_label.text() == "Serial will be: R50-001"
    dlg.shape.setCurrentIndex(dlg.shape.findData(Shape.TRIANGLE))
    dlg.width.setValue(3.5)
    assert dlg.serial_label.text() == "Serial will be: T35-001"
    dlg.same.setChecked(False)
    dlg.height.setValue(6)
    assert dlg.serial_label.text() == "Serial will be: T60-001"


@req("REQ-022")
def test_add_dialog_drop_photo(qtbot, lib, photo):
    dlg = StampDialog(lib)
    qtbot.addWidget(dlg)
    drop_file(dlg.photo, photo)
    assert dlg.photo_path == str(photo)
    assert not dlg.photo.pixmap().isNull()


@req("REQ-022")
def test_add_dialog_bad_photo_shows_error(qtbot, lib, tmp_path):
    bad = tmp_path / "bad.png"
    bad.write_text("nope")
    dlg = StampDialog(lib)
    qtbot.addWidget(dlg)
    dlg.set_photo(str(bad))
    assert "Not a readable image" in dlg.error.text()
    assert not dlg.save_btn.isEnabled()


@req("REQ-022")
def test_add_dialog_save_and_next(qtbot, lib, photo):
    dlg = StampDialog(lib)
    qtbot.addWidget(dlg)
    dlg.set_photo(str(photo))
    dlg.name.setText("One")
    dlg.save_and_next()
    assert lib.count_stamps() == 1
    assert dlg.photo_path is None and dlg.name.text() == ""
    assert "R50-001" in dlg.engrave.text() and dlg.engrave.isVisibleTo(dlg)  # what to engrave
    assert dlg.serial_label.text() == "Serial will be: R50-002"
    assert dlg.width.value() == 5.0  # size kept for the next stamp
    dlg.set_photo(str(photo))
    dlg.save_and_close()
    assert lib.count_stamps() == 2


@req("REQ-022")
def test_edit_dialog_shows_fixed_serial(qtbot, lib, add):
    s = add(Shape.ROUND, 5, name="Old")
    dlg = StampDialog(lib, stamp=s)
    qtbot.addWidget(dlg)
    assert dlg.serial_label.text() == "R50-001"
    assert "never changes" in dlg.serial_hint.text()
    assert dlg.save_btn.isEnabled()
    dlg.name.setText("New")
    dlg.width.setValue(7)
    dlg.save_and_close()
    got = lib.get_stamp(s.id)
    assert (got.name, got.width_mm, got.serial) == ("New", 7, "R50-001")


@req("REQ-022")
def test_drop_photos_on_stamps_page_opens_add(win, photo, monkeypatch):
    opened = []
    monkeypatch.setattr(win.stamps, "open_add_dialog",
                        lambda photo=None: opened.append(photo) or type("D", (), {"saved": [1]})())
    drop_file(win.stamps, photo)
    assert opened == [str(photo)]


# ---------------------------------------------------------------- REQ-023
@req("REQ-023")
def test_delete_then_undo(win, add):
    a, b = add(), add()
    win.stamps.refresh()
    win.stamps.select_stamp(a.id)
    win.stamps.delete_selected()
    assert win.library.count_stamps() == 1
    assert win.undo_btn.isVisible()
    assert "R50-001" in win.status_label.text()
    win.act_undo.trigger()
    assert win.library.count_stamps() == 2
    assert not win.undo_btn.isVisible()
    win.undo_delete()  # nothing left to undo: harmless
    assert win.library.count_stamps() == 2


@req("REQ-023")
def test_undo_expires(win, add):
    a = add()
    win.stamps.refresh()
    win.stamps.select_stamp(a.id)
    win.stamps.delete_selected()
    win._expire_undo()
    assert not win.undo_btn.isVisible()


@req("REQ-023")
def test_trash_dialog_restore_and_purge(qtbot, lib, add, monkeypatch):
    a, b = add(), add()
    lib.trash_stamp(a.id)
    lib.trash_stamp(b.id)
    dlg = TrashDialog(lib)
    qtbot.addWidget(dlg)
    assert dlg.list.count() == 2
    dlg.list.item(0).setSelected(True)
    dlg.restore_selected()
    assert lib.count_stamps() == 1 and dlg.list.count() == 1
    monkeypatch.setattr(dlg, "_confirm", lambda *a: True)
    dlg.list.item(0).setSelected(True)
    dlg.purge_selected()
    assert lib.get_stamp(b.id) is None and dlg.changed
    assert not dlg.restore_btn.isEnabled()


# ---------------------------------------------------------------- REQ-024
@req("REQ-024")
def test_studio_generate_select_save(win, demo_lib, monkeypatch):
    studio = win.studio
    win.stamps.refresh()
    assert not studio.save_btn.isEnabled()
    studio.wire_width.setValue(5.0)
    studio.generate()
    assert studio.list.count() > 0
    assert studio.current is not None  # first suggestion opened automatically
    studio.list.setCurrentRow(2)
    assert studio.title.text() == studio.suggestions[2].title
    assert not studio.preview.pixmap().isNull()
    assert studio.steps.toPlainText().startswith("Repeat unit:")
    assert "\n  1. " in studio.steps.toPlainText()
    assert studio.save_btn.isEnabled()
    monkeypatch.setattr(studio, "_ask_text", lambda *a: ("Gold band", True))
    studio.save_clicked()
    assert [p.name for p in demo_lib.list_patterns()] == ["Gold band"]
    assert "Saved" in studio.message.text()
    # Saved Patterns tab sees it.
    assert win.patterns.list.count() == 1


@req("REQ-024")
def test_studio_no_fit_message(win, demo_lib):
    win.studio.wire_width.setValue(1.0)
    win.studio.generate()
    assert win.studio.list.count() == 0
    assert "1.0 mm" in win.studio.message.text()
    assert not win.studio.save_btn.isEnabled()


@req("REQ-024")
def test_studio_length_change_updates_steps(win, demo_lib):
    s = win.studio
    s.generate()
    n1 = s.layout_.strike_count
    s.wire_length.setValue(60)
    assert s.layout_.strike_count < n1


@req("REQ-024")
def test_studio_shuffle_and_export(win, demo_lib, tmp_path, monkeypatch):
    s = win.studio
    s.generate()
    s.shuffle()
    assert s.seed == 1 and s.list.count() > 0
    out = tmp_path / "x.pdf"
    monkeypatch.setattr(s, "_ask_save_path", lambda d: str(out))
    s.export_clicked()
    assert out.is_file()


@req("REQ-018")
def test_patterns_page_rename_delete_export(qtbot, demo_lib, tmp_path, monkeypatch):
    st = demo_lib.list_stamps()
    from repousse_studio.models import PatternItem
    demo_lib.save_pattern("P1", 5, 0.5, [PatternItem(st[0].id)], motif="Single", wire_length_mm=40)
    page = PatternsPage(demo_lib)
    qtbot.addWidget(page)
    assert page.list.count() == 1 and page.current().name == "P1"
    monkeypatch.setattr(page, "_ask_text", lambda *a: ("P2", True))
    page.rename_clicked()
    assert page.current().name == "P2"
    out = tmp_path / "p.png"
    monkeypatch.setattr(page, "_ask_save_path", lambda d: str(out))
    page.export_clicked()
    assert out.is_file()
    monkeypatch.setattr(page, "_confirm", lambda *a: True)
    page.delete_clicked()
    assert page.list.count() == 0 and page.empty.isVisibleTo(page)


@req("REQ-019")
def test_patterns_page_flags_attention(qtbot, demo_lib):
    st = demo_lib.list_stamps()
    from repousse_studio.models import PatternItem
    demo_lib.save_pattern("P", 5, 0.5, [PatternItem(st[0].id)])
    demo_lib.trash_stamp(st[0].id)
    page = PatternsPage(demo_lib)
    qtbot.addWidget(page)
    assert page.list.item(0).text().startswith("⚠")
    assert "Trash" in page.info.text()


# ---------------------------------------------------------------- REQ-025
@req("REQ-025")
def test_client_mode_browse_and_exit(qtbot, demo_lib):
    from repousse_studio.models import PatternItem
    st = demo_lib.list_stamps()
    demo_lib.save_pattern("A", 5, 0.5, [PatternItem(st[0].id)])
    demo_lib.save_pattern("B", 5, 0.5, [PatternItem(st[1].id)])
    cm = ClientModeWindow(demo_lib)
    qtbot.addWidget(cm)
    cm.show()
    assert len(cm.slides) == 2 and cm.counter.text() == "1 / 2"
    first = cm.title.text()
    qtbot.keyClick(cm, Qt.Key_Right)
    assert cm.counter.text() == "2 / 2" and cm.title.text() != first
    qtbot.keyClick(cm, Qt.Key_Right)
    assert cm.counter.text() == "1 / 2"  # wraps
    qtbot.keyClick(cm, Qt.Key_Left)
    assert cm.counter.text() == "2 / 2"
    with qtbot.waitSignal(cm.closed):
        qtbot.keyClick(cm, Qt.Key_Escape)
    assert not cm.isVisible()


@req("REQ-025")
def test_client_mode_has_no_edit_controls(qtbot, demo_lib):
    from PySide6.QtWidgets import QAbstractButton, QLineEdit, QAbstractSpinBox
    cm = ClientModeWindow(demo_lib)
    qtbot.addWidget(cm)
    for kind in (QAbstractButton, QLineEdit, QAbstractSpinBox):
        assert cm.findChildren(kind) == []


@req("REQ-025")
def test_client_mode_falls_back_to_stamps_and_empty(qtbot, lib, demo_lib):
    cm = ClientModeWindow(demo_lib)
    qtbot.addWidget(cm)
    assert len(cm.slides) == 12  # no patterns yet → stamp faces
    for s in demo_lib.list_stamps():
        demo_lib.trash_stamp(s.id)
    cm.load()
    assert cm.title.text() == "Designs coming soon"
    cm.next()  # harmless with nothing to show


@req("REQ-025")
def test_f11_opens_client_mode(win, demo_lib, monkeypatch):
    monkeypatch.setattr(ClientModeWindow, "showFullScreen", ClientModeWindow.show)
    win.act_client.trigger()
    assert win.client is not None and win.client.isVisible()
    win.client.close()


# ---------------------------------------------------------------- review fixes
@req("REQ-028")
def test_sort_no_match_and_trash_count(win, add):
    a = add(Shape.ROUND, 5, name="Zed")
    b = add(Shape.SQUARE, 3, name="Alpha")
    page = win.stamps
    page.refresh()
    order = lambda: [page.grid.item(i).data(Qt.UserRole) for i in range(page.grid.count())]
    page.sort.setCurrentIndex(page.sort.findData("size"))
    assert order() == [b.id, a.id]
    page.sort.setCurrentIndex(page.sort.findData("name"))
    assert order() == [b.id, a.id]
    page.sort.setCurrentIndex(page.sort.findData("newest"))
    assert order() == [b.id, a.id]
    page.sort.setCurrentIndex(page.sort.findData("serial"))
    assert order() == [a.id, b.id]  # R50-001 < S30-002
    page.search.setText("zzzz")
    assert page.no_match.isVisible()
    page.search.clear()
    assert not page.no_match.isVisible()
    page.select_stamp(a.id)
    page.delete_selected()
    assert page.trash_btn.text() == "Trash (1)"


@req("REQ-029")
def test_studio_auto_generates_on_open(win, demo_lib):
    win.stamps.refresh()
    win._library_changed()
    win.tabs.setCurrentWidget(win.studio)
    assert win.studio.list.count() > 0


@req("REQ-029")
def test_studio_width_change_hides_stale_ideas(win, demo_lib, qtbot):
    s = win.studio
    s.generate()
    assert s.gen_width == 5.0
    s.wire_width.setValue(3.0)
    assert s.list.count() == 0 and not s.save_btn.isEnabled()
    qtbot.waitUntil(lambda: s.list.count() > 0, timeout=3000)
    assert s.gen_width == 3.0
    for sug in s.suggestions:
        assert all(st.across(r) <= 3.0 for st, r in sug.sequence)


@req("REQ-029")
def test_studio_empty_library_message(win):
    win.studio.generate()
    assert "library is empty" in win.studio.message.text()


@req("REQ-031")
def test_save_next_focus_and_shortcut(qtbot, lib, photo):
    dlg = StampDialog(lib)
    qtbot.addWidget(dlg)
    assert dlg.next_btn.isDefault()
    assert "photo" in dlg.error.text()
    dlg.set_photo(str(photo))
    assert dlg.error.text() == ""
    dlg._next_if_valid()
    assert lib.count_stamps() == 1
    dlg._next_if_valid()  # no photo now → nothing saved
    assert lib.count_stamps() == 1


@req("REQ-031")
def test_purge_confirm_lists_patterns(qtbot, demo_lib, monkeypatch):
    from repousse_studio.models import PatternItem
    st = demo_lib.list_stamps()[0]
    demo_lib.save_pattern("Bangle", 5, 0.5, [PatternItem(st.id)])
    demo_lib.trash_stamp(st.id)
    dlg = TrashDialog(demo_lib)
    qtbot.addWidget(dlg)
    seen = []
    monkeypatch.setattr(dlg, "_confirm", lambda t, text: seen.append(text) or False)
    dlg.list.item(0).setSelected(True)
    dlg.purge_selected()
    assert "Bangle" in seen[0]
    assert demo_lib.get_stamp(st.id) is not None  # declined → kept


@req("REQ-025")
def test_client_mode_hides_attention_and_jargon(qtbot, demo_lib):
    from repousse_studio.models import PatternItem
    a, b = demo_lib.list_stamps()[:2]
    demo_lib.save_pattern("Good", 5, 0.5, [PatternItem(a.id)], motif="Single")
    demo_lib.save_pattern("Broken", 5, 0.5, [PatternItem(b.id)], motif="Single")
    demo_lib.trash_stamp(b.id)
    cm = ClientModeWindow(demo_lib)
    qtbot.addWidget(cm)
    assert [t for t, _, _ in cm.slides] == ["Good"]
    assert a.serial not in cm.subtitle.text() and "Single" not in cm.subtitle.text()


@req("REQ-018")
def test_rename_blank_shows_warning(qtbot, demo_lib, monkeypatch):
    from repousse_studio.models import PatternItem
    demo_lib.save_pattern("P", 5, 0.5, [PatternItem(demo_lib.list_stamps()[0].id)])
    page = PatternsPage(demo_lib)
    qtbot.addWidget(page)
    warned = []
    monkeypatch.setattr(page, "_ask_text", lambda *a: ("  ", True))
    monkeypatch.setattr(page, "_warn", lambda t, text: warned.append(text))
    page.rename_clicked()
    assert warned and page.current().name == "P"
