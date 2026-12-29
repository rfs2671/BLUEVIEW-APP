"""THE SIZE OF A PIPE FROM THE RISER DIAGRAMS, on made-up sheets (no customer drawing).

A diagram's size belongs to the pipe it stands at and to the storey it stands in; a branch's size, a size between two pipes and a storey whose floor line was not
read give nothing. The plan's own size wins, a contradiction is quoted from both sheets, and nothing is carried past a joint."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_every_pipe_mark_has_one_end as E  # noqa: E402
import test_sleeve_shop_drawing_places as M  # noqa: E402
from lib import plan_pipe_names as PN  # noqa: E402
from lib import plan_riser_sizes as RS  # noqa: E402
from lib import plan_sleeve_places as P  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402
from lib import plan_sleeve_store as S  # noqa: E402

RULE = {"add_in": 2.0, "by": "Demo user", "at": "2026-12-28"}
#: the floor lines of the made-up diagram, points down the sheet
FLOORS = (("ROOF", 200.0), ("THIRD FLOOR", 320.0), ("SECOND FLOOR", 440.0), ("FIRST FLOOR", 560.0))
PIPE = 1.4


def word(t, x, y, h=8.0):
    """A word that begins at x, on the line y; every letter 5 wide."""
    return (t, x, y - h / 2, x + 5.0 * len(t), y + h / 2, "ltr")


def tag(x, y, over, under, r=11.0):
    return [E.ring(x, y, r), E.lines((x - r, y), (x + r, y))], [word(over, x - 2.5 * len(over), y - 5, 6.0), word(under, x - 2.5 * len(under), y + 5, 6.0)]


def pipe(x, y0, y1, dashed=False):
    if not dashed:
        return [E.lines((x, y0), (x, y1), width=PIPE)]
    out, y = [], y0
    while y < y1:
        out.append(E.lines((x, y), (x, min(y + 9, y1)), width=PIPE))
        y += 13
    return out


def sheet(title, drawn, words, floors=FLOORS):
    d = [E.lines((100, y), (1100, y), width=0.3) for _n, y in floors] + [q for g in drawn for q in (g if isinstance(g, list) else [g])]
    ws = [w for n, y in floors for w in [word(n.split()[0], 104, y - 6)] + ([word(n.split()[1], 104 + 5 * len(n.split()[0]) + 4, y - 6)] if " " in n else [])]
    x = 300
    for t in title.split():
        ws.append(word(t, x, 640, 10.0))
        x += 5 * len(t) + 5
    ws += words
    letters = [(ch, w[1] + 5.0 * i, w[2], w[1] + 5.0 * i + 4.5, w[4]) for w in ws for i, ch in enumerate(w[0])]
    return SimpleNamespace(width=1200.0, height=800.0, drawings=d, directed_word_boxes=ws, letters=lambda: letters, rotation=0)


def risers(*pipes, title="SANITARY RISER DIAGRAM", more=(), said=(), floors=FLOORS):
    """A sheet of upright pipes with a tag on top of each: [(x, letters, number, {y: size}, dashed)]."""
    drawn, words = list(more), list(said)
    for x, a, n, sizes, dashed in pipes:
        d, w = tag(x, 150, a, n)
        drawn += [d, E.lines((x, 161), (x, 176), width=0.3), pipe(x, 180, 600, dashed)]
        words += w + [word(t, x + 4, y) for y, t in sizes.items()]
    return sheet(title, drawn, words, floors)


def of(reading, name, service):
    return next(q for d in reading["diagrams"] for q in d["risers"] if q["tag"] == name and q["service"] == service)


def sizes(reading, name, service):
    return {(z["from"], z["to"]): z["inches"] for z in of(reading, name, service)["sizes"]}


ALL4 = {260: '4"', 380: '4"', 500: '4"'}


# ── what a diagram says ─────────────────────────────────────────────────────

def test_each_size_is_of_its_pipe_and_its_storey():
    r = RS.read(risers((300, "S", "1", {260: '3"', 380: '4"', 500: '4"'}, False), (420, "V", "1", {260: '2"', 380: '3"'}, True)), "P-501")
    assert r["why"] is None and [d["floors"] for d in r["diagrams"]] == [["roof", "3", "2", "1"]]
    assert sizes(r, "S-1", "sanitary") == {("3", "roof"): 3.0, ("2", "3"): 4.0, ("1", "2"): 4.0}
    assert sizes(r, "V-1", "vent") == {("3", "roof"): 2.0, ("2", "3"): 3.0}


def test_the_size_of_a_branch_is_never_the_risers():
    branch = [E.lines((300, 400), (380, 400), width=PIPE)]
    r = RS.read(risers((300, "S", "1", {260: '4"'}, False), more=[branch], said=[word('2"', 335, 393)]), "P-501")
    assert sizes(r, "S-1", "sanitary") == {("3", "roof"): 4.0}
    # and a size in the corner of the two is told as such, for a person to say
    q = of(RS.read(risers((300, "S", "1", {260: '4"'}, False), more=[branch], said=[word('2"', 304, 393)]), "P-501"), "S-1", "sanitary")
    assert ("2", "3") not in {(z["from"], z["to"]) for z in q["sizes"]} and [z["inches"] for z in q["doubt"]] == [2.0] and q["doubt"][0]["corner"]


def test_a_size_between_two_pipes_is_of_neither():
    r = RS.read(risers((300, "S", "1", {260: '4"'}, False), (320, "S", "2", {}, False), said=[word('3"', 305.25, 380)]), "P-501")
    assert ("2", "3") not in sizes(r, "S-1", "sanitary") and all(("2", "3") != (z["from"], z["to"]) for d in r["diagrams"] for q in d["risers"] if q["tag"] == "S-2" for z in q["sizes"])


def test_a_note_led_by_a_thin_box_across_two_pipes_is_of_both():
    def mark(y):
        return [E.lines((295, y - 0.8), (317, y - 0.8), (317, y + 0.8), (295, y + 0.8), (295, y - 0.8), width=PIPE), E.lines((280, y), (295, y), width=PIPE)]
    two = [m for y in (260, 380) for m in mark(y)] + E.letters('4"S', 254, 264, 8) + E.letters('3"V', 254, 276, 8) + E.letters('4"S', 254, 384, 8) + E.letters('3"V', 254, 396, 8)
    d, w = tag(300, 150, "P", "1")
    r = RS.read(sheet("SANITARY RISER DIAGRAM", [d, E.lines((300, 161), (300, 176), width=0.3), pipe(300, 180, 600), pipe(312, 180, 600, True), two,
                                                 E.lines((300, 190), (312, 202), width=PIPE)], w), "P-501")
    assert sizes(r, "P-1", "sanitary") == {("3", "roof"): 4.0, ("2", "3"): 4.0}
    assert sizes(r, "P-1", "vent") == {("3", "roof"): 3.0, ("2", "3"): 3.0}


@pytest.mark.parametrize("text, inches, service", [('1 1/2" CW', 1.5, "cold water"), ('1-1/4"DHW', 1.25, "hot water"), ('4" (101 GPM)', 4.0, None), ('3"', 3.0, None), ('4" FD', None, None), ('12"x12"', None, None), ('9"', None, None)])
def test_what_is_a_size_and_what_is_not(text, inches, service):
    got = RS._parse(text)
    assert (got and got["inches"], got and got["service"]) == (inches, service)


def stepped(gap=0.0):
    """S-1 comes down, steps aside under the 2nd floor by one level line and goes on as S-2; S-3 stands by itself."""
    drawn, words = [], []
    for x, y, n in ((300, 150, "1"), (420, 465, "2"), (600, 150, "3")):
        d, w = tag(x if n != "2" else x + 20, y if n != "2" else 490, "S", n)
        drawn, words = drawn + d, words + w
    drawn += [E.lines((300, 161), (300, 176), width=0.3), E.lines((600, 161), (600, 176), width=0.3), pipe(300, 180, 455), pipe(420, 455, 600), pipe(600, 180, 600),
              E.lines((300, 455), (420 - gap, 455), width=PIPE)]
    return sheet("SANITARY RISER DIAGRAM", drawn, words)


def test_a_pipe_whose_drawn_line_leads_to_another_tags_pipe_goes_on_under_that_number():
    r = RS.read(stepped(), "P-501")
    assert {q["tag"]: q.get("goes_on") for d in r["diagrams"] for q in d["risers"]} == {"S-1": ["S-2"], "S-2": None, "S-3": None}
    # a line that stops short of the other pipe joins nothing
    r = RS.read(stepped(gap=12.0), "P-501")
    assert not any(q.get("goes_on") for d in r["diagrams"] for q in d["risers"])


def test_a_tag_of_two_numbers_with_a_mark_between_them_is_kept_as_the_pipe_they_run_together_into():
    d, w = tag(700, 390, "S", "1,2")
    r = RS.read(risers((300, "S", "1", {}, False), (420, "S", "2", {}, False), more=[d], said=w), "P-501")
    assert [(t["letters"], t["numbers"], t["service"], t["storey"]) for t in r["diagrams"][0]["together"]] == [("S", ["1", "2"], "sanitary", ["2", "3"])]
    assert {q["tag"] for q in r["diagrams"][0]["risers"]} == {"S-1", "S-2"}
    assert "together" not in RS.read(risers((300, "S", "1", {}, False)), "P-501")["diagrams"][0]


def test_a_circle_whose_number_cannot_be_read_is_kept_as_unread():
    d, w = tag(700, 390, "S", "1?")
    r = RS.read(risers((300, "S", "1", {}, False), more=[d], said=w), "P-501")
    assert [(t["read"], t["services"]) for t in r["diagrams"][0]["unread_tags"]] == [("S/1?", ["sanitary"])]
    assert "unread_tags" not in RS.read(risers((300, "S", "1", {}, False)), "P-501")["diagrams"][0]


def test_a_sheet_without_tags_or_without_floor_names_says_so():
    bare = sheet("STORM RISER DIAGRAM", [pipe(300, 180, 600)], [word('4"', 304, 260)])
    assert "no tags" in RS.read(bare, "P-501")["why"]
    assert "floor lines" in RS.read(sheet("STORM RISER DIAGRAM", [pipe(300, 180, 600)], [], floors=()), "P-501")["why"]


# ── the pipe through a slab ─────────────────────────────────────────────────

def through(page, name, service, floor, corner=None):
    return RS.Sizes([RS.read(page, "P-501")], corner).through(name, service, floor)


def test_the_size_through_a_slab_is_of_the_storeys_under_and_over_it():
    page = risers((300, "S", "1", {260: '3"', 380: '4"', 500: '4"'}, False))
    assert through(page, "S-1", "sanitary", "2")["says"] == "size from P-501, printed under and over the 2nd floor"
    g = through(page, "S-1", "sanitary", "3")
    assert (g["inches"], g["sides"]) == (4.0, [3.0, 4.0]) and "2nd to 3rd floor" in g["says"] and "the larger is taken" in g["says"]
    assert through(page, "S-9", "sanitary", "3") is None


def test_one_printed_size_holds_only_where_the_pipe_is_drawn_through_the_floor():
    one = risers((300, "S", "1", {380: '4"'}, False))
    assert through(one, "S-1", "sanitary", "3")["inches"] == 4.0
    d, w = tag(300, 150, "S", "1")
    broken = sheet("SANITARY RISER DIAGRAM", [d, E.lines((300, 161), (300, 176), width=0.3), pipe(300, 180, 420)], w + [word('4"', 304, 380)])
    g = through(broken, "S-1", "sanitary", "2")
    assert g["status"] == "to_confirm" and g["maybe"] == 4.0 and "does not draw the pipe through the line of the 2nd floor" in g["why"]


def test_a_size_is_not_carried_past_a_joint():
    tall = (("ROOF", 100.0), ("FOURTH FLOOR", 210.0), ("THIRD FLOOR", 320.0), ("SECOND FLOOR", 440.0), ("FIRST FLOOR", 560.0))

    def page(more=(), low='4"'):
        d, w = tag(300, 60, "ST", "1")
        return sheet("STORM RISER DIAGRAM", [d, E.lines((300, 71), (300, 78), width=0.3), pipe(300, 82, 600), *more], w + [word('4"', 304, 160), word(low, 304, 520)], tall)
    good = through(page(), "ST-1", "storm", "3")
    assert good["inches"] == 4.0 and "without a joint" in good["says"]
    joined = through(page([[E.lines((300, 300), (380, 300), width=PIPE)]]), "ST-1", "storm", "3")
    assert joined["status"] == "to_confirm" and "something joins the pipe" in joined["why"]
    assert through(page(low='6"'), "ST-1", "storm", "3")["status"] == "to_confirm"


def test_two_sizes_in_one_storey_or_on_two_diagrams_settle_nothing():
    g = through(risers((300, "S", "1", {250: '4"', 280: '3"', 380: '4"'}, False)), "S-1", "sanitary", "3")
    assert g["status"] == "to_confirm" and "3\" and 4\"" in g["why"]
    two = RS.Sizes([RS.read(risers((300, "S", "1", dict.fromkeys(ALL4, t), False)), n) for n, t in (("P-501", '4"'), ("P-502", '3"'))]).through("S-1", "sanitary", "2")
    assert two["status"] == "to_confirm" and "P-501" in two["why"] and "P-502" in two["why"]


def test_a_second_diagram_does_not_settle_what_the_first_contradicts():
    size = lambda y, inches: {"from": "2", "to": "3", "inches": inches, "text": f'{inches:g}"', "at": [0, y, 1, y], "y": y}      # noqa: E731
    pipe = lambda *z: {"tag": "S-1", "service": "sanitary", "lines": {"3": 300, "2": 420}, "joints": [], "sizes": list(z), "doubt": [], "passes": ["3", "2"], "why": None}   # noqa: E731
    page = lambda name, *z: {"sheet": name, "diagrams": [{"floors": ["3", "2"], "services": ["sanitary"], "risers": [pipe(*z)]}]}      # noqa: E731
    both, one_size = page("P-501", size(340, 3.0), size(380, 4.0)), page("P-502", size(360, 4.0))
    assert RS.Sizes([one_size]).through("S-1", "sanitary", "3")["inches"] == 4.0
    for held in ([both], [both, one_size], [one_size, both]):
        got = RS.Sizes(held).through("S-1", "sanitary", "3")
        assert got["status"] == "to_confirm" and got["inches"] is None and "P-501" in got["why"] and got["clash"]
    assert "P-502 prints 4" in got["why"]


def test_a_floor_line_that_was_not_read_leaves_its_storeys_open():
    page = risers((300, "S", "1", ALL4, False), floors=(("ROOF", 200.0), ("FIFTH FLOOR", 320.0), ("SECOND FLOOR", 440.0), ("FIRST FLOOR", 560.0)))
    assert through(page, "S-1", "sanitary", "2")["inches"] == 4.0                        # from the storey under it, which is whole
    assert "2nd floor" in through(page, "S-1", "sanitary", "2")["says"] and "5th" not in through(page, "S-1", "sanitary", "2")["says"]


def test_a_small_vent_through_the_roof_takes_the_size_printed_there_or_none():
    page = risers((300, "V", "1", {260: '3"', 380: '3"'}, True))
    g = through(page, "V-1", "vent", "roof")
    assert g["status"] == "to_confirm" and g["maybe"] == 3.0 and "through the roof" in g["why"]
    page = risers((300, "V", "1", {260: '3"', 380: '3"'}, True), said=[word('4"', 318, 150), word("VTR", 331, 150)])
    assert through(page, "V-1", "vent", "roof")["inches"] == 4.0
    assert through(page, "V-1", "vent", "3")["inches"] == 3.0


# ── the plans and the diagrams together ─────────────────────────────────────

def plans(note, tag_id="S-1"):
    return [M.riser("1", tag_id, "sanitary", 100, 100, "S UP"), M.riser("2", tag_id, "sanitary", 100, 100, note), M.riser("3", tag_id, "sanitary", 100, 100, note)]


def one(d):
    assert len(d["sleeves"]) == 1
    return d["sleeves"][0]


def test_a_pipe_the_plan_gives_no_size_takes_the_diagrams_and_says_where_from():
    r = [RS.read(risers((300, "S", "1", {260: '3"', 380: '4"', 500: '4"'}, False)), "P-501")]
    rows = plans("S UP&DN")
    assert one(M.build(rows, rule=RULE)["3"])["pipe_size"]["status"] == "to_confirm"
    d = M.build(rows, rule=RULE, riser_sheets=r)["3"]
    s = one(d)
    assert (s["pipe_size"]["inches"], s["hole"]["d_in"]) == (4.0, 6.0) and H.size_from(s).startswith("size from P-501, 2nd to 3rd floor")
    assert H.from_riser(d) == [([1], H.size_from(s))]
    assert S.floor_payload(d, {})["sleeves"][0]["pipe_from"] == H.size_from(s)
    assert any("Riser diagrams read for pipe sizes: P-501." in t for t in d["not_read"])


def test_the_plans_own_size_wins_and_a_contradiction_is_quoted_from_both_sheets():
    r = lambda t: [RS.read(risers((300, "S", "1", dict.fromkeys(ALL4, t), False)), "P-501")]             # noqa: E731
    same = one(M.build(plans('4" S UP&DN'), rule=RULE, riser_sheets=r('4"'))["3"])
    assert same["pipe_size"]["inches"] == 4.0 and H.size_from(same) is None
    s = one(M.build(plans('4" S UP&DN'), rule=RULE, riser_sheets=r('3"'))["3"])
    assert s["pipe_size"]["status"] == "to_confirm" and s["hole"]["d_in"] is None
    assert '4" on P-10' in s["pipe_size"]["why"] and '3" on P-501' in s["pipe_size"]["why"]


def test_a_size_the_diagram_prints_on_one_side_of_the_floor_is_no_contradiction():
    r = [RS.read(risers((300, "S", "1", {260: '3"', 380: '4"', 500: '4"'}, False)), "P-501")]
    s = one(M.build(plans('3" S UP&DN'), rule=RULE, riser_sheets=r)["3"])
    assert s["pipe_size"]["inches"] == 3.0 and not s["pipe_size"].get("against")


def test_another_tag_or_another_service_takes_nothing():
    r = [RS.read(risers((300, "S", "1", ALL4, False), (420, "V", "2", ALL4, True)), "P-501")]
    for name in ("S-2", "V-2"):
        assert one(M.build(plans("S UP&DN", name), rule=RULE, riser_sheets=r)["3"])["pipe_size"]["status"] == "to_confirm"


# ── which pipe of a row is which ────────────────────────────────────────────

NOTE = ["CW UP & DN", "S UP & DN", "HW UP & DN"]
SV = ["cold water", "sanitary", "hot water"]


def test_a_circle_known_on_one_floor_is_known_on_the_floors_over_it():
    low = [M.riser("1", "HW-9", "hot water", 100, 100, "HW UP"), M.riser("1", "CW-9", "cold water", 109, 100, "CW UP"), M.riser("1", "S-9", "sanitary", 118, 100, "S UP")]
    rows = low + E.row("2", "P-1", (100, 100), NOTE, SV) + E.row("3", "P-1", (100, 100), NOTE, SV)
    for f in "23":
        got = {round(s["at_pt"][0] / M.PPI): s["service"] for s in M.build(rows)[f]["sleeves"]}
        assert got == {100: "hot water", 109: "cold water", 118: "sanitary"}                              # and not in the order of the note
    assert not any(q["id"] == "row_order" for q in M.build(rows)["3"]["questions"])


def known(tags, y, name, order=(0, 1, 2)):
    """A riser of three pipes the floor below tells apart, `order`: which line of the note stands at each place."""
    codes = ["CW", "S", "HW"]
    low = [M.riser("1", f"{codes[k]}-{tags}", SV[k], 100 + 9 * i, y, f"{codes[k]} UP") for i, k in enumerate(order)]
    return low + E.row("2", name, (100, y), NOTE, SV) + E.row("3", name, (100, y), NOTE, SV)


def test_a_yes_to_the_order_reaches_a_row_the_plans_show_nothing_of():
    alone = E.row("2", "P-7", (100, 300), NOTE, SV) + E.row("3", "P-7", (100, 300), NOTE, SV)
    of = lambda d: {s["service"] for s in d["sleeves"] if s["tag"] == "P-7" and not s["service"].startswith("one of ")}       # noqa: E731
    asked = lambda d: any(q["id"] == "row_order" for q in d["questions"])                                                     # noqa: E731
    rows = known(1, 100, "P-1") + alone
    assert asked(M.build(rows)["3"]) and not of(M.build(rows)["3"])
    assert of(M.build(rows, answers={"row_order": "yes"})["3"]) == set(SV)
    # with a row that runs from the other end, a yes does not say from which end this one runs: it is neither taken nor asked for
    rows = known(1, 100, "P-1", (2, 1, 0)) + alone
    assert not asked(M.build(rows)["3"]) and not of(M.build(rows, answers={"row_order": "yes"})["3"])


def test_the_rows_the_plans_leave_open_are_asked_about_once_when_the_known_rows_stand_alike():
    rows = []
    for i in range(3):
        y = 100 + 60 * i
        rows += [M.riser("1", f"HW-{i}", "hot water", 100, y, "HW UP"), M.riser("1", f"CW-{i}", "cold water", 109, y, "CW UP"), M.riser("1", f"S-{i}", "sanitary", 118, y, "S UP")]
        rows += E.row("2", f"P-{i + 1}", (100, y), NOTE, SV) + E.row("3", f"P-{i + 1}", (100, y), NOTE, SV)
    rows += E.row("2", "P-7", (400, 100), NOTE, SV) + E.row("3", "P-7", (400, 100), NOTE, SV)
    d = M.build(rows)["3"]
    q = next(q for q in d["questions"] if q["id"] == "row_pattern")
    assert "hot water, cold water, sanitary from left to right" in q["text"] and "P-7" in q["text"]
    assert all(s["service"].startswith("one of") for s in d["sleeves"] if s["tag"] == "P-7")
    yes = M.build(rows, answers={"row_pattern": "yes"})["3"]
    assert {round(s["at_pt"][0] / M.PPI): s["service"] for s in yes["sleeves"] if s["tag"] == "P-7"} == {400: "hot water", 409: "cold water", 418: "sanitary"}
    assert [s["id"] for s in d["sleeves"]] == [s["id"] for s in yes["sleeves"]]                             # a sleeve keeps its number
    no = M.build(rows, answers={"row_pattern": "no"})["3"]
    assert not any(q["id"] == "row_pattern" for q in no["questions"])
    # one row that stands the other way round: there is no pattern, and nothing is asked
    turned = [dict(r) for r in rows]
    for r in turned:
        if r.get("tag_id") in ("HW-2", "S-2"):
            r["tag_system"] = "sanitary" if r["tag_id"] == "HW-2" else "hot water"
            r["pipe_systems"], r["note_strokes"] = [r["tag_system"]], {"right": ["S UP" if r["tag_id"] == "HW-2" else "HW UP"]}
    assert not any(q["id"] == "row_pattern" for q in M.build(turned)["3"]["questions"])


def test_a_pipe_not_known_among_its_row_takes_the_hole_that_fits_them_all():
    diagram = lambda s: RS.read(risers((300, "P", "7", dict.fromkeys(ALL4, s), False), title="STORM RISER DIAGRAM"), "P-505")             # noqa: E731
    water = RS.read(risers((300, "P", "7", dict.fromkeys(ALL4, '4"'), False), title="GAS RISER DIAGRAM"), "P-506")
    rows = E.row("2", "P-7", (400, 100), ["ST UP & DN", "G UP & DN"], ["storm", "gas"]) + E.row("3", "P-7", (400, 100), ["ST UP & DN", "G UP & DN"], ["storm", "gas"])
    d = M.build(rows, rule=RULE, riser_sheets=[diagram('4"'), water])["3"]
    assert [(s["pipe_size"]["inches"], s["hole"]["d_in"]) for s in d["sleeves"]] == [(4.0, 6.0)] * 2
    d = M.build(rows, rule=RULE, riser_sheets=[diagram('2"'), water])["3"]
    assert all(s["hole"]["d_in"] is None and 'storm 2"' in s["pipe_size"]["why"] and 'gas 4"' in s["pipe_size"]["why"] for s in d["sleeves"])


def test_a_circles_own_line_names_it():
    page = E.page_of(E.ring(100, 100), E.ring(100, 110), E.lines((103, 100), (300, 100)), E.lines((103, 110), (300, 110)))
    page.directed_word_boxes = [("CW", 200, 90, 212, 98, "ltr"), ("(CLG.)", 215, 90, 245, 98, "ltr"), ("S", 200, 112, 206, 120, "ltr")]
    rows = [{"group_systems": ["sanitary", "cold water"], "system": None, "stack_at": (100, y), "stack_radius_pt": 3.0} for y in (100.0, 110.0)]
    assert {tuple(q["at"]): q["service"] for q in PN.services(page, rows)} == {(100.0, 100.0): "cold water", (100.0, 110.0): "sanitary"}
    rows = [dict(r, group_systems=["vent", "storm"]) for r in rows]
    assert PN.services(page, rows) == []                                                                   # a name the row's note does not list


# ── what the sheet says of the diagrams ─────────────────────────────────────

def test_the_note_says_which_diagrams_were_read_and_why_the_others_were_not():
    good = RS.read(risers((300, "S", "1", ALL4, False)), "P-501")
    bare = RS.read(sheet("GAS RISER DIAGRAM", [pipe(300, 180, 600)], []), "P-506")
    said = P._diagrams_said(["P-501", "P-506", "P-507"], [good, bare])
    assert "read for pipe sizes: P-501." in said[0] and any("P-506" in t and "no tags" in t for t in said) and any("P-507" in t and "not opened" in t for t in said)
    assert "are not read" in P._diagrams_said(["P-501"], None)[0]                                          # a reading made before the diagrams were read
    assert P._diagrams_said([], []) == []


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
