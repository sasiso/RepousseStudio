import os
from pathlib import Path

import pytest

from repousse_studio import library as library_mod
from repousse_studio.library import Library, ValidationError
from repousse_studio.models import Shape

req = pytest.mark.req


@req("REQ-001")
def test_first_run_creates_database_and_folders(tmp_path):
    lib = Library(tmp_path / "fresh")
    try:
        assert lib.db_path.is_file()
        assert lib.images_dir.is_dir() and lib.thumbs_dir.is_dir()
        assert lib.schema_version() == library_mod.SCHEMA_VERSION
    finally:
        lib.close()


@req("REQ-001")
def test_data_dir_override_by_env(tmp_path, monkeypatch):
    monkeypatch.setenv("REPOUSSE_DATA_DIR", str(tmp_path / "custom"))
    assert library_mod.default_data_dir() == tmp_path / "custom"
    lib = Library()
    try:
        assert lib.data_dir == tmp_path / "custom"
    finally:
        lib.close()


@req("REQ-001")
def test_default_data_dir_without_env(monkeypatch):
    monkeypatch.delenv("REPOUSSE_DATA_DIR", raising=False)
    assert library_mod.default_data_dir().name == "RepousseStudio"


@req("REQ-001")
def test_reopen_keeps_data(tmp_path, photo):
    lib = Library(tmp_path / "d")
    lib.add_stamp(photo, Shape.ROUND, 5, 5)
    lib.close()
    lib2 = Library(tmp_path / "d")
    try:
        assert lib2.count_stamps() == 1
    finally:
        lib2.close()


@req("REQ-002")
def test_add_stamp_saves_all_fields(lib, photo):
    s = lib.add_stamp(photo, Shape.SQUARE, 4, 3, name=" Grid ", tags="Dots, texture,dots",
                      notes=" note ")
    got = lib.get_stamp(s.id)
    assert got.serial == "S40-001"
    assert (got.shape, got.width_mm, got.height_mm) == (Shape.SQUARE, 4, 3)
    assert got.name == "Grid" and got.notes == "note"
    assert got.tags == ["dots", "texture"]
    assert not got.in_trash


@req("REQ-002")
def test_add_stamp_accepts_shape_as_text(lib, photo):
    assert lib.add_stamp(photo, "oval", 6, 4).shape == Shape.OVAL


@req("REQ-004")
def test_serials_unique_across_many_stamps(add):
    serials = [add(w=5).serial for _ in range(30)]
    assert len(set(serials)) == 30


@req("REQ-004")
def test_serial_not_reused_after_purge(lib, add):
    a = add()
    lib.purge_stamp(a.id)
    b = add()
    assert b.serial != a.serial
    assert b.serial == "R50-002"


@req("REQ-004")
def test_serial_unique_constraint_in_db(lib, add):
    a = add()
    with pytest.raises(Exception):
        lib.db.execute(
            "INSERT INTO stamps(serial, shape, width_mm, height_mm, image_path, thumb_path,"
            " created_at) VALUES(?, 'round', 1, 1, 'x', 'y', 'now')", (a.serial,))


@req("REQ-005")
def test_editing_size_and_shape_keeps_serial(lib, add):
    s = add(w=5)
    edited = lib.update_stamp(s.id, shape=Shape.SQUARE, width_mm=8, height_mm=8)
    assert edited.serial == s.serial
    assert edited.shape == Shape.SQUARE and edited.width_mm == 8


@req("REQ-005")
def test_preview_serial_reserves_nothing(lib, add):
    assert lib.preview_serial(Shape.ROUND, 5, 5) == "R50-001"
    assert lib.preview_serial(Shape.ROUND, 5, 5) == "R50-001"
    assert add().serial == "R50-001"
    assert lib.preview_serial(Shape.TRIANGLE, 3, 3) == "T30-002"


@req("REQ-006")
@pytest.mark.parametrize("w", [0, 0.4, 50.1, -1, "abc", None])
def test_bad_size_rejected_with_message(lib, photo, w):
    with pytest.raises(ValidationError) as e:
        lib.add_stamp(photo, Shape.ROUND, w, 5)
    assert "Width" in str(e.value)
    assert lib.count_stamps() == 0


@req("REQ-006")
@pytest.mark.parametrize("w", [0.5, 50])
def test_size_limits_inclusive(lib, photo, w):
    assert lib.add_stamp(photo, Shape.ROUND, w, w).width_mm == w


@req("REQ-006")
def test_missing_photo_rejected(lib, tmp_path):
    with pytest.raises(ValidationError, match="not found"):
        lib.add_stamp(tmp_path / "nope.png", Shape.ROUND, 5, 5)


@req("REQ-006")
def test_non_image_rejected(lib, tmp_path):
    bad = tmp_path / "fake.png"
    bad.write_text("not an image")
    with pytest.raises(ValidationError, match="Not a readable image"):
        lib.add_stamp(bad, Shape.ROUND, 5, 5)
    assert list(lib.images_dir.iterdir()) == []


@req("REQ-006")
def test_unknown_shape_rejected(lib, photo):
    with pytest.raises(ValidationError, match="Unknown shape"):
        lib.add_stamp(photo, "hexagon", 5, 5)


@req("REQ-007")
def test_photo_copied_and_original_untouched(lib, photo):
    before = photo.read_bytes()
    s = lib.add_stamp(photo, Shape.ROUND, 5, 5)
    assert lib.image_file(s).read_bytes() == before
    assert lib.image_file(s).parent == lib.images_dir
    assert photo.read_bytes() == before


@req("REQ-007")
def test_thumbnail_created_and_small(lib, tmp_path):
    from PIL import Image
    big = tmp_path / "big.jpg"
    Image.new("RGB", (2000, 1500), (90, 90, 90)).save(big)
    s = lib.add_stamp(big, Shape.ROUND, 5, 5)
    with Image.open(lib.thumb_file(s)) as t:
        assert max(t.size) <= library_mod.THUMB_PX


@req("REQ-008")
def test_edit_details_and_photo(lib, add, tmp_path):
    from PIL import Image
    s = add()
    old_image = lib.image_file(s)
    new_photo = tmp_path / "new.png"
    Image.new("RGB", (50, 50), (1, 2, 3)).save(new_photo)
    e = lib.update_stamp(s.id, name="Sun", tags=["radial"], notes="x", photo=new_photo)
    assert (e.name, e.tags, e.notes) == ("Sun", ["radial"], "x")
    assert lib.image_file(e).read_bytes() == new_photo.read_bytes()
    assert not old_image.exists()


@req("REQ-008")
def test_edit_validates(lib, add):
    s = add()
    with pytest.raises(ValidationError):
        lib.update_stamp(s.id, height_mm=99)
    with pytest.raises(ValidationError):
        lib.update_stamp(9999, name="x")


@req("REQ-009")
def test_trash_restore_purge(lib, add):
    s = add()
    lib.trash_stamp(s.id)
    assert lib.list_stamps() == []
    assert [x.id for x in lib.list_stamps(trash=True)] == [s.id]
    lib.restore_stamp(s.id)
    assert [x.id for x in lib.list_stamps()] == [s.id]
    image, thumb = lib.image_file(s), lib.thumb_file(s)
    lib.trash_stamp(s.id)
    lib.purge_stamp(s.id)
    assert lib.get_stamp(s.id) is None
    assert not image.exists() and not thumb.exists()
    lib.purge_stamp(s.id)  # second purge is harmless


@req("REQ-010")
def test_search_by_serial_name_tag(lib, add):
    a = add(Shape.ROUND, 5, name="Flower", tags="floral")
    b = add(Shape.SQUARE, 3, name="Grid", tags="texture")
    assert [s.id for s in lib.list_stamps("flow")] == [a.id]
    assert [s.id for s in lib.list_stamps("TEXT")] == [b.id]
    assert [s.id for s in lib.list_stamps("s30")] == [b.id]
    assert [s.id for s in lib.list_stamps("")] == [a.id, b.id]


@req("REQ-010")
def test_filter_by_shape_and_max_size(lib, add):
    a = add(Shape.ROUND, 5)
    b = add(Shape.SQUARE, 3)
    c = add(Shape.ROUND, 2, 3)
    assert [s.id for s in lib.list_stamps(shape=Shape.ROUND)] == [a.id, c.id]
    assert [s.id for s in lib.list_stamps(max_size_mm=3)] == [b.id, c.id]
    assert [s.id for s in lib.list_stamps(shape="round", max_size_mm=3)] == [c.id]


@req("REQ-011")
def test_find_by_serial_forgiving(lib, add):
    s = add()
    assert lib.find_by_serial("r50-001").id == s.id
    assert lib.find_by_serial("  R50 - 001 ").id == s.id
    assert lib.find_by_serial("R50-999") is None
    assert lib.find_by_serial("") is None


@req("REQ-027")
def test_backup_and_restore_roundtrip(tmp_path, photo):
    lib = Library(tmp_path / "a")
    s = lib.add_stamp(photo, Shape.ROUND, 5, 5, name="Keep me")
    zip_path = lib.backup(tmp_path / "backups" / "b.zip")
    lib.add_stamp(photo, Shape.ROUND, 4, 4, name="After backup")
    lib.restore(zip_path)
    try:
        names = [x.name for x in lib.list_stamps()]
        assert names == ["Keep me"]
        assert lib.image_file(lib.get_stamp(s.id)).is_file()
        # Serial counter restored too: next serial continues from the backup.
        assert lib.preview_serial(Shape.ROUND, 5, 5) == "R50-002"
    finally:
        lib.close()


@req("REQ-027")
def test_restore_into_new_folder(tmp_path, photo):
    a = Library(tmp_path / "a")
    a.add_stamp(photo, Shape.ROUND, 5, 5)
    z = a.backup(tmp_path / "b.zip")
    a.close()
    b = Library(tmp_path / "b")
    b.restore(z)
    try:
        assert b.count_stamps() == 1
    finally:
        b.close()


@req("REQ-027")
def test_restore_rejects_other_zip(lib, tmp_path):
    import zipfile
    z = tmp_path / "other.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("hello.txt", "hi")
    with pytest.raises(ValidationError, match="not a RepousseStudio backup"):
        lib.restore(z)


@req("REQ-027")
def test_restore_rejects_unsafe_paths(lib, tmp_path):
    import zipfile
    z = tmp_path / "evil.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr(library_mod.DB_NAME, "")
        zf.writestr("../escape.txt", "x")
    with pytest.raises(ValidationError, match="unsafe"):
        lib.restore(z)
    assert lib.count_stamps() == 0  # library still usable
