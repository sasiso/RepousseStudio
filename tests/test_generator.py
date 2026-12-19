import pytest

from repousse_studio.demo import DEMO_STAMPS
from repousse_studio.generator import (
    MOTIFS,
    build_layout,
    fitting_candidates,
    suggest_patterns,
)
from repousse_studio.models import Shape

req = pytest.mark.req


@req("REQ-013")
def test_only_fitting_stamps_used(demo_lib):
    width = 4.0
    res = suggest_patterns(demo_lib.list_stamps(), width)
    assert res.suggestions
    for sug in res.suggestions:
        for stamp, rot in sug.sequence:
            assert stamp.across(rot) <= width + 1e-9
            assert stamp.across(rot) >= 0.5 * width - 1e-9


@req("REQ-013")
def test_rotation_used_when_it_fits(lib, add):
    # 5 wide x 3 tall: at 0° 3 mm across, at 90° 5 mm across.
    s = add(Shape.OTHER, 5, 3)
    c4 = fitting_candidates([s], 4.0)
    assert [(c.rotation, c.fill) for c in c4] == [(0, 0.75)]
    c5 = fitting_candidates([s], 5.0)
    assert [(c.rotation, c.fill) for c in c5] == [(90, 1.0)]


@req("REQ-013")
def test_min_fill_excludes_small_stamps(lib, add):
    small = add(Shape.ROUND, 1.0)
    assert fitting_candidates([small], 5.0, min_fill=0.5) == []
    assert len(fitting_candidates([small], 5.0, min_fill=0.2)) == 1


@req("REQ-013")
def test_trashed_stamps_never_suggested(lib, add):
    s = add(Shape.ROUND, 5)
    lib.trash_stamp(s.id)
    assert fitting_candidates([lib.get_stamp(s.id)], 5.0) == []


@req("REQ-014")
def test_all_motif_types_present(demo_lib):
    res = suggest_patterns(demo_lib.list_stamps(), 5.0, max_results=30)
    assert {s.motif for s in res.suggestions} == set(MOTIFS)


@req("REQ-014")
def test_motif_shapes(demo_lib):
    res = suggest_patterns(demo_lib.list_stamps(), 5.0, max_results=60)
    for s in res.suggestions:
        ids = [st.id for st, _ in s.sequence]
        if s.motif == "Single":
            assert len(ids) == 1
        elif s.motif == "Alternate":
            assert len(ids) == 2 and ids[0] != ids[1]
        elif s.motif == "Triple":
            assert len(set(ids)) == 3
        elif s.motif == "Double-Single":
            assert ids[0] == ids[1] != ids[2]
        elif s.motif == "Mirror":
            assert len(ids) == 4 and ids[1] == ids[3] and len(set(ids)) == 3
        elif s.motif == "Flip":
            assert ids[0] == ids[1]
            assert (s.sequence[1][1] - s.sequence[0][1]) % 360 == 180


@req("REQ-014")
def test_no_duplicates_and_deterministic(demo_lib):
    stamps = demo_lib.list_stamps()
    a = suggest_patterns(stamps, 5.0, max_results=50)
    b = suggest_patterns(stamps, 5.0, max_results=50)
    key = lambda r: [(s.motif, tuple((st.id, rot) for st, rot in s.sequence)) for s in r.suggestions]
    assert key(a) == key(b)
    assert len(set(key(a))) == len(key(a))


@req("REQ-014")
def test_alternate_ab_and_ba_not_both(demo_lib):
    res = suggest_patterns(demo_lib.list_stamps(), 5.0, max_results=500)
    pairs = [frozenset(s.serials) for s in res.suggestions if s.motif == "Alternate"]
    assert len(pairs) == len(set(pairs))


@req("REQ-014")
def test_shuffle_seed_changes_mix(demo_lib):
    stamps = demo_lib.list_stamps()
    a = [s.title for s in suggest_patterns(stamps, 5.0, seed=0).suggestions]
    b = [s.title for s in suggest_patterns(stamps, 5.0, seed=7).suggestions]
    assert len(a) == len(b)


@req("REQ-014")
def test_max_results_respected(demo_lib):
    assert len(suggest_patterns(demo_lib.list_stamps(), 5.0, max_results=5).suggestions) == 5


@req("REQ-015")
def test_no_fit_gives_reason(demo_lib):
    res = suggest_patterns(demo_lib.list_stamps(), 1.0)
    assert res.suggestions == []
    assert "1.0 mm" in res.message


@req("REQ-015")
def test_empty_library_and_bad_width(lib):
    assert suggest_patterns([], 5.0).message
    assert "above 0" in suggest_patterns([], 0).message


@req("REQ-016")
def test_layout_positions_and_end(lib, add):
    a = add(Shape.ROUND, 5)
    b = add(Shape.SQUARE, 3)
    lay = build_layout([(a, 0), (b, 0)], wire_length_mm=20, spacing_mm=1)
    assert [(p.stamp.id, p.start_mm, p.end_mm) for p in lay.placements] == [
        (a.id, 0, 5), (b.id, 6, 9), (a.id, 10, 15), (b.id, 16, 19),
    ]
    assert lay.strike_count == 4
    assert lay.used_length_mm == 19
    assert all(p.end_mm <= 20 for p in lay.placements)


@req("REQ-016")
def test_layout_uses_rotated_length(lib, add):
    s = add(Shape.OTHER, 5, 3)
    lay = build_layout([(s, 90)], wire_length_mm=10, spacing_mm=0)
    assert [p.end_mm for p in lay.placements] == [3, 6, 9]


@req("REQ-016")
def test_layout_exact_fit_and_too_short(lib, add):
    s = add(Shape.ROUND, 5)
    assert build_layout([(s, 0)], 10, 0).strike_count == 2
    assert build_layout([(s, 0)], 4.9, 0).strike_count == 0


@req("REQ-016")
def test_layout_rejects_bad_input(lib, add):
    s = add()
    with pytest.raises(ValueError):
        build_layout([], 10)
    with pytest.raises(ValueError):
        build_layout([(s, 0)], 0)
    with pytest.raises(ValueError):
        build_layout([(s, 0)], 10, -1)


@req("REQ-017")
def test_steps_numbered_with_serial_rotation_position(lib, add):
    s = add(Shape.ROUND, 5)
    lay = build_layout([(s, 0), (s, 180)], 11, 0.5)
    steps = lay.steps()
    assert len(steps) == 2
    assert steps[0].split()[0] == "1."
    assert "R50-001" in steps[0] and "rotate   0°" in steps[0] and "from 0.0 to 5.0 mm" in steps[0]
    assert steps[1].startswith("  2.") and "180°" in steps[1] and "from 5.5 to 10.5 mm" in steps[1]
    assert lay.placements[1].centre_mm == 8.0


def test_demo_set_definition_sane():
    assert len({d[0] for d in DEMO_STAMPS}) == len(DEMO_STAMPS)
