import io

from PIL import Image

from conftest import png_bytes
from mymcps.core import previews
from mymcps.core.outputs import OutputManager


def test_thumbnail_is_resized_jpeg():
    img = previews.thumbnail(png_bytes((1000, 500)), max_side=256)
    assert img._format == "jpeg"
    with Image.open(io.BytesIO(img.data)) as t:
        assert t.size == (256, 128)


def test_image_result(settings):
    m = OutputManager(settings, "image")
    paths = [m.save(png_bytes((64, 64)), "png")]
    out = previews.image_result(paths)
    assert str(paths[0]) in out[0] and len(out) == 2
