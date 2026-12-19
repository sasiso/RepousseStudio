import pytest

from repousse_studio import serials
from repousse_studio.models import Shape

req = pytest.mark.req


@req("REQ-003")
@pytest.mark.parametrize(
    "shape,w,h,seq,expected",
    [
        (Shape.ROUND, 5.0, 5.0, 1, "R50-001"),
        (Shape.SQUARE, 3.0, 3.0, 12, "S30-012"),
        (Shape.TRIANGLE, 4.0, 4.0, 7, "T40-007"),
        (Shape.OVAL, 6.0, 4.0, 9, "O60-009"),
        (Shape.DIAMOND, 4.0, 4.0, 10, "D40-010"),
        (Shape.OTHER, 3.0, 5.0, 3, "X50-003"),  # size = largest dimension
        (Shape.ROUND, 0.8, 0.8, 4, "R08-004"),  # at least two digits
        (Shape.ROUND, 12.5, 12.5, 1234, "R125-1234"),
        (Shape.ROUND, 2.46, 2.46, 1, "R25-001"),  # rounded to 0.1 mm
    ],
)
def test_format(shape, w, h, seq, expected):
    assert serials.format_serial(shape, w, h, seq) == expected
    assert serials.is_valid(expected)


@req("REQ-003")
def test_parse_roundtrip():
    assert serials.parse("r50-001") == ("R", 50, 1)
    assert serials.parse("X125-1234") == ("X", 125, 1234)


@req("REQ-003")
@pytest.mark.parametrize("bad", ["", "R5-001", "Q50-001", "R50-01", "R50001", "R50-0A1"])
def test_invalid(bad):
    assert not serials.is_valid(bad)
    with pytest.raises(ValueError):
        serials.parse(bad)


@req("REQ-003")
def test_sequence_must_be_positive():
    with pytest.raises(ValueError):
        serials.format_serial(Shape.ROUND, 5, 5, 0)


@req("REQ-011")
def test_normalise_bench_typing():
    assert serials.normalise(" r50 - 001\n") == "R50-001"
    assert serials.normalise(None) == ""


@req("REQ-004")
def test_sequence_is_global_not_per_shape(add):
    a = add(Shape.ROUND, 5)
    b = add(Shape.SQUARE, 3)
    assert (serials.parse(a.serial)[2], serials.parse(b.serial)[2]) == (1, 2)
