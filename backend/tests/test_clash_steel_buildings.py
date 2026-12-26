"""A building of steel studs, beams and posts in the clash list: one item a place, every kind of steel, windows and doors in its way. Generated
plans whose truth is known; points of a 1/4 in = 1 ft plan (1.5 pt to the inch)."""
import json
import math
import os
import random
import sys
from datetime import datetime, timezone

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lib import plan_clash as C  # noqa: E402
from lib.plan_clash_list import every_place  # noqa: E402

PPI = 1.5
WORD = {"1": "FIRST", "2": "SECOND", "3": "THIRD", "4": "FOURTH"}
#: each line-up may be this far off (in): together 2 in
MAX_IN = 1.0


def box(x0, y0, x1, y1):
    return [[x0 * PPI, y0 * PPI], [x1 * PPI, y0 * PPI], [x1 * PPI, y1 * PPI], [x0 * PPI, y1 * PPI]]


def a_ref(f):
    return {"page_id": f"a{f}", "sheet_number": f"A-10{f}.00", "sheet_title": f"{WORD[f]} FLOOR PLAN"}


def p_ref(f):
    return {"page_id": f"p{f}", "sheet_number": f"P-20{f}.00", "sheet_title": f"{WORD[f]} FLOOR SANITARY PLAN"}


def s_ref(f):
    return {"page_id": f"s{f}", "sheet_number": f"S-10{f}.00", "sheet_title": f"{WORD[f]} FLOOR FRAMING PLAN"}


def reg(max_in):
    return {"dx": 1.0, "dy": 1.0, "usable": True, "margin": 4.0, "anchors": 5000, "best_peak_anchors": 900, "second_peak_anchors": 100, "corners_arch": 1000, "corners_other": 1000,
            "wall_share_best": 0.9, "wall_share_second": 0.1, "rms_in": 0.1, "max_in": max_in, "wall_check": True, "independently_confirmed": True}


def member(element, f, b, tag=None, max_in=MAX_IN, **attrs):
    return {"emit_version": 1, "record_type": "structure", "track": "filed", "level": f"FLOOR_{f}", "element": element, "tag": tag, "label": f"{s_ref(f)['sheet_number']} {tag or element}",
            "s_sheet": s_ref(f), "a_sheet": a_ref(f), "polygon_a": box(*b), "placement": "placed", "refused": None,
            "registration": reg(max_in), "attrs": {"drawn_as": "at_level", **attrs}}


def pipe(f, x, y, tag="S-1", r=1.5, system="sanitary", note=None, max_in=MAX_IN):
    return {"record_type": "stack", "track": "filed", "plumbing_sheet": p_ref(f)["sheet_number"], "plumbing_page_id": f"p{f}", "tag_id": tag, "a_sheet": a_ref(f), "arch_page_id": f"a{f}",
            "status": "located", "footprint_arch": {"type": "circle", "x": x * PPI, "y": y * PPI, "r": r * PPI, "frame": "arch_page_pt"}, "pipe_systems": [system],
            "note_lines": [note] if note else None, "placement_refused": None, "registration": reg(max_in)}


def line_run(f, *segs, system="sanitary"):
    return {"record_type": "pipe_segments", "track": "filed", "plumbing_sheet": p_ref(f)["sheet_number"], "plumbing_page_id": f"p{f}", "arch_page_id": f"a{f}", "a_sheet": a_ref(f),
            "segments": [[a[0] * PPI, a[1] * PPI, b[0] * PPI, b[1] * PPI, system] for a, b in segs], "curves": [],
            "registration": reg(MAX_IN), "placement_refused": None}


class Page:
    """An architect's plan of straight lines and arcs."""
    rotation = 0
    words = directed_words = directed_word_boxes = ()

    def __init__(self):
        self.drawings = []
        self.width, self.height = 2592.0, 1728.0

    def line(self, *pts):
        q = [(x * PPI, y * PPI) for x, y in pts]
        xs, ys = [p[0] for p in q], [p[1] for p in q]
        self.drawings.append({"items": [("l", a, b) for a, b in zip(q, q[1:])], "rect": (min(xs), min(ys), max(xs), max(ys)), "layer": "", "filled": False, "colour": (0, 0, 0), "width": 0.5})

    def rect(self, x0, y0, x1, y1):
        self.line((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))

    def window(self, x0, x1, y0, y1, up=False):
        """Two jamb pieces, the edge lines of the opening, and a sash of three lines in the middle."""
        m = (y0 + y1) / 2
        t = (lambda *p: self.line(*[(b, a) for a, b in p])) if up else self.line
        t((x0, y0), (x1, y0))
        t((x0, y1), (x1, y1))
        for a, b in ((x0, x0 + 2), (x1 - 2, x1)):
            t((a, m - 2.5), (b, m - 2.5), (b, m + 2.5), (a, m + 2.5), (a, m - 2.5))
        t((x0 + 2, m - 0.8), (x1 - 2, m - 0.8), (x1 - 2, m + 0.8), (x0 + 2, m + 0.8), (x0 + 2, m - 0.8))
        t((x0 + 2.4, m), (x1 - 2.4, m))

    def door(self, x, y, w=36.0):
        """A swinging door in a wall along x: hinge (x, y), the leaf open square to the wall."""
        self.line((x, y), (x, y + w))
        a = [math.radians(v) for v in range(0, 91, 6)]
        self.line(*[(x + w * math.cos(v), y + w * math.sin(v)) for v in a])

    def close(self):
        pass


def payload(structure, plumbing, plans=None, floors="123", labels=None, fail=False):
    pages = [r(f) for f in floors for r in (a_ref, p_ref, s_ref)]
    tracks = {p["page_id"]: "filed" for p in pages}
    plans = plans or {}

    def open_page(ref):
        if fail:
            raise RuntimeError("no drawing")
        return plans.get(ref["page_id"]) or Page()
    res = C.check_gated(structure, plumbing, pages, page_tracks=tracks)
    facts = {"labels": {f"a{f}": labels or [] for f in floors}, "dates": {}, "notes": []}
    res["more"] = C.more_checks(res, structure=structure, plumbing=plumbing, pages=pages, page_tracks=tracks, facts=facts, open_page=open_page,
                               scales={f"a{f}": 1.5 for f in floors})            # 1/4 in = 1 ft, as every plan here is drawn
    rows = json.loads(json.dumps(C.pass_rows(res, project_id="p", company_id="c", now=datetime(2026, 12, 23, tzinfo=timezone.utc)), default=str))
    return C.route_payload(rows), res


def places(p):
    return every_place(p["items"])


def titled(p, words):
    return [i for i in places(p) if words in str(i.get("title") or i.get("a"))]


def base(floors="123"):
    """Something of steel on every floor, so that every floor is one that was looked at."""
    return [member("post", f, (900, 900, 906, 906)) for f in floors], [pipe(f, 700, 700, tag="S-9") for f in floors]


# ── one place for one braced wall ──────────────────────────────────────────

def test_a_braced_wall_with_pipes_on_every_floor_is_one_item_with_its_tags_and_floors():
    st, pl = base()
    for f in "123":
        st += [member("shear_wall", f, (100, 100, 106, 220), "SW 1"), member("hold_down", f, (100, 100, 106, 106), "SW 1", end="top")]
        pl += [pipe(f, 103, 160, "S-3"), pipe(f, 103, 180, "V-3", system="vent"), line_run(f, ((103, 101), (103, 112)), ((103, 150), (103, 158)))]
    p, res = payload(st, pl)
    assert len(res["flags"]) > 6                                    # what the review queue holds is as before
    got = [i for i in places(p) if "SW 1" in json.dumps(i)]
    assert len(got) == 1
    i = got[0]
    assert i["title"] and i["place"] and i["story"] and i["status"] == "flag" and i["rank"] == 1 and i["crop"]
    assert i["floors"] == ["1", "2", "3"] and i["tag"] == "S-3, V-3" and {"P-201", "S-102", "A-103"} <= set(i["sheets"])
    assert "lag for engineer review" in " ".join(i["story"])


def test_two_walls_of_one_tag_at_two_places_and_two_tags_are_not_one_item():
    st, pl = base()
    for f, x in (("1", 100), ("2", 100), ("2", 400)):
        st.append(member("shear_wall", f, (x, 100, x + 6, 220), "SW 1"))
        pl.append(pipe(f, x + 3, 160, f"S-{x}"))
    st.append(member("shear_wall", "2", (600, 100, 606, 220), "SW 2"))
    pl += [pipe("2", 603, 160, "S-600")] + [pipe(f, 800, y, t) for f in "12" for y, t in ((300, "V-7"), (500, "V-8"))]
    p, _ = payload(st, pl)
    assert sorted((i["tag"], tuple(i["floors"])) for i in titled(p, "braced wall")) == [("S-100", ("1", "2")), ("S-400", ("2",)), ("S-600", ("2",))]


def test_an_overlap_smaller_than_the_line_up_error_is_for_the_site():
    st, pl = base()
    st.append(member("shear_wall", "2", (100, 100, 106, 220), "SW 1"))
    pl.append(pipe("2", 107, 160, "S-3"))                           # half an inch into the wall, 2 in of error
    i, = titled(payload(st, pl)[0], "braced wall")
    assert i["status"] == "within_tolerance" and "heck on site" in " ".join(i["story"])


def test_a_line_that_ends_in_the_wall_is_not_said_to_cross_it():
    st, pl = base()
    st += [member("shear_wall", "2", (100, 100, 106, 220), "SW 1"), member("shear_wall", "2", (400, 100, 406, 220), "SW 2")]
    pl += [line_run("2", ((80, 150), (104, 150)), ((393, 150), (400.4, 150)))]
    got = {i["title"]: i for i in titled(payload(st, pl)[0], "braced wall")}
    assert set(got) == {"Drain pipes drawn into steel braced wall SW 1", "Drain pipes drawn at steel braced wall SW 2"}
    assert "across" not in json.dumps(got)


# ── pipes that go up, against every kind of steel ──────────────────────────

def test_a_pipe_down_through_a_beam_is_for_the_engineer():
    st, pl = base()
    st.append(member("beam", "2", (100, 100, 300, 108)))
    pl.append(pipe("2", 200, 104, "S-3", note="S UP & DN"))
    i, = titled(payload(st, pl)[0], "beam")
    assert (i["status"], i["floors"], i["tag"], i["rank"]) == ("flag", ["2"], "S-3", 1)


def test_the_pipe_is_shown_to_go_down_by_the_floor_below_it():
    st, pl = base("12")
    st += [member("beam", "2", (100, 100, 300, 108)), member("shear_wall", "1", (500, 100, 506, 200), "SW 1"), member("shear_wall", "2", (500, 100, 506, 200), "SW 1")]
    pl += [pipe("2", 200, 104, "S-3"), pipe("1", 200, 104, "S-3")]
    i, = titled(payload(st, pl, floors="12")[0], "beam")
    assert i["status"] == "flag"


def test_a_pipe_nothing_shows_to_go_down_through_a_beam_is_for_the_site():
    st, pl = base()
    st.append(member("beam", "2", (100, 100, 300, 108)))
    pl.append(pipe("2", 200, 104, "S-3", note="S UP"))
    i, = titled(payload(st, pl)[0], "beam")
    assert i["status"] == "within_tolerance" and "do not say" in " ".join(i["story"])


def test_a_post_and_a_bearing_wall():
    st, pl = base()
    st += [member("post", "2", (100, 100, 106, 106)), member("bearing_wall", "2", (300, 100, 306, 300))]
    pl += [pipe("2", 103, 103, "S-3"), pipe("2", 303, 200, "S-4")]
    p, _ = payload(st, pl)
    assert [(i["tag"], i["status"]) for i in titled(p, "steel post")] == [("S-3", "flag")]
    assert [(i["tag"], i["status"]) for i in titled(p, "bearing wall")] == [("S-4", "within_tolerance")]


def test_pipes_together_in_one_beam_are_one_place_and_the_beam_and_the_wall_at_one_spot_too():
    st, pl = base()
    st += [member("beam", "2", (100, 100, 300, 108)), member("bearing_wall", "2", (100, 99, 300, 109))]
    pl += [pipe("2", 200 + 8 * k, 104, f"S-{k}", note="S DN") for k in range(1, 4)]
    p, _ = payload(st, pl)
    got = [i for i in places(p) if i["kind"] == "steel_members"]
    assert [(i["title"], i["tag"]) for i in got] == [("Pipes drawn in a steel beam", "S-1, S-2, S-3")]
    assert "bearing wall" in json.dumps(got[0]["detail"])


def test_the_floor_line_says_the_steel_was_compared_only_when_it_was(monkeypatch):
    st, pl = base()
    st += [member("beam", f, (100, 100, 300, 108)) for f in "123"]
    text = lambda p: " ".join(g["text"] for g in p["floor_groups"]) + " ".join(g["line"] for g in p["floor_summary"])
    p, _ = payload(st, pl)
    assert "steel beams, posts and bearing walls" in text(p) and "not checked against the steel beams" not in text(p)
    from lib import plan_clash_steel
    monkeypatch.setattr(plan_clash_steel, "clash_more", lambda ctx: 1 / 0)
    p, _ = payload(st, pl)
    assert "not checked against the steel beams" in text(p)


@pytest.mark.parametrize("seed", range(40))
def test_every_pipe_in_steel_is_listed_and_no_other(seed):
    rnd = random.Random(seed)
    st, pl = base()
    want, sure = set(), set()
    n = 0
    for f in "123":
        for k in range(6):
            el = rnd.choice(["beam", "post", "bearing_wall", "header"])
            x, y = 100 + 130 * k, rnd.choice([100, 400])
            b = (x, y, x + 7, y + 7) if el == "post" else rnd.choice([(x, y, x + 90, y + 7), (x, y, x + 7, y + 90)])
            st.append(member(el, f, b))
            for _ in range(2):
                n += 1
                tag, r = f"S-{100 + n}", 1.5
                px, py = rnd.uniform(b[0] - 9, b[2] + 9), rnd.uniform(b[1] - 9, b[3] + 9)
                down = rnd.random() < 0.6
                pl.append(pipe(f, px, py, tag, r, note="S DN" if down else "S UP"))
                deep = C.circle_penetration(px * PPI, py * PPI, r * PPI, box(*b)) / PPI
                if deep <= 0:
                    continue
                if el == "bearing_wall":
                    if deep >= 2 * MAX_IN:
                        want.add(tag)
                    continue
                want.add(tag)
                if deep >= 2 * MAX_IN and (el == "post" or down):
                    sure.add(tag)
    p, _ = payload(st, pl)
    items = [i for i in places(p) if i["kind"] == "steel_members"]
    said = [t for i in items for t in i["tag"].split(", ")]
    assert set(said) == want and len(said) == len(set(said))
    flagged = {t for i in items if i["status"] == "flag" for t in i["tag"].split(", ")}
    assert sure <= flagged
    assert all(set(i["tag"].split(", ")) & sure for i in items if i["status"] == "flag")


# ── windows and doors ──────────────────────────────────────────────────────

def test_a_post_in_a_window_and_a_window_in_a_braced_wall():
    st, pl = base()
    st += [member("post", "1", (125, 101, 131, 107)), member("shear_wall", "2", (300, 101, 420, 107), "SW 6"), member("shear_wall", "3", (300, 101, 420, 107), "SW 6")]
    plans = {f"a{f}": Page() for f in "123"}
    plans["a1"].window(100, 160, 99, 109)
    for f in "23":
        plans[f"a{f}"].window(330, 378, 99, 109)
    pl += [pipe(f, 800, y, t) for f in "123" for y, t in ((300, "V-7"), (500, "V-8"))]
    p, _ = payload(st, pl, plans)
    assert sorted((i["title"], tuple(i["floors"]), i["status"]) for i in titled(p, "Window")) == [
        ("Window drawn where a steel braced wall SW 6 stands", ("2", "3"), "flag"), ("Window drawn where a steel post stands", ("1",), "flag")]


def test_a_post_at_the_jamb_a_stair_and_a_hatched_wall_are_no_window():
    st, pl = base()
    st += [member("post", "1", (93, 101, 99.5, 107)), member("post", "1", (300, 101, 306, 107)), member("post", "1", (500, 101, 506, 107))]
    g = Page()
    g.window(100, 160, 99, 109)                                     # its jamb begins where the post ends
    for k in range(6):
        g.line((280, 90 + 9.5 * k), (322, 90 + 9.5 * k))            # treads, closed at the sides
    g.line((280, 90), (280, 137.5))
    g.line((322, 90), (322, 137.5))
    g.rect(470, 99, 540, 109)                                       # a piece of wall with its studs
    g.line((470, 102), (540, 102))
    for k in range(17):
        g.line((472 + 4 * k, 99), (474 + 4 * k, 109))
    assert titled(payload(st, pl, {"a1": g})[0], "Window") == []


def test_a_post_in_a_door_is_on_the_way_out_and_one_beside_it_is_not():
    st, pl = base()
    st += [member("post", "1", (115, 98, 121, 104)), member("post", "1", (93, 98, 99, 104))]
    g = Page()
    g.door(100, 100)
    i, = titled(payload(st, pl, {"a1": g})[0], "Door")
    assert i["status"] == "flag" and i["rank"] == 0


def test_windows_that_could_not_be_compared_are_named():
    st, pl = base()
    p, _ = payload(st, pl, fail=True)
    said = [str(n.get("line")) for n in p["not_checked"]]
    assert any("Windows and doors" in s for s in said)
    p, _ = payload(st, pl)
    assert any("Sliding doors" in str(n.get("line")) for n in p["not_checked"])


@pytest.mark.parametrize("seed", range(30))
def test_every_post_in_a_window_is_listed_and_no_other(seed):
    rnd = random.Random(seed)
    st, pl = base("1")
    g, want = Page(), 0
    for k in range(8):
        up = rnd.random() < 0.5
        x0, wide, deep = 100 + 200 * k, rnd.choice([24, 36, 60, 96]), rnd.choice([6, 8, 10, 13])
        y0 = 100
        lo, hi = (x0, x0 + wide)
        if up:
            g.window(y0, y0 + wide, x0, x0 + deep, up=True)
            lo, hi = y0, y0 + wide
        else:
            g.window(x0, x0 + wide, y0, y0 + deep)
        at = rnd.uniform(lo - 20, hi + 14)
        mid = (x0 if up else y0) + deep / 2
        b = (mid - 3, at, mid + 3, at + 6) if up else (at, mid - 3, at + 6, mid + 3)
        st.append(member("post", "1", b))
        part = min(hi, at + 6) - max(lo, at)
        if part <= 0 or abs(part - 2.0) < 0.3:                      # at the limit itself either answer is right
            if part > 0:
                st.pop()
            continue
        want += part > 2.0
    p, _ = payload(st, pl, {"a1": g}, floors="1")
    assert len(titled(p, "Window")) == want


def test_a_concrete_building_hears_nothing_of_steel():
    st = [dict(member("column", "1", (100, 100, 120, 120)), attrs={"material": "concrete", "drawn_as": "at_level"})]
    p, _ = payload(st, [pipe("1", 300, 300)], floors="1")
    assert "steel beam" not in json.dumps(p) and "braced wall" not in json.dumps([i for i in p["not_checked"] if "studs" in str(i)])
