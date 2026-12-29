"""A ring that prints several riser numbers (14,16 or 11-17,19) is the pipe those risers run together into: it is said as printed, its numbers are looked for among the
risers with a tag of their own, and nothing is matched to it (lib.plan_pipe_lists). A tag with a hatch or a room name across it is read from its own pen alone.
Every drawing here is made up in code."""
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import test_a_riser_counts_when_plan_and_diagram_agree as K  # noqa: E402
from lib import plan_pipe_names as PN  # noqa: E402
from lib import plan_stroke_text as T  # noqa: E402

PEN, GREY = (0.5, "P-TEXT", (0, 0, 0)), (0.3, "A-WALL", (0.6, 0.6, 0.6))
R = 12.0


def line(pts, pen=PEN):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return {"items": [("l", a, b) for a, b in zip(pts, pts[1:])], "rect": (min(xs), min(ys), max(xs), max(ys)), "width": pen[0], "layer": pen[1], "colour": pen[2], "filled": False}


def figures(text, x, y, h=6.0, squeeze=1.0, pen=PEN):
    """A line of stroke lettering about x, its top at y; a comma hangs under the foot, a full stop stands on it."""
    out, at = [], 0.0
    for ch in text:
        if ch in ",.-":
            if ch == ",":
                out.append((at, [[(0.5, h * 0.92), (0.8, h * 0.98), (0.4, h * 1.18)]]))
            elif ch == ".":
                out.append((at, [[(0.2, h * 0.94), (0.5, h * 0.9), (0.8, h * 0.94), (0.5, h), (0.2, h * 0.94)]]))
            else:
                out.append((at, [[(0.0, h * 0.55), (1.8, h * 0.55)]]))
            at += {",": 1.4, ".": 1.4, "-": 2.6}[ch]
            continue
        polys = [[(float(a) / 21 * h, (21 - float(b)) / 21 * h) for a, b in (q.split(",") for q in st.split())] for st in T._FONT[ch].split("|")]
        x0, _y0, x1, _y1 = T.box(polys)
        out.append((at, [[(px - x0, py) for px, py in pl] for pl in polys]))
        at += x1 - x0 + 1.3
    left = x - at * squeeze / 2
    return [line([(left + (a + px) * squeeze, y + py) for px, py in pl], pen) for a, polys in out for pl in polys]


def ring(x, y, letters, number, squeeze=1.0):
    circle = [(x + R * math.cos(math.pi * k / 10), y + R * math.sin(math.pi * k / 10)) for k in range(21)]
    return [line(circle), line([(x - R, y), (x + R, y)]), *figures(letters, x, y - 8.5), *figures(number, x, y + 2.0, squeeze=squeeze)]


def page(*drawings):
    return SimpleNamespace(drawings=[d for g in drawings for d in g], directed_word_boxes=[], width=800.0, height=600.0)


def row(x, y, tag=None):
    return {"record_type": "stack", "tag_at": [x, y], "tag_id": tag, "stack_at": [x + 60, y], "stack_radius_pt": 3.0}


def read(*rings, rows=None, more=()):
    return PN.read(page(*rings, more), rows or [row(100.0, 100.0)])


@pytest.mark.parametrize("printed, numbers", [("14,16", [14, 16]), ("2,5", [2, 5]), ("2,6", [2, 6]), ("11-17,19", [11, 12, 13, 14, 15, 16, 17, 19]), ("18-20,24", [18, 19, 20, 24])])
def test_a_ring_with_several_numbers_is_read_as_printed(printed, numbers):
    got = read(ring(100.0, 100.0, "S", printed, 0.55 if len(printed) > 5 else 1.0))
    assert got["tags"] == [] and got["lists"] == [{"at": [100.0, 100.0], "letters": "S", "printed": printed, "members": numbers}]


def test_a_single_tag_is_read_as_before_and_is_no_list():
    got = read(ring(100.0, 100.0, "S", "14"))
    assert got["tags"] == [{"at": [100.0, 100.0], "tag": "S-14"}] and "lists" not in got


def test_what_another_pen_draws_across_a_ring_is_not_its_lettering():
    hatch = [line([(88 + 4 * k, 90), (100 + 4 * k, 110)], GREY) for k in range(4)]
    assert read(ring(100.0, 100.0, "W", "8"), more=hatch)["tags"] == [{"at": [100.0, 100.0], "tag": "W-8"}]
    room = figures("ROOM", 108.0, 97.0, 7.0, pen=GREY)
    assert read(ring(100.0, 100.0, "W", "13.A"), more=room)["tags"] == [{"at": [100.0, 100.0], "tag": "W-13.A"}]


def test_a_sign_that_is_not_read_leaves_the_ring_unread():
    blot = [line([(97, 104), (103, 108), (97, 108), (103, 104)])]
    got = read(ring(100.0, 100.0, "S", "14,16"), more=blot)
    assert got["tags"] == [] and "lists" not in got


@pytest.mark.parametrize("printed", ["16,14", "5,5", "17-11,19", "14,", ",14", "14,16.A"])
def test_numbers_that_do_not_go_up_are_no_list(printed):
    from lib import plan_pipe_lists as PL
    assert PL.members(printed) is None


# ── what is said of them ───────────────────────────────────────────────────

S = '4" S UP&DN'


def takeoff(numbers, members, printed):
    rows = [q for n in numbers for q in K.every_floor(f"S-{n}", S, 100.0 + 50 * n)] + [K.pipe(2, None, S, 900.0)]
    dia = [K.diagram("P-501.00", ["sanitary"], [K.drawn(f"S-{n}", "sanitary", "5432") for n in numbers])]
    h = K.held(rows, dia)
    h["pipe_names"] = {"p2": {"services": [], "tags": [], "lists": [{"at": [900.0, 50.0], "letters": "S", "printed": printed, "members": members}]}} if members else {}
    got = K.T.read(h, rows)
    items, left, _look = K.T.items([{"label": "the set", "got": got, "heights": K.T.heights(None, None, None)}], K.W.which_set)
    return got, {i.what: i for i in items}, " | ".join(n.what for n in left)


def test_a_list_of_known_risers_is_no_riser_that_may_be_missing():
    _g, before, left0 = takeoff((4, 6), None, None)
    got, after, left = takeoff((4, 6), [4, 6], "4,6")
    assert "no riser number that could be read" in left0 and "Sanitary riser numbers (at least)" in before
    assert "no riser number that could be read" not in left and after["Sanitary riser numbers"].qty == 2
    assert "S 4,6 on P-102" in left and "run together" in left and got["lists"][0]["alone"] == []


def test_a_number_that_only_a_list_shows_is_named_and_the_count_stays_at_least():
    got, items, left = takeoff((4, 6), [4, 6, 9], "4,6,9")
    it = items["Sanitary riser numbers (at least)"]
    assert it.qty == 2 and "S-9 stands only in a tag of several numbers" in it.minimum_why
    assert "S-9 stands in no tag of its own" in left and not any(r.tag == "S-9" for r in got["risers"])


def test_a_list_changes_no_riser_of_a_single_tag():
    a, b = takeoff((4, 6), None, None)[0], takeoff((4, 6), [4, 6], "4,6")[0]
    assert a["risers"] == b["risers"]


def test_the_sleeve_sheet_prints_the_list_and_matches_nothing_to_it():
    import test_sleeve_drawing_routes as W
    from lib import plan_sleeve_places as P, plan_sleeve_sheet as H, plan_sleeve_store as ST
    base = [dict(r) for r in W.ROWS if r.get("tag_id") == "S-1"]
    assert base
    for r in base:
        r.update(tag_id=None, tag_read=None)
        r.setdefault("tag_at", [10.0, 10.0])
    inp = ST.unpack(W.held()["data"])
    names = {str(r["plumbing_page_id"]): {"services": [], "tags": [], "lists": [{"at": list(r["tag_at"]), "letters": "S", "printed": "14,16", "members": [14, 16]}]} for r in base}
    make = lambda pn: ST.floors(dict(inp, plumbing=base, pipe_names=pn), {}, None, None, project_id="x", track="filed", made_at="x")          # noqa: E731
    plain, listed = make({}), make(names)
    a, b = ([s for d in x for s in d["sleeves"]] for x in (plain, listed))
    assert b and [s["at_pt"] for s in a] == [s["at_pt"] for s in b] and all(s["tag"] is None and H.riser_words(s) == "S 14,16" and not s["tag_unread"] for s in b)
    assert P.PL.said(names[next(iter(names))]["lists"][0]) == "S 14,16"
