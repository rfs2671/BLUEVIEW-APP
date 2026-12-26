"""ONE TAG, SEVERAL PIPES on a sheet with no layers: the note lists what stands there, each pipe is a circle of its own. Which circles belong to the tag
and which service each one is are proven, or the row says nothing more than before. Made-up sheets only."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib import plan_riser_groups as R  # noqa: E402
from lib import plan_sleeve_sizes as Z  # noqa: E402
from lib import plan_stacks as S  # noqa: E402

BIG, MID, SMALL = 3.0, 2.2, 1.5


def ring(x, y, r):
    return {"x": x, "y": y, "r": r, "layer": "ink", "width": 0.3}


def tag(x, y, at, *note):
    return {"x": x, "y": y, "r": 14.0, "layerless": True, "note_strokes": {"right": list(note)}, "id": f"P-{int(x)}",
            "leaders": [{"layer": "ink", "tip": (at["x"], at["y"]), "why": "the arrow points at the row", "stack": {"circles": [dict(at)], "layers": ["ink"], "systems": []}}]}


def sheets():
    """Four groups whose notes leave each symbol one service; a fifth whose note is half read."""
    rings, tags = [], []

    def group(x, y, radii, point, *note, step=14.0, up=False):
        g = [ring(x + (0 if up else k * step), y + (k * step if up else 0), r) for k, r in enumerate(radii)]
        rings.extend(g)
        tags.append(tag(x, y - 200, g[point], *note))
    group(100, 500, (BIG,), 0, '4" SAN UP')
    group(200, 500, (BIG, MID), 0, '4" SAN UP', '3" VENT UP/DN')
    group(400, 500, (MID, BIG), 1, '4" SAN', '3" VENT', up=True)
    group(600, 500, (BIG, MID, SMALL), 2, '4" SAN DN', '3" VENT DN', "CW DN")
    group(800, 500, (BIG, MID), 0, "?????", '3" VENT DN')
    return [{"tags": tags, "round_symbols": rings}]


def named(sh):
    R.name_groups(sh)
    return [[c.get("service") for c in t["leaders"][0]["stack"]["circles"]] for g in sh for t in g["tags"]]


def test_each_circle_gets_the_service_its_symbol_size_has_over_the_whole_set():
    assert named(sheets()) == [["sanitary"], ["sanitary", "vent"], ["vent", "sanitary"], ["sanitary", "vent", "cold water"], ["sanitary", "vent"]]


def test_a_symbol_drawn_twice_is_one_circle():
    sh = sheets()
    sh[0]["round_symbols"] += [dict(c) for c in sh[0]["round_symbols"]]
    assert named(sh)[3] == ["sanitary", "vent", "cold water"]


def test_a_circle_too_many_in_line_names_nothing():
    sh = sheets()
    sh[0]["round_symbols"].append(ring(228, 500, MID))
    assert named(sh)[1] == [None]


def test_sizes_that_contradict_each_other_name_nothing_at_all():
    sh = sheets()
    sh[0]["tags"][0]["note_strokes"] = {"right": ['4" ST UP']}
    sh[0]["tags"].append(tag(1000, 300, ring(1000, 500, BIG), '4" V UP'))
    assert all(set(g) == {None} for g in named(sh))


def test_too_few_groups_prove_nothing():
    sh = sheets()
    sh[0]["tags"] = sh[0]["tags"][:3]
    assert all(set(g) == {None} for g in named(sh))


def test_two_services_nothing_tells_apart_stay_unnamed():
    assert R.services_by_size([((BIG, MID), ("sanitary", "vent"))] * 5) == {}
    assert R.services_by_size([((BIG, MID), ("sanitary", "vent"))] * 4 + [((BIG,), ("sanitary",))]) == {BIG: "sanitary", MID: "vent"}
    assert R.services_by_size([((BIG, BIG), ("sanitary", "vent"))] * 4 + [((BIG,), ("sanitary",))]) == {}


def test_the_rows_carry_each_pipes_service_and_its_own_line_of_the_note():
    sh = sheets()
    R.name_groups(sh)
    page = {"sheet_number": "P-1", "page_id": "p", "file_name": "p.pdf", "page_number": 1}
    rows = S.stack_rows("filed", page, None, [dict(sh[0]["tags"][3], letter="P", number="1")], {"dx": 0.0, "dy": 0.0, "usable": True}, True, [])
    assert [(r["system"], r["riser_group"], Z.pipe_size(r, r["system"], Z.DOWN)["text"], Z.ways_of(r, r["system"])) for r in rows] == [
        ("sanitary", True, '4"', ("down",)), ("vent", True, '3"', ("down",)), ("cold water", True, None, ("down",))]


@pytest.mark.parametrize("line,want", [('4" SAN', (4.0, "sanitary", ())), ('3" VENT UP/DN', (3.0, "vent", ("up", "down"))), ("CW", (None, "cold water", ())), ("4 VENT UP", (None, "vent", ("up",)))])
def test_a_line_of_a_group_may_name_a_pipe_and_no_way(line, want):
    p = Z.group_line(line)
    assert (p["inches"], p["service"], p["ways"]) == want


@pytest.mark.parametrize("line", ["LAV", "MIXING VALVE", '4" ?AN', '6"'])
def test_other_writing_names_no_pipe(line):
    assert Z.group_line(line) is None


# ── a leader that leaves the top or the bottom of the tag ───────────────────

def layerless_sheet(extra=()):
    ink = (30, 30, 30)

    def circle(x, y, r):
        k = 0.5523 * r
        q = [(x + r, y), (x, y + r), (x - r, y), (x, y - r)]
        o = [(0, k), (-k, 0), (0, -k), (k, 0)]
        return {"items": [("c", q[i], (q[i][0] + o[i][0], q[i][1] + o[i][1]), (q[(i + 1) % 4][0] - o[(i + 1) % 4][0], q[(i + 1) % 4][1] - o[(i + 1) % 4][1]), q[(i + 1) % 4]) for i in range(4)],
                "rect": (x - r, y - r, x + r, y + r), "filled": False, "colour": ink, "layer": "", "width": 0.7}

    def path(*pts):
        return {"items": [("l", a, b) for a, b in zip(pts, pts[1:])], "rect": (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)),
                "filled": False, "colour": ink, "layer": "", "width": 0.3}
    ds = [circle(300, 200, 14), path((286, 200), (314, 200)), path((298, 192), (300, 197)), path((299, 204), (300, 209)), path((300, 214), (300, 300), (312, 350)), path((311.2, 350.2), (312.8, 349.8), (313.2, 355.0), (311.2, 350.2)),
          circle(313.9, 358.2, 3.0), path((40, 40), (900, 40)), *[path(*e) for e in extra]]

    class Page:
        drawings, words, width, height, directed_word_boxes = ds, [], 1000.0, 800.0, []
    return Page()


def test_a_leader_from_the_bottom_of_the_rim_is_followed():
    t, = S.locate(layerless_sheet())["tags"]
    ld, = t["leaders"]
    assert ld["stack"] and abs(ld["stack"]["circles"][0]["x"] - 313.9) < 0.1


def test_a_line_that_only_passes_the_rim_starts_no_leader():
    pg = layerless_sheet(extra=[((314.0, 150.0), (314.0, 260.0))])
    t, = S.locate(pg)["tags"]
    assert len(t["leaders"]) == 1


def test_a_leader_drawn_twice_still_ends_on_its_arrow():
    pg = layerless_sheet(extra=[((300.0, 214.0), (300.0, 300.0)), ((300.0, 300.0), (312.0, 350.0))])
    t, = S.locate(pg)["tags"]
    ld, = t["leaders"]
    assert ld["stack"] and abs(ld["stack"]["circles"][0]["x"] - 313.9) < 0.1
