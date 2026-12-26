"""One stroke cluster that closes nowhere is reported, and the outlines that DID join are still given (on every layer)."""
from lib import plan_openings as O


def _lines(layer, pts):
    return [{"layer": layer, "rect": (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])),
             "items": [("l", a, b)]} for a, b in zip(pts, pts[1:])]


class _Page:
    def __init__(self, drawings):
        self.drawings = drawings


def _square(x, y, layer):
    return _lines(layer, [(x, y), (x + 12, y), (x + 12, y + 12), (x, y + 12), (x, y)])


def test_an_unjoinable_cluster_does_not_drop_the_outlines_that_joined():
    bent = _lines("A-TAG", [(100, 0), (108, 0), (108, 8), (104, 12)])      # a tag-sized stroke run that closes nowhere
    page = _Page(_square(0, 0, "A-TAG") + bent + _square(200, 0, "B-TAG"))
    found, unjoinable = O._stroked_outlines(page, ("A-TAG", "B-TAG"), 14.0)
    assert unjoinable is True
    assert sorted(round(d["rect"][0]) for d in found) == [0, 200]
