import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from repousse_studio.demo import load_demo_stamps  # noqa: E402
from repousse_studio.library import Library  # noqa: E402
from repousse_studio.models import Shape  # noqa: E402


def pytest_configure(config):
    config.addinivalue_line("markers", "req(id): requirement(s) this test covers")


@pytest.fixture
def lib(tmp_path):
    library = Library(tmp_path / "data")
    yield library
    library.close()


@pytest.fixture
def demo_lib(lib):
    load_demo_stamps(lib)
    return lib


@pytest.fixture
def photo(tmp_path):
    """A small stamp-face photo on disk."""
    p = tmp_path / "face.png"
    im = Image.new("RGB", (120, 120), (60, 60, 60))
    ImageDraw.Draw(im).ellipse([20, 20, 100, 100], outline=(200, 200, 200), width=6)
    im.save(p)
    return p


@pytest.fixture
def add(lib, photo):
    """Helper: add a stamp with sensible defaults."""
    def _add(shape=Shape.ROUND, w=5.0, h=None, **kw):
        return lib.add_stamp(photo, shape, w, w if h is None else h, **kw)
    return _add
