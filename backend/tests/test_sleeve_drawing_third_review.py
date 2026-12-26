"""WHAT THE THIRD REVIEW OF THE SLEEVE DRAWING FOUND, each as one general rule on made-up readings (no customer drawing): ducts and risers that were lost without a
word, a hole made from another tag's note, reasons that were not true, two wings with a grid each, and what the sheet must say in plain words."""
from __future__ import annotations

import math
import random
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_grid_lines_and_stroke_lettering as GL  # noqa: E402
import test_sleeve_duct_and_riser_holes as U  # noqa: E402
import test_sleeve_shop_drawing_places as F  # noqa: E402
from lib import plan_duct_marks as D  # noqa: E402
from lib import plan_grid_lines as G  # noqa: E402
from lib import plan_sleeve_sheet as H  # noqa: E402
from lib import plan_sleeve_sizes as Z  # noqa: E402
from lib import plan_stacks as K  # noqa: E402
from test_no_sleeve_is_invented_or_dropped_in_silence import words  # noqa: E402
from test_sleeve_shop_drawing_places import GRID, PPI, base, build, columns, ends, member, riser, tags, why  # noqa: E402

RULE = {"add_in": 2.0}


def open_(d):
    return [n for n in d["not_placed"] if not n["settled"]]


def note(*ls, **k):
    return dict(k, note_strokes={"right": list(ls)})


def in_inches(s):
    return s["at_pt"][0] / PPI, s["at_pt"][1] / PPI


def says(text, duct=True):
    p = D.parse([text]) if duct else D.parse([text], False)
    return p and [(s["way"], s["size"]) for s in p["says"]]


# ── ducts ───────────────────────────────────────────────────────────────────

def bare(f, *rings, joined=(), marks=()):
    return dict(U.sheet(f, list(marks), rings=rings), joined=[list(j) for j in joined])


@pytest.mark.parametrize("n, seed", [(1, 1), (2, 2), (5, 3), (7, 4)])
def test_a_duct_noted_on_one_floor_and_drawn_without_a_word_above_is_asked_about_on_every_floor_it_is_drawn_on(n, seed):
    r = random.Random(seed)
    at = [(60 + 70 * i + r.uniform(-6, 6), 60 + r.uniform(-30, 120)) for i in range(n)]
    low = U.sheet("1", [U.mark(x, y, '4" UP', d=4) for x, y in at], rings=[(x, y, 2) for x, y in at])
    d = U.floors([low, bare("2", *[(x, y, 2) for x, y in at]), bare("3", *[(x, y, 2) for x, y in at])])
    assert len(d["2"]["ducts"]) == n                                                   # the note below says UP and this floor draws the ring
    three = d["3"]
    assert not three["ducts"]
    q = [q for q in three["questions"] if q["id"].startswith("duct")]
    assert q and sum(x["count"] for x in three["duct_info"]["not_placed"] if not x["settled"]) == n
    assert len(U.floors([low, bare("2", *[(x, y, 2) for x, y in at]), bare("3", *[(x, y, 2) for x, y in at])], {x["id"]: "yes" for x in q})["3"]["ducts"]) == n


def test_a_large_crossed_outline_two_floors_draw_and_no_note_names_is_asked_about():
    d = U.floors([U.sheet("1", boxes=[(300, 60, 36, 24)]), U.sheet("2", boxes=[(300, 60, 36, 24)])])["2"]
    assert not d["ducts"] and any("36 x 24 in" in q["text"] for q in d["questions"])


@pytest.mark.parametrize("text, want", [("14/6 UP & DN", [("up", (14, 6)), ("down", (14, 6))]), ('8"/8" UP', [("up", (8, 8))]), ('12/8 DN', [("down", (12, 8))]), ("12X8 DROP", [("down", (12, 8))]),
                                        ("12X8 DN FR ABOVE", [("up", (12, 8))]), ("12X8 UP FRM BELOW", [("down", (12, 8))])])
def test_the_ways_a_duct_note_is_written(text, want):
    assert says(text) == want


@pytest.mark.parametrize("text, want", [('1/2" UP', (0.5,)), ('1 1/2" UP', (1.5,)), ('2 1/2" DN', (2.5,))])
def test_a_fraction_of_a_pipe_is_not_the_two_sides_of_a_duct(text, want):
    got = says(text, False) if "duct" in D.parse.__code__.co_varnames else says(text)
    assert [s for _w, s in got] == [want]


def test_a_sprinkler_riser_whose_note_says_no_way_is_drawn_between_floors_that_both_draw_it():
    mk = lambda: U.mark(300, 60, '1 1/2" SP RISER', d=1.5)
    d = U.floors([U.sheet(f, [mk()], trade="sprinkler") for f in "123"])
    for f in "23":
        x, = d[f]["ducts"]
        assert x["size"]["text"] == '1-1/2"'
    assert not d["1"]["ducts"] and any(q["id"].startswith("duct") for q in d["1"]["questions"])          # nothing under it shows whether it goes on down


@pytest.mark.parametrize("a, b, one", [("KE 1-150", "TE 1-150", False), ("KE 1-150", "KE 1-200", True), ("KE 1", "KE 1", True)])
def test_a_kitchen_duct_is_never_the_toilet_duct_beside_it(a, b, one):
    d = U.floors([U.sheet("1", [U.mark(300, 60, "8X6 UP", 8, 6, tag=a)]), U.sheet("2", [U.mark(305, 60, "8X6 DN", 8, 6, tag=b)])])["2"]
    assert len(d["ducts"]) + len([q for q in d["questions"] if q["id"].startswith("duct:")]) == (1 if one else 2)


def test_a_duct_that_steps_aside_below_the_slab_is_one_hole_where_this_floors_plan_draws_it():
    """The floor below draws it twice, where it comes up and where it goes on; this floor's plan draws the second."""
    low = [U.mark(300, 60, "8X6 UP&DN", 8, 6, tag="KE 8-120"), U.mark(340, 60, "8X6 UP", 8, 6, tag="KE 8-120")]
    d = U.floors([U.sheet("1", low), U.sheet("2", [U.mark(340, 60, "8X6 DN", 8, 6, tag="KE 8-120")])])["2"]
    x, = d["ducts"]
    assert x["at_pt"][0] == pytest.approx(340 * PPI, abs=1) and not [q for q in d["questions"] if q["id"].startswith("duct:")]
    assert any("steps aside" in n["reason"] and "D-1" in n["reason"] for n in d["duct_info"]["not_placed"] if n["settled"])


@pytest.mark.parametrize("dx, dy", [(4, 0), (0, 5), (-4, 3)])
def test_a_leader_that_ends_at_a_fitting_over_the_duct_means_the_outline_of_the_printed_size(dx, dy):
    d = U.floors([U.sheet("2", [U.mark(300 + dx, 60 + dy, "8X6 DN", 20, 14)], boxes=[(300, 60, 8, 6), (300 + dx, 60 + dy, 20, 14)])])["2"]
    x, = d["ducts"]
    assert x["at_pt"] == pytest.approx([300 * PPI, 60 * PPI], abs=1)


# ── one note, one tag ───────────────────────────────────────────────────────

def _row_of_tags(n, step, stands="left"):
    """`n` tags in a row, every one with its note at one side; the strokes of a note are gathered from both sides of every tag."""
    text = [f'{1 + i % 3}" CW {"UP&DN" if i % 2 else "UP"}' for i in range(n)]
    out = []
    for i in range(n):
        s = {}
        own, other = (text[i], text[i + 1] if i + 1 < n else None) if stands == "left" else (text[i], text[i - 1] if i else None)
        s[stands] = [own]
        if other:
            s["right" if stands == "left" else "left"] = [other]
        out.append(dict(riser("2", f"CW-{i + 1}", "cold water", 60 + 70 * i, 100, None, tag_at=(100.0 + step * i, 400.0)), note_strokes=s))
    alone = [dict(riser("2", f"S-{i}", "sanitary", 60 + 70 * i, 200, None, tag_at=(100.0 + 300 * i, 700.0)), note_strokes={stands: ['4" S UP&DN']}) for i in range(5)]
    return out + alone, text


@pytest.mark.parametrize("n, step, stands", [(2, 80, "left"), (3, 100, "left"), (4, 75, "right"), (2, 130, "right")])
def test_a_note_between_two_tags_is_the_note_of_one_of_them(n, step, stands):
    rows, text = _row_of_tags(n, step, stands)
    d = build(rows)["2"]
    down = {f"CW-{i + 1}" for i in range(n) if "DN" in text[i]}
    assert {t for t in tags(d) if t.startswith("CW")} == down
    for s in d["sleeves"]:
        if s["tag"] in down:
            assert s["pipe_size"]["inches"] == float(text[int(s["tag"][3:]) - 1][0])


def test_a_note_that_nothing_gives_to_one_of_two_tags_is_given_to_neither_and_said():
    a = dict(riser("2", "CW-1", "cold water", 100, 100, None, tag_at=(100.0, 400.0)), note_strokes={"right": ['1" CW UP&DN']})
    b = dict(riser("2", "CW-2", "cold water", 200, 100, None, tag_at=(180.0, 400.0)), note_strokes={"left": ['1" CW UP&DN']})
    d = build([a, b])["2"]
    assert not d["sleeves"] and {"CW-1", "CW-2"} <= {q.get("tag") or n["tag"] for q in d["questions"] for n in d["not_placed"]}


def _tag(x, y, r=20.0):
    return {"x": x, "y": y, "r": r, "r_outer": r}


def _words(x, y, lines, step=11.4, gap=4.0, high=6.0):
    """(word, x, y) of lines written from x to the right."""
    out = []
    for i, t in enumerate(lines):
        px = x
        for w in t.split():
            wide = 0.6 * high * len(w)
            out.append((w, px + wide / 2, y + i * step))
            px += wide + gap
    return out


@pytest.mark.parametrize("apart", [55, 60, 68, 90])
def test_a_line_of_the_next_tags_note_is_not_taken(apart):
    a, b = _tag(400, 300), _tag(400, 300 + apart)
    over = _words(430, 300 - 17, ["CW UP", "S UP", "V RISE", "G UP"])
    under = _words(430, 300 + apart - 5, ["S DN", "ST DN"])
    kw = {"tags": [a, b]} if K.note_lines_from_words.__code__.co_argcount > 2 else {}
    assert [q["text"] for q in K.note_lines_from_words(b, over + under, **kw)] == ["S DN", "ST DN"]
    assert [q["text"] for q in K.note_lines_from_words(a, over + under, **kw)] == ["CW UP", "S UP", "V RISE", "G UP"]


def test_words_far_behind_a_note_are_not_a_part_of_its_line():
    t = _tag(400, 300)
    far = _words(430, 295, ["CW UP", "S UP"]) + [("STORM", 560.0, 295.0), ("DETAIL", 600.0, 295.0)]
    kw = {"tags": [t]} if K.note_lines_from_words.__code__.co_argcount > 2 else {}
    assert [q["text"] for q in K.note_lines_from_words(t, far, **kw)] == ["CW UP", "S UP"]


def test_a_line_that_runs_on_over_the_tag_is_the_note_of_another():
    """The note of the tag up at the right ends over this one: its last words stand on this tag's other side, and none of it is this tag's."""
    a, b = _tag(500, 300, 22), _tag(455, 338, 22)
    long_ = _words(418, 300, ['4" SAN DN FROM ABOVE'])
    own = _words(408, 338, ['4" S UP'])
    kw = {"tags": [a, b]} if K.note_lines_from_words.__code__.co_argcount > 2 else {}
    assert [q["text"] for q in K.note_lines_from_words(b, long_ + own, **kw)] == ['4" S UP']


# ── what a pipe's note says ─────────────────────────────────────────────────

@pytest.mark.parametrize("line, ways", [('4" S DN FR ABOVE', {Z.UP}), ('4" S UP FRM BELOW', {Z.DOWN}), ('4" S UP F/ BELOW', {Z.DOWN}), ('4" S U&D', {Z.UP, Z.DOWN}), ('4" S RISE', {Z.UP}), ('4" S DROP', {Z.DOWN})])
def test_a_way_is_read_however_from_is_written(line, ways):
    assert set(Z.ways_of(note(line), "sanitary") or ()) == ways


@pytest.mark.parametrize("line", ['4" S UP ?', '4" S UP ?M BELOW', '4" S DN ?', '4" S UP BELOW'])
def test_a_character_that_was_not_read_behind_a_way_is_asked_about_not_passed_over(line):
    row = dict(riser("2", "S-1", "sanitary", 100, 100, None), **note(line))
    d = build([row])["2"]
    assert not d["sleeves"] and d["questions"]


def test_a_word_the_app_does_not_know_is_quoted_in_the_reason():
    d = build([dict(riser("2", "S-1", "sanitary", 100, 100, None), **note('4" ZQX UP'))])["2"]
    assert not d["sleeves"]
    t = " ".join(str(q["why"]) for q in d["questions"]) + " ".join(n["reason"] for n in d["not_placed"])
    assert '4" ZQX UP' in t and "ZQX" in t and "does not know" in t


def test_the_return_that_one_note_names_with_the_hot_water_is_a_pipe_of_its_own_at_its_own_place():
    a = dict(riser("2", "W-1", "hot water", 200, 100, None), **note('3/4" DHW&R UP&DN'))
    d = build([a, ends("2", (206, 100, "hot water return", {"kind": "pipe"}))])["2"]
    assert sorted(s["service"] for s in d["sleeves"]) == ["hot water", "hot water return"]
    assert all(s["pipe_size"]["inches"] == 0.75 for s in d["sleeves"])


def test_the_return_of_a_riser_that_steps_aside_steps_aside_with_it():
    """The hot water is drawn twice on the floor, where it comes up and where it goes on, and the return beside it both times: one hole each, over the pipes below."""
    at = lambda f, x, t: dict(riser(f, "W-1", "hot water", x, 100, None, tag_at=(500.0, 300.0)), **note(t))
    rows = [at("1", 200, '3/4" DHW&R UP'), at("2", 200, '3/4" DHW&R UP&DN'), at("2", 290, '3/4" DHW&R UP&DN'), at("3", 290, '3/4" DHW&R DN')]
    rows += [ends(f, *[(x, 105, "hot water return", {"kind": "pipe"}) for x in xs]) for f, xs in (("1", [200]), ("2", [200, 290]), ("3", [290]))]
    d = build(rows)
    for f, x in (("2", 200), ("3", 290)):
        got = sorted((s["service"], round(s["at_pt"][0] / PPI)) for s in d[f]["sleeves"])
        assert got == [("hot water", x), ("hot water return", x)], (f, got)


def test_a_pipe_drawn_open_on_its_line_is_a_pipe_with_a_place():
    r = base("2", record_type="pipe_symbols", symbols=[], unread=[], unproven=[], labels_alone=[], tags_lost=[], other_round=1,
             turned=[{"x": 150 * PPI, "y": 100 * PPI, "at_arch": (150 * PPI, 100 * PPI), "r": 3.0, "kind": "pipe", "system": "cold water", "how": "layer", "label": None, "size": None}])
    d = build([riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN'), r])["2"]
    assert any(c["service"] == "cold water" for q in d["questions"] for c in q.get("choices") or ())


@pytest.mark.parametrize("lines, size", [(['3" UP', '4" DN'], 4.0), (['4" DN', '3" UP'], 4.0), (['2" S UP', '3" S DN'], 3.0)])
def test_one_circle_with_a_line_for_each_way_is_one_pipe_that_changes_its_size(lines, size):
    row = dict(riser("2", "S-1", "sanitary", 100, 100, None), system=None, group_systems=None, row_size=1, row_index=0, note_lines=lines, note_strokes=None)
    s, = build([row])["2"]["sleeves"]
    assert (s["service"], s["pipe_size"]["inches"]) == ("sanitary", size)


@pytest.mark.parametrize("moved", [0, 24])
def test_a_note_without_a_service_is_told_by_the_name_of_its_tag(moved):
    """One plan prints 3" UP & DN where the others print 3" CW UP & DN at the same tag: it is the same riser, also where it steps aside."""
    def at(f, x, ls, tag_at=None):
        return dict(riser(f, "R-2", None, x, 100, None, tag_at=tag_at), note_strokes=None, note_lines=ls, row_index=0, row_size=1, group_systems=None, pipe_systems=[], tag_system="cold water",
                    system="cold water" if "CW" in ls[0] else None)
    here = [at("2", x, ['3" UP & DN'], (500.0, 300.0)) for x in ([200] if not moved else [200, 200 + moved])]
    d = build([at("1", 200, ['3" CW UP']), *here, at("3", 200 + moved, ['3" CW DN'])])["2"]
    s, = d["sleeves"]
    assert (s["service"], s["passes"]["basis"]) == ("cold water", "both_floors") and in_inches(s) == pytest.approx((200, 100), abs=0.1)


# ── a row of pipes and the floor below ──────────────────────────────────────

def _row(f, x, y, lines, n=None, step=6.0, dx=0.0):
    sv = {"CW": "cold water", "S": "sanitary", "V": "vent", "HW": "hot water", "G": "gas"}
    return [dict(riser(f, None, None, x + dx + step * i, y, None, tag_at=(x * PPI + 80, y * PPI)), group_systems=[sv[t.split()[0]] for t in lines] if lines else None, row_size=n or len(lines), row_index=i,
                 note_lines=list(lines), pipe_systems=[], tag_system=None, system=None, note_strokes=None) for i in range(n or len(lines))]


def test_a_row_over_pipes_whose_note_was_not_read_is_told_by_their_places():
    """Three of the four go down, and exactly three circles stand under three of them: which they are, the places say, though the lower note was not read."""
    here = _row("2", 100, 100, ["CW DN", "S DN", "V DN", "HW UP"])
    low = _row("1", 100, 100, [], n=3)
    d = build(here + low)["2"]
    assert len(d["sleeves"]) == 3 and max(s["at_pt"][0] for s in d["sleeves"]) < 113 * PPI
    assert not [n for n in open_(d) if "None of them stands over" in n["reason"]]


def test_a_row_beside_the_pipes_below_is_not_said_to_stand_over_none():
    here = _row("2", 100, 100, ["CW DN", "S DN", "V DN", "HW UP"])
    low = _row("1", 100, 100, ["CW UP", "S UP", "V RISE"], dx=0.0)
    low = [dict(r, stack_at=(r["stack_at"][0], r["stack_at"][1] + 4.6 * PPI), at_arch=(r["at_arch"][0], r["at_arch"][1] + 4.6 * PPI)) for r in low]
    others = [riser(f, f"S-{i}", "sanitary", 200 + 40 * i, 200, '4" UP&DN') for f in "12" for i in range(5)]
    d = build(here + low + others)["2"]
    for n in open_(d):
        assert "None of them stands over a pipe that goes up" not in n["reason"] or "beside" in n["reason"]


def test_a_row_whose_note_says_drop_names_its_pipes():
    row = [dict(r, group_systems=None, system=None) for r in _row("2", 100, 100, ["CW DN", "G DN"])]
    row = [dict(r, note_lines=["CW DN", "G DROP"]) for r in row]
    d = build(row)["2"]
    assert len(d["sleeves"]) == 2 and all("gas" in s["service"] and "cold water" in s["service"] for s in d["sleeves"])


# ── beside the building ─────────────────────────────────────────────────────

def test_a_drain_in_the_yard_of_the_lowest_floor_is_no_question():
    d = build([riser("1", "S-1", "sanitary", 100, 100, '4" UP'), ends("1", (100, -200, "drain", {"kind": "drain"}))])["1"]
    assert not d["sleeves"] and not d["questions"] and any(n["settled"] and "yard" in n["reason"] for n in d["not_placed"])


def test_a_vent_that_ends_on_the_main_roof_beside_the_bulkhead_is_not_missing_from_the_bulkhead(monkeypatch):
    monkeypatch.setitem(F.ORD, "B", "BULKHEAD")
    more = [member("R", "column", 1000, 100, 1012, 118, tag="C9")]                     # the roof goes on where the bulkhead does not
    rows = [riser("R", "V-1", "vent", 100, 100, '4" VENT UP&DN'), riser("R", "V-2", "vent", 900, 100, '4" VENT UP&DN'), riser("B", "V-1", "vent", 100, 100, '4" VENT DN')]
    d = build(rows, floors="RB", structure=columns("R") + more + [dict(m, level="BULKHEAD") for m in columns("B")])["bulkhead"]
    assert tags(d) == ["V-1"]
    n, = [n for n in d["not_placed"] if n["tag"] == "V-2"]
    assert n["settled"] and "open air" in n["reason"]


# ── the grid ────────────────────────────────────────────────────────────────

def _two_wings():
    """Two wings side by side on one sheet, each with its own lines and figures; no figure runs from the one to the other."""
    a, b = GL.sheet(xs=(0.0, 186.5, 400.0), ys=(0.0, 240.25))[0], GL.sheet(xs=(0.0, 150.0), ys=(0.0, 200.0, 330.5))[0]
    off = 1500.0
    move = lambda p: (p[0] + off, p[1])
    name = {"1": "7", "2": "8", "3": "9", "A": "F", "B": "G", "C": "H"}
    dr = []
    for q in b.drawings:
        e = dict(q, items=[(it[0], *[move(p) for p in it[1:]]) for it in q["items"]])
        if q.get("rect"):
            e["rect"] = (q["rect"][0] + off, q["rect"][1], q["rect"][2] + off, q["rect"][3])
        dr.append(e)
    ws = [(name.get(w[0], w[0]), w[1] + off, w[2], w[3] + off, w[4], *w[5:]) for w in b.directed_word_boxes]
    return SimpleNamespace(drawings=list(a.drawings) + dr, directed_word_boxes=list(a.directed_word_boxes) + ws)


def test_two_wings_with_a_grid_each_are_both_proven():
    g = G.read_grids(_two_wings(), GL.PPI)
    names = {ln["name"] for ln in g["lines"]}
    assert g["status"] == "proven" and {"1", "2", "3"} <= names and {"7", "8"} <= names, (names, g["left_out"])


def test_a_hole_beside_a_name_that_two_lines_have_is_told_why_it_has_no_dimension():
    lines = [{"name": n, "family": k, "p1_pt": [x * PPI, -300.0], "p2_pt": [x * PPI, 900.0], "angle_deg": 90.0, "curved": False} for n, k, x in (("1", 0, 0), ("1", 0, 420))] + [
        {"name": "A", "family": 1, "p1_pt": [-300.0, 0.0], "p2_pt": [1200.0, 0.0], "angle_deg": 0.0, "curved": False}]
    d = build([riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN')], grids={"S2": dict(GRID, lines=lines)})["2"]
    s, = d["sleeves"]
    t = str(s) + " ".join(map(str, d["notes"]))
    assert not s["dims"] and "more than one line of the sheet has this name" in t


def test_the_columns_that_stand_off_their_printed_place_are_named():
    boxes, cols, _z = GL.datum_sheet(n=14)
    cols[3] = [(x + 9 * PPI, y) for x, y in cols[3]]
    z = G.read_datum(boxes, cols, PPI)
    o, = z["off"]
    assert o["dx_in"] == pytest.approx(9, abs=0.6) and abs(o["dy_in"]) <= 0.6
    from lib.plan_sleeve_places import off_columns
    assert "NOT WHERE THEY ARE PRINTED" in off_columns(z) and "to the right" in off_columns(z)


@pytest.mark.parametrize("corner", ["another corner of a square one", "a corner of a turned one"])
def test_a_column_whose_figures_name_another_corner_is_not_called_astray(corner):
    """The rest name one corner; this one names another it really has: it stands where it is printed, and the sheet does not blame the drawing for it."""
    from lib.plan_sleeve_places import off_columns
    boxes, cols, _z = GL.datum_sheet(n=14)
    z = G.read_datum(boxes, cols, PPI)
    fx, fy = G._POINTS[z["names"]]
    xs, ys = [p[0] for p in cols[3]], [p[1] for p in cols[3]]
    here, w, h = (min(xs) + fx * (max(xs) - min(xs)), min(ys) + fy * (max(ys) - min(ys))), max(xs) - min(xs), max(ys) - min(ys)      # the place its figures say
    if corner.startswith("another"):
        x0, y0 = here[0] - (1 - round(fx)) * w, here[1] - (1 - round(fy)) * h                                                       # the opposite corner is there
        cols[3] = [(x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h)]
    else:
        t = math.radians(30)
        cols[3] = [(here[0] + a * math.cos(t) - b * math.sin(t), here[1] + a * math.sin(t) + b * math.cos(t)) for a, b in ((0, 0), (w, 0), (w, -h), (0, -h))]
    z = G.read_datum(boxes, cols, PPI)
    assert z["off"] == [] and z["corner"] == 1
    assert "NOT WHERE" not in off_columns(z) and "another corner" in off_columns(z)
    assert off_columns({k: v for k, v in z.items() if k not in ("off", "corner")}) == ""


@pytest.mark.parametrize("close", [2.0, 6.0, 14.0, 21.0, 27.0])
def test_the_bubbles_of_two_lines_close_together_do_not_cover_each_other(close, monkeypatch):
    lines = GRID["lines"] + [{"name": "7", "family": 2, "p1_pt": [200 * PPI + close, -300.0], "p2_pt": [200 * PPI + close, 900.0], "angle_deg": 90.0, "curved": False}]
    d = H.in_plain_words(build([riser("2", "S-1", "sanitary", 100, 100, '4" UP&DN')], grids={"S2": dict(GRID, lines=lines)}, rule=RULE)["2"])
    got = []
    real = H.Page.circle
    monkeypatch.setattr(H.Page, "circle", lambda self, x, y, r, *a, **k: (got.append((x, y)) if abs(r - 13) < 0.01 else None, real(self, x, y, r, *a, **k))[1])
    H.sheets(d, {}, {"project": "Demo job", "date": "January 1, 2030"})
    got = list(dict.fromkeys((round(x, 1), round(y, 1)) for x, y in got))
    assert len(got) >= 12 and min(math.dist(p, q) for i, p in enumerate(got) for q in got[i + 1:]) >= 26


# ── what the sheet says ─────────────────────────────────────────────────────

def test_a_size_to_confirm_says_why_on_the_sheet():
    d = build([riser("1", "S-1", "sanitary", 100, 100, '3" UP'), riser("2", "S-1", "sanitary", 100, 100, '4" DN')], rule=RULE)["2"]
    t = words(d)
    assert not d["sleeves"][0]["pipe_size"]["inches"] and "different sizes" in t and '3"' in t and '4"' in t


def test_marks_and_sleeves_are_not_mixed_up():
    d = build([riser(f, "S-1", "sanitary", 100, 100, '4" UP&DN') for f in "12"])["2"]
    t = " ".join(map(str, d["notes"]))
    assert "belong to the 1 sleeve drawn" in t and "two marks" in t


@pytest.mark.parametrize("title, want", [("MECHANICAL LEVELS 3-6 PLAN", 4), ("LEVEL 2 THRU LEVEL 4 MECHANICAL PLAN", 3), ("3RD FLOOR MECHANICAL PLAN", 1)])
def test_a_duct_plan_of_several_levels_names_each_of_them(title, want):
    from lib import plan_sleeve_ducts as DU
    from lib import plan_sleeve_titles as N
    got = DU._floors_said(title)
    assert len(got) == want and got == N.floor_keys(title)
