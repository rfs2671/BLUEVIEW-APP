"""WHAT THE FIFTH REVIEW OF THE SLEEVE DRAWING FOUND, each as one general rule on made-up readings (no customer drawing): notes that are lettered over two lines, a tag
whose arrow ends beside another tag's pipe, a pipe counted twice, a riser that steps aside on its floor, a note with two pipes and two arrows, and sentences that were not true."""
from __future__ import annotations

import math
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_sleeve_duct_and_riser_holes as U  # noqa: E402
from lib import plan_duct_marks as D  # noqa: E402
from lib import plan_note_beyond as BY  # noqa: E402
from lib import plan_note_wraps as NW  # noqa: E402
from lib import plan_sheet_kind as K  # noqa: E402
from lib import plan_sleeve_compare as C  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402
from lib import plan_sleeve_sizes as Z  # noqa: E402
from test_sleeve_drawing_fourth_review import all_words, duct_open, open_  # noqa: E402
from test_sleeve_shop_drawing_places import PPI, base, build, ends, riser, why  # noqa: E402


def lost(f, tag, service, x, y, note, **k):
    """A tag whose arrow ends at (x, y) inches, where no pipe was found."""
    return dict(riser(f, tag, service, x, y, note), status="no_stack", stack_at=None, at_arch=None, pipe_systems=[], leader_tip=(x * PPI, y * PPI), reason="the arrow ends where no pipe is drawn", **k)


def row(f, x, y, lines, systems, n=3, step=6, **k):
    """A row of n circles whose one note lists its pipes (a plan without layers)."""
    return [base(f, record_type="stack", tag_id=None, tag_system=None, pipe_systems=[], status="located", at_arch=((x + i * step) * PPI, y * PPI), stack_at=((x + i * step) * PPI, y * PPI), tag_at=(x * PPI + 60, y * PPI),
                 note_lines=lines, note_ocr={}, row_index=i, row_size=n, group_systems=systems, system=None, layerless=True, **k) for i in range(n)]


# ── a note lettered over more lines than it has pipes ───────────────────────

@pytest.mark.parametrize("ls, one", [
    (['4" STORM', "UP & DN"], ['4" STORM UP & DN']), (['3/4" HW RISER', "UP & DN"], ['3/4" HW RISER UP & DN']), (['2-1/2" CW DN TO', "1ST FL."], ['2-1/2" CW DN TO 1ST FL.']),
    (['4" S UP & DN', "W/ C.O."], ['4" S UP & DN']), (['4" S UP/DN', "(SEE RISER DIAGRAM)"], ['4" S UP/DN'])])
def test_a_note_goes_on_in_its_next_line(ls, one):
    assert NW.lines(ls) == one


@pytest.mark.parametrize("ls", [['4" S UP', '2" V UP&DN'], ['4" STORM DN', '4" STORM UP'], ['3/4" CW UP&DN', '3/4" HW UP&DN', '1/2" HWR UP&DN'], ['4" S'], []])
def test_lines_that_each_name_a_pipe_stay_apart(ls):
    assert NW.lines(ls) == ls


@pytest.mark.parametrize("system", [None, "hot water return"])
@pytest.mark.parametrize("more", [[], ["W/ C.O."]])
def test_a_line_that_names_two_pipes_does_not_say_which_one_a_circle_is(system, more):
    """Two notes lettered side by side and read as one line: the first of them gave the circle its service and its size."""
    one = dict(row("2", 200, 100, ['1/2" DHWR UP/DN 1-1/2" DCW UP & DN'] + more, None, n=1)[0], tag_id="CW-1", tag_system="cold water", system=system)
    d = build([riser("1", "CW-1", "cold water", 200, 100, '1-1/2" DCW UP&DN'), one], floors="12")["2"]
    assert not [s for s in d["sleeves"] if s["service"] == "hot water return" or s["pipe_size"]["text"] == '1/2"']
    s, = d["sleeves"] or [None]
    assert s is None and d["questions"] or s["pipe_size"]["status"] == "to_confirm" or s["service"] == "cold water" and s["pipe_size"]["text"] == '1-1/2"'
    assert d["ledger"]["marks"] == d["ledger"]["holes"] + d["ledger"]["outlets"] + d["ledger"]["asked"] + d["ledger"]["named"]


def test_one_pipe_with_a_size_for_each_way_keeps_its_service():
    got = NW.of_row(dict(row("2", 200, 100, ['4" S UP 3" DN', "W/ C.O."], None, n=1)[0]))
    assert got["system"] == "sanitary"


@pytest.mark.parametrize("ocr, said_", [('3" UP (90 GPM) 5" DN (200 GPM)', "a direction the app could not read for this pipe"), ("", "no direction")])
def test_a_note_that_prints_a_way_is_not_said_to_print_none(ocr, said_):
    rows = [riser("1", "ST-2", "storm", 200, 100, None), riser("2", "ST-2", "storm", 200, 100, '4" ST UP&DN')]
    rows[0].update(note_strokes=None, note_ocr={"right": ocr})
    s, = build(rows, floors="12")["2"]["sleeves"]
    assert s["passes"]["text"].endswith(f"and says {said_}")


def test_the_lines_over_and_under_a_tag_belong_to_its_note():
    got = BY.joined({"right": ["UP & DN"]}, {"right": (['4" STORM'], ["UP & DN"], [])})
    assert got == {"right": ['4" STORM', "UP & DN"]}


# ── a tag whose arrow ends beside another tag's pipe ────────────────────────

def _beside(names=("CW-4", "W-4"), end=True):
    """Floor 1 draws both pipes; floor 2 draws the hot one 15 in aside, and both arrows end at the cold circle."""
    cold, hot = names
    ts = lambda k: {"tag_at": (700.0, 100.0 + 40 * k)}
    return [riser("1", cold, "cold water", 200, 100, '3/4" CW UP', **ts(0)), riser("1", hot, "hot water", 200, 106.5, '3/4" DHW UP', **ts(1)),
            riser("2", cold, "cold water", 200, 100, '3/4" CW UP&DN', leader_tip=(199 * PPI, 100 * PPI), **ts(0)),
            dict(riser("2", hot, "hot water", 200, 100, '3/4" DHW UP&DN', leader_tip=(200 * PPI, 106.5 * PPI), **ts(1)), pipe_systems=["cold water"])] + ([ends("2", (215, 106.5, "hot water", {}))] if end else [])


@pytest.mark.parametrize("names", [("CW-4", "W-4"), (None, None)])
def test_a_tag_that_ends_at_another_tags_pipe_has_no_pipe_there(names):
    d = build(_beside(names), floors="12")["2"]
    s, = d["sleeves"]
    assert s["service"] == "cold water" and not any("its tag says" in t for t in all_words(d))
    q, = d["questions"][:1] if len(d["questions"]) == 1 else [q for q in d["questions"] if q["id"].startswith("pass:")]
    assert "hot water" in q["text"] and math.dist(q["at_pt"], (200 * PPI, 106.5 * PPI)) < 1
    assert not any(q["id"].startswith("ends:") for q in d["questions"])                 # the loose circle is spoken of there, and not asked about a second time
    assert "without a tag" in q["why"] and "1'-3\"" in q["why"]
    assert d["ledger"]["marks"] == d["ledger"]["holes"] + d["ledger"]["outlets"] + d["ledger"]["asked"] + d["ledger"]["named"]


def test_the_pipes_that_come_after_such_a_tag_are_still_looked_at():
    rows = [*_beside(), riser("1", "P-9", "gas", 300, 100, '1" GAS UP', tag_at=(700.0, 300.0)), riser("2", "P-9", "gas", 300, 100, '1" GAS UP&DN', tag_at=(700.0, 300.0))]
    assert sorted(s["service"] for s in build(rows, floors="12")["2"]["sleeves"]) == ["cold water", "gas"]


def test_a_yes_draws_one_hole_and_says_how_far_the_circle_stands():
    rows = _beside()
    q = next(q for q in build(rows, floors="12")["2"]["questions"] if q["id"].startswith("pass:"))
    d = build(rows, floors="12", answers={q["id"]: "yes"})["2"]
    hot, = [s for s in d["sleeves"] if s["service"] == "hot water"]
    assert any("1'-3\"" in t for t in hot["doubt"]) and not [q for q in d["questions"] if q["id"] != "hole_rule"]


def test_two_loose_circles_as_near_are_asked_about_by_themselves():
    d = build(_beside(end=False) + [ends("2", (215, 106.5, "hot water", {}), (185, 106.5, "hot water", {}))], floors="12")["2"]
    assert any(q["id"].startswith("ends:") and len(q["choices"]) == 2 for q in d["questions"])


def test_a_hot_line_under_a_hot_water_return_tag_is_no_other_pipe():
    rows = [riser("1", "W-1", "hot water", 200, 100, '1" DHW UP', leader_tip=(200 * PPI, 100 * PPI), tag_at=(700.0, 100.0)),
            dict(riser("1", "HWR-1", "hot water return", 200, 100, '1" HWR UP', tag_at=(700.0, 140.0)), pipe_systems=["hot water"])]
    from lib import plan_sleeve_places as P
    assert all(a is b for a, b in zip(rows, P._at_anothers_pipe(rows)))


# ── the tag below whose circle was not found ────────────────────────────────

def test_the_tag_of_the_floor_below_is_told_of_where_its_arrow_ends():
    d = build([riser("1", "S-1", "sanitary", 60, 60, '4" UP'), lost("1", "W-3", "hot water", 300, 100, '1" DHW UP&DN'), riser("2", "S-1", "sanitary", 60, 60, '4" DN'), riser("2", "W-3", "hot water", 300, 100, '1" DHW UP&DN')], floors="12")["2"]
    s = next(s for s in d["sleeves"] if s["tag"] == "W-3")
    said = " ".join(s["doubt"])
    assert "has its tag with UP & DN and an arrow that ends here" in said and "only this floor's plan shows" not in said and "nothing of its kind" not in said


# ── a riser that steps aside on its floor ───────────────────────────────────

@pytest.mark.parametrize("below, drawn", [(True, "vent"), (False, "vent"), (True, "sanitary"), (False, "sanitary")])
def test_the_upper_end_of_a_riser_that_steps_aside_does_not_start_there(below, drawn):
    """Whether or not the floor below draws it, and also where the line at the upper end is drawn as another service than its tag."""
    rows = [riser("1", "S-1", "sanitary", 60, 60, '4" UP'), riser("2", "S-1", "sanitary", 60, 60, '4" DN'), riser("2", "V-4", "vent", 100, 100, '3" DN', tag_at=(400.0, 400.0)),
            dict(riser("2", "V-4", "vent", 200, 100, '3" UP', tag_at=(900.0, 400.0)), pipe_systems=[drawn])] + [riser("1", "V-4", "vent", 100, 100, '3" UP')] * below
    d = build(rows, floors="12")["2"]
    assert len(d["sleeves"]) == 2
    said = why(d, "V-4")
    assert "starts on this floor" not in said and "8'-4\" away" in said


def test_a_riser_that_does_start_there_still_says_so():
    d = build([riser("1", "S-1", "sanitary", 60, 60, '4" UP'), riser("2", "G-1", "gas", 200, 100, '2" UP'), riser("2", "S-1", "sanitary", 60, 60, '4" DN')], floors="12")["2"]
    assert "starts on this floor" in why(d, "G-1")


# ── rows ────────────────────────────────────────────────────────────────────

ROW = ['1" CW UP & DN', '1" G UP & DN', '3/4" HWR UP & DN']
IN_ROW = ["cold water", "gas", "hot water return"]


def test_a_row_drawn_aside_on_two_floors_is_said_to_be_probably_one_row():
    rows = [riser("1", "S-1", "sanitary", 60, 60, '4" UP'), riser("2", "S-1", "sanitary", 60, 60, '4" DN')] + row("1", 300, 100, ROW, IN_ROW) + row("2", 300, 119, ROW, IN_ROW)
    d = build(rows, floors="12")["2"]
    mine = [s for s in d["sleeves"] if s["service"].startswith("one of")]
    below = [n for n in open_(d) if n["sheet"] == "P-101"]
    assert len(mine) == 3 and all(any("probably these pipes" in t and "1'-7\"" in t for t in s["doubt"]) for s in mine)
    assert len(below) == 3 and all("probably one of those" in n["reason"] and "1'-7\"" in n["reason"] for n in below)
    far = build(rows[:2] + row("1", 300, 100, ROW, IN_ROW) + row("2", 300, 160, ROW, IN_ROW), floors="12")["2"]
    assert not any("probably" in t for t in all_words(far))


def test_a_size_that_stands_in_a_rows_note_is_not_said_to_be_missing():
    d = build(row("1", 300, 100, ROW, IN_ROW) + row("2", 300, 100, ROW, IN_ROW), floors="12")["2"]
    assert len(d["sleeves"]) == 3 and not any("prints no size beside it" in t for t in all_words(d))


def test_two_ways_on_one_line_are_one_pipe_of_the_row():
    ways, some = Z.row_ways({"note_lines": ['4" VENT UP, 3" VENT DN', '1" CW UP & DN'], "row_index": 0, "row_size": 2, "layerless": True})
    assert set(ways or ()) == {Z.UP, Z.DOWN}


# ── ducts and sprinkler ─────────────────────────────────────────────────────

def test_two_plans_that_draw_a_duct_apart_say_how_far():
    a = U.floors([U.sheet("1", [U.mark(200, 100, "5\"Ø UP", d=5)]), U.sheet("2", [U.mark(205.2, 100, "5\"Ø DN / 6X6 UP", w=6, h=6)])], floors="12")["2"]
    s, = a["ducts"]
    assert "same place" not in s["place_basis"] and "0'-5 1/4\"" in s["place_basis"] and any("apart" in t and "the plan of the floor below has it" in t for t in s["doubt"])
    b = U.floors([U.sheet("1", [U.mark(200, 100, "8X6 UP", w=8, h=6)]), U.sheet("2", [U.mark(200.3, 100, "8X6 DN", w=8, h=6)])], floors="12")["2"]
    s, = b["ducts"]
    assert "at the same place" in s["place_basis"] and not s["doubt"]


@pytest.mark.parametrize("last", ['W/ 2" FCVA AND 2" DRAIN', '& 2" DRAIN RISER', 'AND 2" DRAIN'])
def test_a_line_that_begins_with_and_or_with_goes_on_with_the_note(last):
    ls = [{"text": t, "way": "ltr", "box": (0, 12 * i, 100, 12 * i + 9)} for i, t in enumerate(['4" COMBINED FSP/SPKR RISER UP/DN', '2-1/2" ANGLE VALVE, CHAIN & CAP', last])]
    n, = D._notes(ls, False)
    rest = [o["text"] for o in n["rest"]]
    assert rest[-1] == last and [a["size"] for a in D.named_too(D.parse(n["lines"], False), n["lines"], rest, False)] == [(2.0,)]


def _two(r1, r2, lines=('6" COMBINED FSP/SPKR RISER UP & DN', '2" DRAIN RISER UP & DN')):
    pg = U.Page()
    for x, r in ((300, r1), (330, r2)):
        pg.ring(x, 200, r)
        pg.note(420, 260, list(lines) if x == 300 else [], to=((x, 200), r))
    return D.read(pg, False)["marks"]


def test_two_pipes_in_one_note_with_two_arrows_are_told_by_their_size():
    got = {round(m["at"][0]): m for m in _two(8.0, 3.0)}
    assert {k: tuple(m["says"][0]["size"]) for k, m in got.items()} == {300: (6.0,), 330: (2.0,)} and all("larger" in m["which"] for m in got.values())


def test_two_pipes_in_one_note_drawn_alike_have_no_size():
    got = _two(4.0, 4.0)
    assert len(got) == 2 and all(s["size"] is None for m in got for s in m["says"]) and all("drawn alike" in m["which"] for m in got)
    at = [dict(m, at=[(300 + 14 * i) * PPI, 60 * PPI], d=4 * PPI, alike=[]) for i, m in enumerate(got)]
    d = U.floors([U.sheet(f, at, trade="sprinkler") for f in "12"], floors="12")["2"]
    assert len(d["ducts"]) == 2 and all(s["size"]["status"] == "to_confirm" and "which size this one has" in " ".join(s["confirm"]) for s in d["ducts"])


def test_two_pipes_in_one_note_with_one_arrow_are_both_told_of():
    pg = U.Page()
    pg.ring(300, 200, 6)
    pg.note(420, 260, ['6" COMBINED FSP/SPKR RISER UP & DN', '2" DRAIN RISER UP & DN'], to=((300, 200), 6))
    ms = D.read(pg, False)["marks"]
    said = {tuple(s["size"]) for m in ms for s in m["says"]} | {tuple(a["size"]) for m in ms for a in m.get("also") or ()}
    assert said == {(6.0,), (2.0,)}


def test_the_list_is_named_only_for_the_trade_that_stands_in_it():
    """A sprinkler pipe that has no place does not make the note on the ducts point to the list."""
    pipe = U.mark(300, 60, '4" FSP RISER UP & DN', d=4)
    pipe["also"] = [{"kind": "round", "size": (2.0,), "text": '2" DRAIN RISER'}]
    d = U.floors([U.sheet(f, [pipe], trade="sprinkler") for f in "12"] + [U.sheet(f, [U.mark(100, 200, "8X6 UP", w=8, h=6)] if f == "2" else []) for f in "12"], floors="12")["2"]
    assert d["duct_info"]["not_placed"] and any(not n["settled"] and n["trade"] == "sprinkler" for n in d["duct_info"]["not_placed"])
    note, = [t for t in d["not_read"] if t.startswith("Ducts are read from")]
    assert note.endswith("so no hole of theirs is drawn.")


# ── sentences ───────────────────────────────────────────────────────────────

def test_the_hole_of_a_drain_is_not_its_pipes_hole():
    d = build([ends("1", (300, 100, "storm", {"kind": "roof drain", "size": '4"'}), (400, 100, "sanitary", {"kind": "floor drain", "size": '4"'}))], floors="1", rule={"add_in": 1.0})["1"]
    assert len(d["sleeves"]) == 2
    (nos, said), = H.unholed(d)
    assert nos == [1, 2] and said in d["sleeves"][0]["hole"]["why"]                       # and the sheet prints the reason
    assert "A drain whose hole has no size yet was held at the size of its pipe" in H.clear_words(d)[0]
    for s in d["sleeves"]:
        assert s["pipe_size"]["text"] == '4"' and s["hole"]["d_in"] is None and any("body of a drain" in t for t in s["confirm"])


def test_a_scupper_is_no_hole_of_the_slab():
    d = build([ends("1", (300, 100, "storm", {"kind": "scupper", "through": False, "label": "PROVIDE SCUPPER"}), (400, 100, "storm", {"kind": "pipe"}))], floors="1")["1"]
    q, = [q for q in d["questions"] if q["id"].startswith("ends:")]
    assert len(q["choices"]) == 1 and any("goes through the wall" in n["reason"] and n["settled"] for n in d["not_placed"])


@pytest.mark.parametrize("title", ["2ND FL. PLUMBING PLAN", "PLUMBING PLAN - FLOORS 2-3", "TYPICAL FLOOR PLUMBING PLAN (3RD-6TH)"])
def test_a_sheet_refused_for_its_title_says_the_title(title):
    rows = [riser("1", "S-1", "sanitary", 100, 100, '4" UP'), dict(lost("1", "V-2", "vent", 300, 100, '2" UP')),
            dict(riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN'), at_arch=None, placement_refused="P-102: " + K.not_plain_floor(None, title))]
    d = H.in_plain_words(build(rows, floors="12")["2"])
    said = [d["reason"], *(n["reason"] for n in d["not_placed"])]
    assert d["status"] == "refused" and f'could not tell from its title, "{title}", which floor it shows' in d["reason"]
    assert any(t.startswith("P-101, the floor below, says it goes up here; P-102 was not used (the app could not tell") for t in said)
    assert not any("read or lined up" in t or "unnumbered" in t or "tags no riser" in t for t in said)          # a plan that was not used is not said to lack a tag


# ── the job's own sleeve sheet ──────────────────────────────────────────────

def test_the_outlets_and_the_ducts_are_held_against_the_jobs_sheet_too():
    d = build([riser("1", "S-1", "sanitary", 100, 100, '4" UP'), riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN')], floors="12")["2"]
    d["outlets"] = [{"no": "F-1", "at_pt": [300 * PPI, 100 * PPI], "service": "sanitary"}]
    d["ducts"] = [{"no": "D-1", "at_pt": [400 * PPI, 100 * PPI], "outline_pt": [[(400 + a) * PPI, (100 + b) * PPI] for a, b in ((-6, -6), (6, -6), (6, 6), (-6, 6))]}]
    hole = lambda x, y, sv, size, kind="sleeve": {"floor": "2", "system": sv, "kind": kind, "printed_size_in": size, "footprint_arch": {"x": x * PPI, "y": y * PPI}, "registration": {"rms_in": 0.0}}
    c = C.compare(d, [hole(100, 100, "sanitary", 6.0), hole(303, 104, "sanitary", 8.0), hole(500, 100, "sanitary", 8.0), hole(404, 100, "duct openings", None, "opening")])
    assert c["same"] == [1] and [o["no"] for o in c["outlets"]] == ["F-1"] and len(c["missing"]) == 1 and c["ducts"] == ["D-1"]
    assert "1 stand where it draws the outlet" in c["text"] and "; 1 are not in the app's drawing" in c["text"]
