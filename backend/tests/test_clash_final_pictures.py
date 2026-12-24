"""Whatever is drawn on a picture can be found on a phone: a piece smaller than a set share of it gets a ring, and the text says what the ring is."""
import itertools
import math

import numpy as np
import pytest
from PIL import Image

from lib import plan_clash_concrete as X

BOX = [100.0, 200.0, 390.0, 360.0]


def seen(crop, dpi=144):
    """bounding size (px) of everything drawn in the pink of the rings"""
    img = X.draw_crop(Image.new("RGB", (int((crop["box"][2] - crop["box"][0]) * dpi / 72), int((crop["box"][3] - crop["box"][1]) * dpi / 72)), "white"), crop, dpi)
    p = np.asarray(img).astype(int)
    ys, xs = np.nonzero((p[..., 0] > 200) & (p[..., 1] < 60) & (p[..., 2] > 200))
    return (img.size, (0, 0) if not len(xs) else (xs.max() - xs.min(), ys.max() - ys.min()), (xs.mean(), ys.mean()) if len(xs) else None)


SHAPES = {"line": lambda s: [[245, 280], [245 + s, 280]], "slanted": lambda s: [[245, 280], [245 + s * .7, 280 + s * .7]],
          "square": lambda s: [[245, 280], [245 + s, 280], [245 + s, 280 + s], [245, 280 + s], [245, 280]]}


@pytest.mark.parametrize("shape, size, kind, dpi", itertools.product(SHAPES, [1, 3, 7, 60], ["runs", "hits"], [110, 200]))
def test_a_small_piece_gets_a_ring_that_can_be_seen(shape, size, kind, dpi):
    crop = {"box": BOX, "member": [], kind: [SHAPES[shape](size)]}
    (w, h), (rw, rh), mid = seen(crop, dpi)
    if size < 10:
        assert min(rw, rh) >= 0.085 * min(w, h)
        assert math.dist(mid, ((245 + size / 2 - 100) * dpi / 72, (280 + (size / 2 if shape != "line" else 0) - 200) * dpi / 72)) < 0.03 * w
        assert "pink ring" in X.picture_words(crop)
    else:
        assert X.small_pieces(crop) == [] and X.picture_words(crop) is None


def test_a_piece_cut_off_by_the_edge_is_measured_by_what_is_seen():
    crop = {"box": BOX, "member": [], "runs": [[[-500, 280], [104, 280]]]}
    assert len(X.small_pieces(crop)) == 1


def test_pieces_that_stand_together_are_one_and_a_marked_circle_has_its_ring():
    crop = {"box": BOX, "member": [], "runs": [[[245, 280 + i], [248, 280 + i]] for i in range(4)], "marks": [[300, 300, 0.4]]}
    assert len(X.small_pieces(crop)) == 1
    assert X.small_pieces(dict(crop, marks=[[246, 281, 2]])) == []
    assert X.small_pieces(dict(crop, runs=[[[150 + 4 * i, 280], [154 + 4 * i, 280]] for i in range(20)])) == []


def test_the_text_of_the_place_says_what_the_ring_is(monkeypatch):
    real = X.build_crop
    monkeypatch.setattr(X, "build_crop", lambda it: dict(real(it), marks=[], runs=[[[118, 102], [121, 102]]]))
    from tests import test_clash_concrete_rules as R
    from lib import plan_clash as C
    from datetime import datetime, timezone
    row = {"record_type": "pipe_segments", "track": "t", "plumbing_page_id": "p3", "plumbing_sheet": "P-103", "a_sheet": dict(R.A3), "registration": dict(R.REG),
           "pipe_systems": ["sanitary"], "segments": [], "curves": [], "runs": []}
    res = R.run([R.struct("shear_wall", R.box(100, 100, 40, 4))], [R.stack(120, 102, 0.3), row])
    pay = C.route_payload(C.pass_rows(res, project_id="p", company_id=None, now=datetime.now(timezone.utc)))
    it = next(i for i in pay["items"] if i.get("crop"))
    assert any(d["label"] == "Picture" and "pink ring" in d["value"] for d in it["detail"])
