"""The whole-floor picture draws a green ring round every COUNTED tag and the person is asked "is every tag inside a
green circle?". A ring must never enclose a tag that was NOT counted (Codex review of #1136): the fixed 40 pt ring did
when two tags stood close. Synthetic page only (the repo is public)."""
import io
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_spot_questions as Q  # noqa: E402

W, H = 2592.0, 1728.0


class _Page:
    width, height = W, H

    def render(self, clip, dpi):
        return Image.new("RGB", (int(W * dpi / 72), int(H * dpi / 72)), (255, 255, 255))


def _group(read, spots):
    return {"read_symbols": [{"x": x, "y": y, "box": [x - 12, y - 8, x + 12, y + 8], "shape": "circle"} for x, y in read],
            "spots": [{"id": f"s{i}", "x": x, "y": y, "answer": a} for i, (x, y, a) in enumerate(spots)]}


def _px(png, x, y, width_px=3200):
    im = Image.open(io.BytesIO(png)).convert("RGB")
    k = im.width / W
    return im.getpixel((int(x * k), int(y * k)))


def _is_green(p):
    return p[1] > p[0] + 20 and p[1] > p[2] + 10


def test_a_ring_does_not_cover_an_uncounted_tag_standing_close_by():
    png = Q.render_floor(_Page(), _group([(1000, 800)], [(1030, 800, None)]))
    assert not _is_green(_px(png, 1030, 800)), "the uncounted tag is inside a green ring"
    assert _is_green(_px(png, 1000, 800)), "the counted tag lost its ring"


def test_the_ring_keeps_its_full_size_when_nothing_is_near():
    png = Q.render_floor(_Page(), _group([(1000, 800)], [(1400, 800, None)]))
    assert _is_green(_px(png, 1000 + Q.FLOOR_RING_PT * 0.8, 800))


def test_every_ring_stays_clear_of_every_uncounted_place():
    read = [(1000, 800), (1040, 800)]
    spots = [(1020, 800, None), (1000, 830, "not_sure")]
    png = Q.render_floor(_Page(), _group(read, spots))
    for x, y, _a in spots:
        assert not _is_green(_px(png, x, y))
