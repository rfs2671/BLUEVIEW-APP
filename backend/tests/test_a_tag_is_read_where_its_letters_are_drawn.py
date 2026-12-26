"""A drawing that sets its letters as outlines carries the text beside them in a stand-in font, whose box runs past the last letter. A tag's ring goes round
the letters, not round that box: such a tag is read, and nobody is asked whether it is one. Synthetic drawings only."""
import random
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from lib import plan_tag_symbols as pts  # noqa: E402

K = 0.5523


def _d(items, filled=False, colour=(0, 0, 0)):
    ps = [p for it in items for p in it[1:]]
    xs, ys = [p[0] for p in ps], [p[1] for p in ps]
    return {"items": items, "rect": (min(xs), min(ys), max(xs), max(ys)), "layer": "TEXT", "filled": filled, "colour": colour, "width": 0.5}


def pill(cx, cy, w, h, turn=False):
    """two flat sides and two end caps, four paths"""
    r, a, b = h / 2, cx - w / 2 + h / 2, cx + w / 2 - h / 2
    f = (lambda p: (cx + (p[1] - cy), cy + (p[0] - cx))) if turn else (lambda p: p)
    cap = lambda x, s: [("c", *map(f, ((x, cy - r), (x + s * K * r, cy - r), (x + s * r, cy - K * r), (x + s * r, cy)))),  # noqa: E731
                        ("c", *map(f, ((x + s * r, cy), (x + s * r, cy + K * r), (x + s * K * r, cy + r), (x, cy + r))))]
    return [_d([("l", f((a, cy - r)), f((b, cy - r)))]), _d([("l", f((a, cy + r)), f((b, cy + r)))]), _d(cap(a, -1)), _d(cap(b, 1))]


def tag(text, cx, cy, over=1.35, turn=False, letters=True, ringed=True, drop=0):
    """(word box, drawings): letters 5 wide, a ring round them, and a text box `over` times as long as the letters"""
    n, wide = len(text), 5.0
    x0, y0 = cx - n * wide / 2, cy - 4.5
    f = (lambda x, y: (cx + (y - cy), cy + (x - cx))) if turn else (lambda x, y: (x, y))
    dr = []
    for i in range(n - drop) if letters else ():
        a, b = f(x0 + i * wide + 0.4, y0 + 0.5), f(x0 + (i + 1) * wide - 0.4, y0 + 8.5)
        dr.append(_d([("l", a, (b[0], a[1])), ("l", (b[0], a[1]), b), ("l", b, (a[0], b[1])), ("l", (a[0], b[1]), a)], True))
    a, b = f(x0, y0), f(x0 + n * wide * over, y0 + 9)
    if ringed:
        dr += pill(cx, cy, n * wide + 9, 12.5, turn)
    return (text, *a, *b, "ttb" if turn else "ltr"), dr


def read(*tags):
    ws, dr = [t[0] for t in tags], [d for t in tags for d in t[1]]
    return sorted(s["text"] for s in pts.tag_symbols(SimpleNamespace(drawings=dr, width=2000.0, height=2000.0), boxes=ws)["symbols"])


@pytest.mark.parametrize("seed", range(25))
def test_every_ringed_mark_is_read_once_however_long_its_text_box_is(seed):
    r = random.Random(seed)
    tags, want = [], []
    for i in range(8):
        text = r.choice(["W", "D", "SW"]) + r.choice(["-", ""]) + str(r.randint(1, 29))
        tags.append(tag(text, 120 + 200 * (i % 4), 200 + 300 * (i // 4), over=r.uniform(1.0, 1.5), turn=r.random() < 0.3))
        want.append(text)
    assert read(*tags) == sorted(want)


def test_without_its_letters_or_its_ring_nothing_is_read_into_it():
    assert read(tag("W-15", 300, 300, over=1.5)) == ["W-15"]
    assert read(tag("W-15", 300, 300, over=1.5, letters=False)) == []        # nothing shows where the word really is
    assert read(tag("W-15", 300, 300, over=1.5, drop=1)) == []               # a shape is missing: these may be another word's
    assert read(tag("W-15", 300, 300, over=1.5, ringed=False)) == []
