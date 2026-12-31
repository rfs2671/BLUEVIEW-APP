"""THE SIZE OF A SLEEVE'S PIPE: what a riser diagram prints for a pipe beside its vent, over a bundle, at a fixture's mark or on a sheet without tags, how sure it is, and
what the engineer is asked. On made-up sheets (no customer drawing).

A size is given only from a print that belongs to the pipe or names its kind; a size nobody can be sure of says so on its line and is asked once, with every place."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_a_riser_diagram_gives_the_pipe_its_size as D  # noqa: E402
import test_every_pipe_mark_has_one_end as E  # noqa: E402
import test_sleeve_duct_and_riser_holes as DH  # noqa: E402
import test_sleeve_shop_drawing_places as M  # noqa: E402
from lib import plan_drain_marks as DM  # noqa: E402
from lib import plan_riser_sizes as RS  # noqa: E402
from lib import plan_sleeve_compare as C  # noqa: E402
from lib import plan_sleeve_store as S  # noqa: E402
from lib import plan_takeoff_pipes as TP  # noqa: E402

RULE = D.RULE

def stack_and_vent(x, n, shows=True, own=None, at=7.0):
    """A stack to the ground and its dashed vent beside it down to the second floor, one 4" beside both on each storey; `shows`: the 4" stands there under the vent as well."""
    d, w = D.tag(x, 150, "P", str(n))
    drawn = [d, E.lines((x, 161), (x, 176), width=0.3), D.pipe(x, 180, 600), D.pipe(x + 5, 188, 450, True), E.lines((x, 185), (x + 5, 188), width=D.PIPE)]
    words = w + [D.word('4"', x + at, y) for y in (260, 380) + ((500,) if shows else ())]
    return drawn, words + ([D.word(own, x - 14, y) for y in (260, 380)] if own else [])


def diagram(*pairs, title="SANITARY AND VENT RISER DIAGRAM"):
    return RS.read(D.sheet(title, [q for p in pairs for q in p[0]], [w for p in pairs for w in p[1]]), "P-503")


def through(r, tag, service, floor="3"):
    return RS.Sizes([r]).through(tag, service, floor)




# ── one size beside a stack and its vent ────────────────────────────────────

def test_a_size_beside_a_stack_and_its_vent_is_the_stacks_where_the_riser_shows_it_and_to_confirm_for_the_vent():
    r = diagram(stack_and_vent(200, 1))
    drain, vent = through(r, "P-1", "sanitary"), through(r, "P-1", "vent")
    assert (drain["inches"], drain.get("unsure")) == (4.0, None)
    assert vent["inches"] == 4.0 and "by the drain and its vent side by side" in vent["unsure"]


def test_other_risers_make_it_likely_and_too_few_of_them_say_nothing():
    many = diagram(*[stack_and_vent(200 + 160 * i, i + 1, shows=i < 3) for i in range(4)])
    few = diagram(*[stack_and_vent(200 + 160 * i, i + 1, shows=i < 2) for i in range(3)])
    assert through(many, "P-4", "sanitary")["inches"] == 4.0 and "at other risers of P-503" in through(many, "P-4", "sanitary")["unsure"]
    assert through(few, "P-3", "sanitary")["inches"] is None


def test_a_stack_with_a_size_of_its_own_leaves_the_other_to_the_vent():
    r = diagram(stack_and_vent(200, 1, own='6"'))
    assert through(r, "P-1", "sanitary")["inches"] == 6.0
    assert (through(r, "P-1", "vent")["inches"], through(r, "P-1", "vent").get("unsure")) == (4.0, None)


def test_the_takeoff_says_which_sizes_are_to_confirm_and_a_plans_size_goes_before_them():
    r = diagram(stack_and_vent(200, 1))
    vent = [dict(q, sheet="P-503") for q in r["diagrams"][0]["risers"] if q["service"] == "vent"]
    under = {"roof": "3", "3": "2", "2": "1", "1": None}
    got = TP._size(vent, {}, "2", "3", under)
    assert got["inches"] == 4.0 and got["unsure"]
    got = TP._size(vent, {"2": {"up": [3.0], "sheets": {"P-302"}}}, "2", "3", under)
    assert (got["inches"], got.get("unsure"), got["said"]) == (3.0, None, [(3.0, ["P-302"])])


# ── tags without a line of their own, and sheets without tags ───────────────

def _named(y, *texts):
    """A note of one line for each of the pipes at 300, 306 and 312, led across them by a thin box."""
    box = [E.lines((295, y - 0.8), (317, y - 0.8), (317, y + 0.8), (295, y + 0.8), (295, y - 0.8), width=D.PIPE), E.lines((280, y), (295, y), width=D.PIPE)]
    return box, [D.word(t, 275 - 5 * len(t), y + 12 * i - 12) for i, t in enumerate(texts)]


def test_a_tag_right_over_pipes_that_one_note_names_is_the_tag_of_them_all():
    d, w = D.tag(306, 160, "P", "9")
    notes = [_named(y, '4"CW', '2"HW', '1"HWR') for y in (260, 380)]
    r = RS.read(D.sheet("DOMESTIC WATER RISER DIAGRAM", [d, *[D.pipe(x, 180, 600) for x in (300, 306, 312)], *[n[0] for n in notes]], w + [q for n in notes for q in n[1]]), "P-502")
    q = [q for g in r["diagrams"] for q in g["risers"] if q["tag"] == "P-9"]
    assert {x["service"]: {z["inches"] for z in x["sizes"]} for x in q} == {"cold water": {4.0}, "hot water": {2.0}, "hot water return": {1.0}}


def test_a_pipe_of_a_diagram_without_tags_is_known_by_the_floors_it_goes_through():
    r = RS.read(D.sheet("GAS RISER DIAGRAM", [D.pipe(300, 180, 600), D.pipe(500, 400, 470)], [D.word('3"', 304, 260), D.word('1"', 504, 420)]), "P-506")
    z = RS.Sizes([r])
    got = z.by_floors("gas", {"P-A": {"roof", "3", "2", "1"}, "P-5": {"2"}})
    assert {t: g["inches"] for t, g in got.items()} == {"P-A": 3.0, "P-5": 1.0} and "prints no riser tags" in got["P-5"]["says"]
    assert not z.by_floors("gas", {"P-5": {"2"}, "P-6": {"2"}})            # two risers of the plans go through just that floor
    assert not z.by_floors("gas", {"P-5": {"2", "3"}}) and not z.by_floors("vent", {"P-5": {"2"}})


# ── the next storey ─────────────────────────────────────────────────────────

FIVE = (("ROOF", 100.0), ("FOURTH FLOOR", 200.0), ("THIRD FLOOR", 320.0), ("SECOND FLOOR", 440.0), ("FIRST FLOOR", 560.0))


def _five(sizes, y1=600):
    d, w = D.tag(300, 50, "S", "1")
    return RS.read(D.sheet("STORM RISER DIAGRAM", [d, E.lines((300, 61), (300, 76), width=0.3), D.pipe(300, 80, y1)], w + [D.word(t, 304, y) for y, t in sizes.items()], FIVE), "P-505")


def test_the_next_storeys_size_is_to_confirm_and_only_of_a_pipe_that_goes_on_without_a_change():
    s = next(q["service"] for q in _five({260: '4"'})["diagrams"][0]["risers"])
    got = through(_five({260: '4"'}), "S-1", s, "2")
    assert got["inches"] == 4.0 and got["unsure_kind"] == "next" and "3rd to 4th floor" in got["unsure"]
    ends = through(_five({260: '4"'}, y1=430), "S-1", s, "2")               # the pipe ends over the slab: the size is information and no more
    assert ends["inches"] is None and ends["not_through"] and ends["maybe"] == 4.0
    assert through(_five({260: '4"', 500: '6"'}), "S-1", s, "2")["inches"] == 6.0


def _printed(*sizes, joints=(), service="sanitary", doubt=()):
    """A riser S-1 through seven floors with these sizes: (from floor, to floor, inches)."""
    floors = list("7654321")
    ys = {f: 100.0 * (i + 1) for i, f in enumerate(floors)}
    of = lambda zs: [{"from": a, "to": b, "inches": v, "text": f'{v:g}"', "y": (ys[a] + ys[b]) / 2} for a, b, v in zs]                    # noqa: E731
    riser = {"tag": "S-1", "service": service, "at": [0, 0], "sizes": of(sizes), "doubt": [dict(z, why="it stands apart", at=[0, 0]) for z in of(doubt)], "passes": floors, "joints": list(joints), "lines": ys, "why": None}
    return through({"sheet": "P-501", "why": None, "diagrams": [{"title": "X", "services": [service], "floors": floors, "risers": [riser]}]}, "S-1", service, "4")


@pytest.mark.parametrize("sizes, more, words", [
    ([("5", "6", 2.0), ("1", "2", 4.0)], {}, ('2"', '4"', "on the other side of the slab")),              # it grows somewhere between, and nothing says on which side of this slab
    ([("5", "6", 0.75), ("1", "2", 2.0)], {"service": "cold water"}, ('3/4"', '2"', "on the other side of the slab")),
    ([("2", "3", 3.0), ("6", "7", 2.0)], {}, ('3"', '2"', "on the other side of the slab")),
    ([("5", "6", 2.0)], {"doubt": [("1", "2", 4.0)]}, ('2"', '4"', "on the other side of the slab")),
    ([("5", "6", 2.0)], {"joints": [350.0]}, ('2"', "something joins the pipe between that print and the 4th floor")),
    ([("2", "3", 2.0)], {"joints": [450.0]}, ('2"', "something joins the pipe between that print and the 4th floor"))])
def test_no_size_is_carried_from_the_next_storey_against_a_sign(sizes, more, words):
    got = _printed(*sizes, **more)
    assert got["status"] == "to_confirm" and got["inches"] is None and all(w in got["why"] for w in words), got["why"]


def test_a_size_is_carried_from_the_next_storey_where_nothing_speaks_against_it():
    for sizes, more in (([("5", "6", 2.0)], {}), ([("5", "6", 2.0)], {"joints": [250.0, 550.0]}), ([("5", "6", 2.0), ("6", "7", 1.5)], {})):
        got = _printed(*sizes, **more)
        assert got["inches"] == 2.0 and got["unsure_kind"] == "next", got


# ── a size in front of a fixture's mark ─────────────────────────────────────

@pytest.mark.parametrize("text, mark, inches", [('3"AD-1', "AD-1", 3.0), ('4" C.F.R.D', "CFRD", 4.0), ('2 1/2" QX-7', "QX-7", 2.5), ('3" CW', None, None), ('3"', None, None), ("AD-1", None, None), ('33"AD-1', None, None)])
def test_any_mark_behind_a_size_is_a_mark_and_a_service_is_none(text, mark, inches):
    got = RS.sized_mark(text)
    assert (got and got["mark"], got and got["inches"]) == (mark, inches)


def _marked(*marks):
    return [{"sheet": "P-306", "diagrams": [{"marks": [{"mark": m, "inches": v, "text": f'{v:g}" {m}', "floor": f, "at": []} for m, v, f in marks]}]}]


def test_the_size_at_a_mark_is_only_of_that_mark_on_that_floor():
    r = _marked(("AD-1", 3.0, "2"), ("FD-1", 4.0, "2"), ("FD-2", 2.0, "1"))
    assert DM.size_of(r, ["AD-1"], "2")["inches"] == 3.0
    assert DM.size_of(r, ["AD-2"], "2") is None                             # another number is another drain
    other = DM.size_of(r, ["AD-1"], "1")
    assert other["inches"] is None and other["maybe"] == 3.0
    assert DM.size_of(_marked(("AD-1", 3.0, "2"), ("AD-1", 4.0, "2")), ["AD-1"], "2")["differ"] == [3.0, 4.0]
    two = DM.size_of(r, ["AD-1", "TD-9"], "2")                              # another mark stands as near, and nothing says its size
    assert two["inches"] is None and "TD-9" in two["why"]


def test_the_size_in_front_of_a_mark_is_not_that_of_the_word_or_the_floor_beside_it():
    d, w = D.tag(300, 150, "S", "1")
    page = D.sheet("STORM RISER DIAGRAM", [d, E.lines((300, 161), (300, 176), width=0.3), D.pipe(300, 180, 600)],
                   w + [D.word('3"AD-1', 500, 430), D.word('2"', 600, 430), D.word("FD-2", 640, 430), D.word('4"RD-1', 700, 380)])
    marks = [m for g in RS.read(page, "P-505")["diagrams"] for m in g.get("marks") or ()]
    assert [(m["mark"], m["inches"], m["floor"]) for m in marks] == [("AD-1", 3.0, "2")]            # a size away from the mark, and a mark in the middle of a storey, are of nothing


def test_the_mark_of_a_drain_is_the_nearest_and_one_that_sends_elsewhere_is_none():
    page = lambda *ws: SimpleNamespace(width=600.0, height=600.0, drawings=[], directed_word_boxes=list(ws), letters=lambda: [], rotation=0)          # noqa: E731
    got = lambda *ws: [x["marks"] for x in DM.beside(page(*ws), [(100, 100, 6)])]                                                                  # noqa: E731
    assert got(D.word("AD-1", 110, 100), D.word("FD-2", 150, 100)) == [["AD-1"]]
    assert got(D.word("AD-1", 110, 100), D.word("FD-2", 70, 100)) == [["AD-1", "FD-2"]]
    assert got(D.word("UP", 110, 100), D.word("TO", 125, 100), D.word("AD-1", 140, 100)) == [["UP"]] and got(D.word("AD-1", 190, 100)) == []


AD, FD = lambda x, y=100: D.word("AD-1", x, y), lambda x, y=100: D.word("FD-2", x, y)


@pytest.mark.parametrize("words, drains, others, want", [
    ([AD(110)], [(100, 100, 6), (160, 100, 6)], [], {100: (["AD-1"], [])}),                                               # nearer to the first: the second has none
    ([AD(110), FD(210, 130)], [(100, 100, 6), (160, 100, 6)], [], {100: (["AD-1"], [])}),
    ([AD(110), FD(170)], [(100, 100, 6), (160, 100, 6)], [], {100: (["AD-1"], []), 160: (["FD-2"], [])}),
    ([AD(120)], [(100, 100, 6), (164, 100, 6)], [], {100: (["AD-1"], ["AD-1"]), 164: (["AD-1"], ["AD-1"])}),              # between the two
    ([AD(110)], [(160, 100, 6)], [(100, 100, 6)], {}),                                                                    # the other drain prints its own size, and the mark is its mark all the same
    ([AD(110), FD(70)], [(100, 100, 6)], [], {100: (["AD-1", "FD-2"], [])})])
def test_each_mark_is_of_one_drain_and_each_drain_has_one_mark(words, drains, others, want):
    page = SimpleNamespace(width=600.0, height=600.0, drawings=[], directed_word_boxes=words, letters=lambda: [], rotation=0)
    got = DM.beside(page, drains, others)
    assert {int(g["at"][0]): (g["marks"], g.get("shared") or []) for g in got} == want
    r = _marked(("AD-1", 3.0, "2"), ("FD-2", 3.0, "2"))
    for g in got:
        z = DM.size_of(r, g["marks"], "2", g.get("shared") or ())
        sure = len(g["marks"]) == 1 and not g.get("shared")
        assert (z["status"] == "printed") == sure and (sure or z["maybe"] == 3.0 and all(m in z["why"] for m in g["marks"]) and ("another drain" in z["why"]) == bool(g.get("shared"))), z


# ── a row of pipes that are not told apart ──────────────────────────────────

def _row(storm, gas):
    def one(size, title, no):
        return RS.read(D.risers((300, "P", "7", dict.fromkeys(D.ALL4, size), False), title=title), no)
    rows = [q for f in "23" for q in E.row(f, "P-7", (400, 100), ["ST UP & DN", "G UP & DN"], ["storm", "gas"])]
    return M.build(rows, rule=RULE, riser_sheets=[one(storm, "STORM RISER DIAGRAM", "P-505"), one(gas, "GAS RISER DIAGRAM", "P-506")])["3"]


def test_one_size_for_each_pipe_it_can_be_is_sure_and_the_pipe_is_not():
    assert all(s["pipe_size"]["inches"] == 4.0 and "the size is sure and the pipe is not" in s["pipe_size"]["riser"] for s in _row('4"', '4"')["sleeves"])


def test_mixed_sizes_name_the_largest_as_at_most_and_never_as_the_size():
    d = _row('2"', '4"')
    assert all(s["pipe_size"]["inches"] is None and s["hole"]["d_in"] is None and s["pipe_size"]["why"].endswith('at most 4"') for s in d["sleeves"])


# ── one item for the engineer for each kind ─────────────────────────────────

def test_the_engineer_is_asked_once_for_each_kind_with_all_its_places():
    rows = [q for i in range(5) for f in "123" for q in [M.riser(f, f"V-{i + 1}", "vent", 100 + 60 * i, 100, "V UP&DN")]]
    d = M.build(rows, rule=RULE)["3"]
    size = [t for t in d["trouble"] if t["kind"] == "size"]
    assert len(size) == 1 and size[0]["of"] == [1, 2, 3, 4, 5] and "What size are they" in size[0]["text"]
    assert all(size[0]["no"] not in s["trouble"] for s in d["sleeves"])     # a question about a size is no trouble of the place


def test_a_size_that_is_not_sure_is_on_the_sleeves_own_line_and_the_floor_is_not_ready():
    rows = [q for f in "123" for q in [M.riser(f, "P-1", "vent", 100, 100, "V UP&DN")]]
    d = M.build(rows, rule=RULE, riser_sheets=[diagram(stack_and_vent(200, 1))])["3"]
    s = d["sleeves"][0]
    assert s["pipe_size"]["inches"] == 4.0 and s["hole"]["d_in"] == 6.0 and s["pipe_size"]["unsure"] in s["confirm"]
    assert "Is this vent 4" in " ".join(t["text"] for t in d["trouble"])


# ── the job's own sleeve drawing, as a second look ──────────────────────────

def _own(s, service, size, dx=0.0, no="SL-102"):
    return {"floor": "2", "system": service, "printed_size_in": size, "footprint_arch": {"x": s["at_pt"][0] + dx * M.PPI, "y": s["at_pt"][1]}, "a_sheet": M.arch("2"), "sheet": {"sheet_number": no}, "revision_dates": ["1/9/2024", "11/13/2024"]}


def test_the_jobs_own_sleeve_drawing_is_said_on_each_line_and_gives_nothing():
    d = M.build([M.riser("2", f"S-{i + 1}", "sanitary", 100 + 60 * i, 100, '4" UP&DN' if i else "S UP&DN") for i in range(5)], rule=RULE)["2"]
    a, b, c, e, _f = d["sleeves"]
    before = [(s["pipe_size"], s["hole"]) for s in d["sleeves"]]
    page = d["sheets_used"][0]["page_id"]
    far = dict(_own(e, "gas", 3.0), footprint_arch={"x": 9000.0, "y": 9000.0})
    c_ = C.compare(d, [_own(b, "sanitary", 6.0), _own(c, "sanitary", 5.0), _own(e, "sanitary", 6.0, dx=14.0), far], dates={page: "9/22/2025"})
    line = c_["rows"]
    assert line[str(b["no"])] == "the job's own sleeve drawing SL-102, dated 11/13/2024, has a 6\" hole here"
    assert "has a 5\" hole here, and this drawing a 6\" one" in line[str(c["no"])] and "from here" in line[str(e["no"])] and line[str(a["no"])].endswith("has no hole here")
    said = {x["kind"]: x["text"] for x in c_["disagree"]}
    assert set(said) == {"size", "moved", "extra", "missing"} and "1 hole of that sheet for gas, 3" in said["missing"]
    assert "older than the plans of this floor" in c_["older"] and "9/22/2025" in c_["older"]
    assert [(s["pipe_size"], s["hole"]) for s in d["sleeves"]] == before
    assert C.compare(d, [_own(b, "sanitary", 6.0)], dates={page: "3/2/2023"})["older"] is None and C.compare(d, [_own(b, "sanitary", 6.0)])["older"] is None
    d["comparison"] = c_
    p = S.floor_payload(d, {})
    assert p["sleeves"][1]["beside"] == line[str(b["no"])] and len(p["comparison"]["disagree"]) == 4 and p["comparison"]["older"]


def test_a_hole_of_that_sheet_for_another_service_is_named_and_is_no_match():
    d = M.build([M.riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN')], rule=RULE)["2"]
    c = C.compare(d, [_own(d["sleeves"][0], "vent", 6.0)])
    assert c["rows"]["1"].endswith('has a 6" hole here, for vent') and [x["kind"] for x in c["disagree"]][0] == "service" and not c["same"]


# ── a duct's size and its hole's ────────────────────────────────────────────

def test_a_ducts_own_size_and_the_size_of_its_hole_are_counted_apart():
    sh = [DH.sheet("1", [DH.mark(300, 60, "12X8 UP", 12, 8), DH.mark(200, 60, "10X6 UP", 10, 6)]), DH.sheet("2", [DH.mark(300, 60, "12X8 DN", 12, 8), DH.mark(200, 60, "8X8 DN", 8, 8)])]
    c = DH.floors(sh)["2"]["duct_info"]["counts"]
    assert (c["placed"], c["no_size"], c["no_hole"], c["sized"]) == (2, 1, 1, 0)
    c = DH.floors(sh, {"duct_rule": "yes"})["2"]["duct_info"]["counts"]
    assert (c["no_size"], c["no_hole"], c["sized"]) == (1, 0, 1)
